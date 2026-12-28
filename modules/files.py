"""modules/files.py — klocki do plików."""

import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from engine.blocks import Gives, Module, chapters, choice, file, files, flag, folder, long_text, new_file, number, text
from modules._documents import read_docx, read_epub, read_pdf
from modules._metadata import describe

MODULE = Module("files", "Pliki")


@MODULE.block("find_files", "Znajdź pliki", "Finds files in a folder. Returns a list of full paths: give save_as, "
              "then use it as the list of an each block. pattern: for example *.epub.",
              help="Szuka plików w folderze i daje listę ich pełnych ścieżek.\n\n"
                   "Wzorzec *.epub znajdzie wszystkie epuby, a * wszystko. Listę podłącz do ramki „Dla każdego” albo do "
                   "klocka, który przyjmuje wiele plików.\n\n"
                   "Przykład: folder ~/Pobrane, wzorzec *.pdf.",
              gives=Gives("pliki", "files", '["/home/jan/ksiazka.epub", …]'),
              kind="files", can_try=True,
              folder=folder("Folder"), pattern=text("Wzorzec nazwy", "*"), recursive=flag("Szukaj też w podfolderach", True))
def find_files(ctx, folder, pattern, recursive):
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise ValueError(f"there is no folder {folder}")
    root = root.resolve()
    found = []
    for path in root.rglob(pattern) if recursive else root.glob(pattern):
        ctx.check_stop()
        if path.is_file():
            found.append(str(path))
    return sorted(found)


@MODULE.block("wait_file", "Czekaj na plik", "Waits until a file is there and completely written, e.g. a download, and returns its path. which=new: only a file that came "
              "after the macro started, each one once, so a loop gets the next one every round; any: also one that is there already. pattern: *.mp3, or several: *.jpg, *.png.",
              help="Czeka, aż w folderze pojawi się plik, i rusza dalej dopiero, gdy jest zapisany w całości. Daje jego ścieżkę.\n\n"
                   "Pomija pliki, które przeglądarka jeszcze pobiera, i czeka, aż rozmiar przestanie się zmieniać, więc trwa to co najmniej 3 sekundy. "
                   "„Nowy” to plik dodany po starcie makra, a w pętli każdy obrót dostaje następny. Gdy znasz nazwę, wpisz ją jako wzorzec. "
                   "Po upływie czasu klocek kończy się błędem. Żeby plik sam uruchamiał makro, użyj „Start”.\n\n"
                   "Przykład: po kliknięciu „Pobierz” w Operze folder ~/Pobrane, wzorzec *.epub.",
              gives=Gives("plik", "file", "/home/jan/Pobrane/ksiazka.epub"), kind="wait",
              folder=folder("Folder"), pattern=text("Wzorzec nazwy", "*"), which=choice("Który", {"new": "nowy, dodany po starcie makra", "any": "może już tam być"}, "new"),
              timeout=number("Czekaj najwyżej (sekundy)", 300))
def wait_file(ctx, folder, pattern, which, timeout):
    from engine.starts import SETTLE, UNFINISHED, Folder, being_written
    place, end = Folder(folder, pattern, False), time.monotonic() + timeout
    given, began = ctx.shared.setdefault("files", []), ctx.shared.get("began", time.time()) if which == "new" else 0
    since: dict[str, tuple] = {}
    if not place.root.is_dir():
        raise ValueError(f"there is no folder {folder}")
    while True:
        now, ready, coming = time.monotonic(), [], {}
        for path in place.files():
            try:
                about = os.stat(path)
            except OSError:
                continue
            if about.st_ctime < began or [path, about.st_ctime_ns] in given:
                continue
            state = (about.st_size, about.st_mtime_ns)
            coming[path] = since[path] if path in since and since[path][0] == state else (state, now)
            quiet = max(now - coming[path][1], time.time() - about.st_ctime if which == "any" else 0)       # leżący od dawna jest gotowy od razu
            if about.st_size and quiet >= SETTLE and not any(os.path.exists(path + tail) for tail in UNFINISHED) and not being_written(path):
                ready.append((about.st_ctime_ns, path))
        since = coming
        if ready:
            when, path = min(ready)
            given.append([path, when])
            return path
        if now >= end:
            raise ValueError(f"no whole file came to {folder} within {timeout:g} s" + (f"; still being written: {', '.join(map(os.path.basename, coming))}"[:300] if coming else ""))
        ctx.progress(f"plik się zapisuje: {os.path.basename(next(iter(coming)))}" if coming else "czeka na plik")
        ctx.sleep(0.5)


@MODULE.block("read_file", "Czytaj plik", "Reads the text of a file: plain text, epub, pdf or docx. lines: empty for the "
              "whole file, or a range such as 10-50. You see only the beginning, but save_as keeps the full text for "
              "later steps. chapters: only for an epub, numbers such as 1,3-5 from get_metadata.",
              help="Czyta tekst z pliku tekstowego, epub, pdf albo docx.\n\n"
                   "Możesz wybrać tylko część: linie (10-50) albo rozdziały epuba (1,3-5).\n\n"
                   "Przykład: rozdział 3 z książki, a potem „Wklej tekst” w programie do czytania.",
              gives=Gives("tekst", "text", "Rozdział 1. …"),
              kind="files", can_try=True,
              path=file("Plik"), chapters=chapters("Rozdziały epuba, np. 1,3-5 (puste = wszystkie)"),
              lines=text("Linie, np. 10-50 (puste = cały plik)", ""),
              max_chars=number("Najwięcej znaków (0 = bez limitu)", 0, advanced=True))
def read_file(ctx, path, chapters, lines, max_chars):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    ext, wanted = source.suffix.lower(), str(chapters).strip()
    if wanted and ext != ".epub":
        raise ValueError("chapters works only for an epub; use lines")
    if ext == ".epub":
        content = read_epub(ctx, source, wanted)
    else:
        content = {".pdf": read_pdf, ".docx": read_docx}.get(ext, _plain)(ctx, source)
    if str(lines).strip():
        content = _pick_lines(content, str(lines))
    return content[:int(max_chars)] if max_chars > 0 else content


def _pick_lines(content: str, wanted: str) -> str:
    match = re.fullmatch(r"\s*(\d+)\s*(?:([-–])\s*(\d*))?\s*", wanted)
    first = int(match[1]) if match else 0
    if not first:
        raise ValueError(f"lines must look like 10-50, got {wanted!r}")
    last = int(match[3]) if match[3] else None if match[2] else first
    if last is not None and last < first:
        raise ValueError(f"lines must look like 10-50, got {wanted!r}")
    every = content.splitlines(keepends=True)
    if first > len(every):
        raise ValueError(f"the file has only {len(every)} lines")
    return "".join(every[first - 1:last])


def _plain(ctx, path: Path) -> str:
    data = path.read_bytes()
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        content = data.decode(encoding)
    except UnicodeDecodeError:
        content = "\0"
    if "\0" in content:
        raise ValueError(f"{path.name} is not a text file (or not in UTF-8)")
    return content.replace("\r\n", "\n")


@MODULE.block("write_file", "Zapisz plik", "Writes text to a file and returns its path. To save an earlier result, "
              "content is just {name}: it is written whole, never retype it. A list gets one line per item. "
              "mode: new stops if the file already exists, append adds at the end, overwrite needs the user's "
              "permission. Only text you write yourself goes in parts of about 30 lines: first new, then append.",
              help="Zapisuje tekst do pliku i oddaje jego ścieżkę. Lista trafia do pliku po jednej pozycji w wierszu.\n\n"
                   "Tryb „nowy” zatrzyma się, gdy plik już istnieje, „dopisz” dodaje na końcu, a „nadpisz” zapyta Cię o "
                   "zgodę.\n\n"
                   "Przykład: treść {wynik}, plik ~/notatki/wynik.txt.",
              gives=Gives("plik", "file", "/home/jan/wynik.txt", auto=False),
              kind="files", path=new_file("Plik"), content=replace(long_text("Treść"), takes="any"),
              mode=choice("Tryb", {"new": "nowy plik", "append": "dopisz", "overwrite": "nadpisz"}, "new"),
              separator=text("Między elementami listy (\\n to nowa linia)", "\\n", advanced=True))
def write_file(ctx, path, content, mode, separator):
    target = Path(path).expanduser()
    if not target.is_absolute():
        raise ValueError(f"path must be a full path, got {path}")
    if target.is_dir():
        raise ValueError(f"{path} is a folder, not a file")
    if (home := ctx.settings.get("home")) and target.resolve().is_relative_to(Path(home).resolve()):
        raise ValueError("this folder belongs to the macro engine; choose another one")
    if mode == "new" and target.exists():
        raise ValueError(f"the file {path} already exists; use another name, or mode append or overwrite")
    if mode == "overwrite" and target.exists():
        ctx.need_consent("overwrite", str(target))
    body = _to_text(content, separator)
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "append" and _unfinished_line(target):
        body = "\n" + body
    with open(target, {"new": "x", "append": "a", "overwrite": "w"}[mode], encoding="utf-8", newline="") as f:
        f.write(body)
    ctx.journal(f"write ({mode})", str(target))
    return str(target)


def _to_text(content, separator: str) -> str:
    def one(value) -> str:
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    if not isinstance(content, list):
        return one(content)
    between = str(separator).replace("\\n", "\n").replace("\\t", "\t")
    end = "\n" if content and between.endswith("\n") else ""
    return between.join(one(v) for v in content) + end


def _unfinished_line(path: Path) -> bool:
    """Czy plik kończy się w środku linii? Wtedy dopisywany tekst zaczyna nową."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with open(path, "rb") as f:
        f.seek(-1, 2)
        return f.read() != b"\n"


@MODULE.block("file_hash", "Suma kontrolna", "SHA1 of a file's contents. The same hash means the same contents, whatever "
              "the name.",
              help="Liczy sumę kontrolną SHA1 zawartości pliku. Taka sama suma oznacza taką samą zawartość, bez względu na "
                   "nazwę.\n\n"
                   "Przydaje się do szukania kopii tego samego pliku.\n\n"
                   "Przykład: porównaj sumy dwóch plików w „Jeśli”.",
              gives=Gives("suma", "text", "3f786850e387…"),
              kind="files", can_try=True, path=file("Plik"))
def file_hash(ctx, path):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    digest = hashlib.sha1()
    with source.open("rb") as f:
        while part := f.read(1 << 20):
            ctx.check_stop()
            digest.update(part)
    return digest.hexdigest()


# --- przenoszenie, kopiowanie, usuwanie -----------------------------------
# Klocek bierze od razu całą listę: najpierw sprawdza wszystko, potem pokazuje
# plan w oknie i dopiero po zgodzie coś zmienia. Pętla pytałaby o każdy plik.

IF_EXISTS = {"stop": "zatrzymaj się", "number": "dopisz numer", "overwrite": "nadpisz (stary do kosza)"}


@MODULE.block("move_files", "Przenieś", "Moves files or folders into a folder and returns the list of new paths. Give the "
              "whole list at once, not in a loop: the user sees all of it in the window and allows it once. "
              "new_name renames, for a single file.",
              help="Przenosi pliki lub foldery do wybranego folderu. Pokaże Ci całą listę i zapyta o zgodę.\n\n"
                   "Podaj od razu całą listę, zamiast przenosić po jednym w pętli, to zapyta tylko raz. Nowa nazwa działa dla "
                   "jednego pliku.\n\n"
                   "Przykład: przenieś {pliki} do ~/Książki.",
              gives=Gives("przeniesione", "files", '["/home/jan/nowy/a.txt", …]', auto=False),
              kind="files",
              files=files("Pliki lub foldery"), to=folder("Folder docelowy"), new_name=text("Nowa nazwa (tylko dla jednego pliku)", ""),
              if_exists=choice("Gdy plik już tam jest", IF_EXISTS, "stop"))
def move_files(ctx, files, to, new_name, if_exists):
    return _transfer(ctx, "move", files, to, new_name, if_exists)


@MODULE.block("copy_files", "Kopiuj", "Copies files or folders into a folder and returns the list of new paths. The "
              "originals stay. Give the whole list at once. new_name: for a single file. Only overwriting needs the "
              "user's permission.",
              help="Kopiuje pliki lub foldery do wybranego folderu, a oryginały zostawia.\n\n"
                   "O zgodę pyta tylko wtedy, gdy coś ma zostać nadpisane.\n\n"
                   "Przykład: skopiuj {plik} do ~/kopia pod nową nazwą.",
              gives=Gives("skopiowane", "files", '["/home/jan/kopia/a.txt", …]', auto=False),
              kind="files",
              files=files("Pliki lub foldery"), to=folder("Folder docelowy"), new_name=text("Nowa nazwa (tylko dla jednego pliku)", ""),
              if_exists=choice("Gdy plik już tam jest", IF_EXISTS, "stop"))
def copy_files(ctx, files, to, new_name, if_exists):
    return _transfer(ctx, "copy", files, to, new_name, if_exists)


@MODULE.block("delete_files", "Usuń", "Moves files or folders to the system trash, so they can be restored. Give the whole "
              "list at once: the user sees all of it in the window and allows it once.",
              help="Przenosi pliki lub foldery do kosza systemowego, więc można je przywrócić. Zawsze pyta o zgodę.\n\n"
                   "Podaj całą listę naraz, żeby zgodzić się tylko raz.\n\n"
                   "Przykład: usuń {kopie} znalezione wcześniej w makrze.",
              kind="files",
              files=files("Pliki lub foldery"))
def delete_files(ctx, files):
    done = ctx.memory.setdefault("done", {})
    plan = [{"path": str(p)} for p in _sources(files, done)]
    for item in plan:
        if Path.home().is_relative_to(item["path"]):
            raise ValueError(f"{item['path']} holds your home folder, so it can't be deleted")
    _ask(ctx, "delete", plan)
    for n, item in enumerate(plan, 1):
        ctx.check_stop()
        ctx.progress(f"{n} z {len(plan)}")
        _trash(item["path"])
        done[item["path"]] = item["path"]
        ctx.journal("delete", item["path"])
    return list(done)


def _transfer(ctx, action: str, files: list, to: str, new_name: str, if_exists: str) -> list[str]:
    done = ctx.memory.setdefault("done", {})        # po zatrzymaniu w połowie nie zaczyna od nowa
    folder = Path(to).expanduser()
    if not folder.is_absolute():
        raise ValueError(f"path must be a full path, got {to}")
    if folder.exists() and not folder.is_dir():
        raise ValueError(f"{to} is a file, not a folder")
    sources = _sources(files, done)
    if new_name and len(sources) + len(done) != 1:
        raise ValueError("new_name works only with a single file")
    if new_name and Path(new_name).name != new_name:
        raise ValueError("new_name is only a name, without a folder")

    plan, taken, clashes = [], set(done.values()), []
    for source in sources:
        target = folder / (new_name or source.name)
        if target == source and action == "move":
            raise ValueError(f"{source} is already in this folder")
        if source.is_dir() and target.is_relative_to(source):
            raise ValueError(f"the folder {source} can't go into itself")
        if if_exists == "number":
            target = _free_name(target, taken)
        elif str(target) in taken:
            raise ValueError(f"two of the files are called {target.name}; use if_exists number")
        exists = os.path.lexists(target)
        if exists and if_exists == "stop":
            clashes.append(target.name)
        elif exists and (target == source or source.is_relative_to(target)):
            raise ValueError(f"{source} can't replace itself")
        taken.add(str(target))
        plan.append({"path": str(source), "to": str(target), "replaces": exists})
    if clashes:
        raise ValueError(f"already in {folder}: {', '.join(clashes[:5])}"
                         f"{f' and {len(clashes) - 5} more' if len(clashes) > 5 else ''}. Nothing was changed; "
                         "set if_exists to number or overwrite")
    if action == "move" or any(item["replaces"] for item in plan):
        _ask(ctx, action, plan, str(folder))

    folder.mkdir(parents=True, exist_ok=True)
    for n, item in enumerate(plan, 1):
        ctx.check_stop()
        ctx.progress(f"{n} z {len(plan)}")
        source, target = item["path"], item["to"]
        if os.path.lexists(target):
            if not item["replaces"]:                # pojawił się po sprawdzeniu
                raise ValueError(f"already in {folder}: {Path(target).name}")
            _trash(target)
            ctx.journal("replace", target)
        if action == "move":
            shutil.move(source, target)
        elif os.path.isdir(source) and not os.path.islink(source):
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target, follow_symlinks=False)
        done[source] = target
        ctx.journal(action, source, target)
    return list(done.values())


def _sources(files: list, done: dict) -> list[Path]:
    """Sprawdzona lista bez powtórzeń i bez rzeczy leżących w folderach z tej samej listy."""
    found: dict[Path, None] = {}
    for name in files:
        path = Path(str(name).strip()).expanduser()
        if not path.is_absolute():
            raise ValueError(f"path must be a full path, got {name}")
        path = Path(os.path.normpath(path))         # bez resolve(): dowiązanie to ono samo, nie jego cel
        if str(path) in done:
            continue
        if not os.path.lexists(path):
            raise ValueError(f"there is no file {name}")
        found[path] = None
    return [p for p in found if not any(parent in found for parent in p.parents)]


def _free_name(target: Path, taken: set[str]) -> Path:
    free, n = target, 2
    while str(free) in taken or os.path.lexists(free):
        free, n = target.with_name(f"{target.stem} ({n}){target.suffix}"), n + 1
    return free


def _size(ctx, path: str) -> int:
    if os.path.islink(path) or not os.path.isdir(path):
        return os.lstat(path).st_size
    total = 0
    for root, _, names in os.walk(path):
        ctx.check_stop()
        total += sum(os.lstat(os.path.join(root, name)).st_size for name in names)
    return total


def _ask(ctx, action: str, plan: list[dict], to: str = "") -> None:
    """Zgoda na dokładnie ten plan. Po wznowieniu reszta zatwierdzonego planu nie pyta drugi raz."""
    approved = ctx.memory.get("approved", [])
    wanted = [[item["path"], item.get("to"), item.get("replaces", False)] for item in plan]
    if all(w in approved for w in wanted):
        return
    key = f"{action} {hashlib.sha1(json.dumps(wanted).encode()).hexdigest()}"
    if not ctx.allowed(key):
        for item in plan:
            item["size"] = _size(ctx, item["path"])
            item["folder"] = os.path.isdir(item["path"])
        ctx.need_consent(action, f"{len(plan)} files" + (f" to {to}" if to else ""), key, plan)
    ctx.memory["approved"] = wanted


def _trash(path: str) -> None:
    from send2trash import send2trash
    try:
        send2trash(path)
    except OSError as e:
        raise ValueError(f"could not move {path} to the trash, so it was left in place: {e}") from None


# --- rozeznanie -----------------------------------------------------------

BORING = {"node_modules", "bower_components", "venv", "Pods"}   # i wszystkie foldery z kropką, np. .venv


@MODULE.block("analyze_folder", "Przejrzyj folder", "A short summary of a folder: number of files, size and the most common "
              "types. The user sees the folder tree in the window. tree=true shows it to you too (with macro_do; "
              "use save=false when you only want to look).",
              help="Krótkie podsumowanie folderu: ile jest plików, ile zajmują i jakich są rodzajów. W oknie zobaczysz też "
                   "drzewo folderów.\n\n"
                   "Do dalszej pracy z plikami użyj „Znajdź pliki”, bo ten klocek tylko opisuje.\n\n"
                   "Przykład: folder ~/Pobrane, zanim zaczniesz w nim sprzątać.",
              gives=Gives("folder", "record", "files: 120, size: 1,4 GB"),
              kind="files", can_try=True,
              folder=folder("Folder"), tree=flag("Pokaż drzewo także modelowi"),
              depth=number("Głębokość drzewa", 3, advanced=True), per_folder=number("Najwięcej pozycji z jednego folderu", 25, advanced=True),
              skip=flag("Pomiń ukryte foldery i biblioteki programistów", True, advanced=True),
              outputs={"files": ("liczba plików", "number"), "folders": ("liczba folderów", "number"), "size": "rozmiar",
                       "bytes": ("rozmiar w bajtach", "number")})
def analyze_folder(ctx, folder, tree, depth, per_folder, skip):
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise ValueError(f"there is no folder {folder}")
    types: dict[str, list[int]] = {}
    lines, folders = [str(root)], 0

    def walk(here: Path, level: int) -> None:
        nonlocal folders
        try:
            inside = sorted(os.scandir(here), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.casefold()))
        except OSError:
            if level <= depth:
                lines.append("  " * level + "(brak dostępu)")
            return
        for n, entry in enumerate(inside):
            ctx.check_stop()
            shown = level <= depth and n < per_folder
            if entry.is_dir(follow_symlinks=False):
                skipped = skip and (entry.name in BORING or entry.name.startswith("."))
                if shown:
                    lines.append("  " * level + entry.name + "/" + (" (pominięty)" if skipped else ""))
                if not skipped:
                    folders += 1
                    walk(Path(entry.path), level + 1 if shown else int(depth) + 1)
            elif entry.is_file(follow_symlinks=False):
                size = entry.stat(follow_symlinks=False).st_size
                count = types.setdefault(Path(entry.name).suffix.lower() or "(bez rozszerzenia)", [0, 0])
                count[0] += 1
                count[1] += size
                if shown:
                    lines.append("  " * level + f"{entry.name}  {_human(size)}")
        if level <= depth and len(inside) > per_folder:
            lines.append("  " * level + f"… i jeszcze {len(inside) - int(per_folder)}")

    walk(root, 1)
    common = sorted(types.items(), key=lambda t: -t[1][0])
    ctx.show("\n".join(f"{ext}: {n} ({_human(size)})" for ext, (n, size) in common[:20]) + "\n\n" + "\n".join(lines))
    if tree:
        ctx.tell("\n".join(lines))
    total = sum(size for _, size in types.values())
    return {"files": sum(n for n, _ in types.values()), "folders": folders, "size": _human(total), "bytes": total,
            "types": {ext: n for ext, (n, _) in common[:8]}}


FIELDS = {"title": "tytuł", "author": "autor", "series": "seria", "year": "rok", "language": "język", "genre": "gatunek",
          "publisher": "wydawca", "isbn": "ISBN", "album": "album", "track": "numer utworu", "seconds": "długość w sekundach",
          "pages": "liczba stron", "chapters": "rozdziały", "name": "nazwa pliku", "stem": "nazwa bez rozszerzenia",
          "ext": "rozszerzenie", "type": "typ", "size": "rozmiar", "modified": "data zmiany", "path": "pełna ścieżka"}


@MODULE.block("get_metadata", "Dane pliku", "Title, author, series, year and more from an epub, audio, pdf or docx. The "
              "fields have the same names for every type and are empty when unknown, so with save_as=m a name can be "
              "built as {m.author} - {m.title}{m.ext}. For an epub also the numbered list of chapters for read_file.",
              help="Odczytuje dane z epuba, pliku audio, pdf albo docx: tytuł, autora, serię, rok i inne.\n\n"
                   "Każde pole ma własną kropkę, a pola bez wartości są puste. Dla epuba daje też listę rozdziałów.\n\n"
                   "Przykład: podłącz „autor” i „tytuł” do klocka „Tekst”, żeby złożyć nazwę pliku.",
              gives=Gives("dane", "record", "title: Solaris, author: Stanisław Lem"),
              kind="files", can_try=True, path=file("Plik"), outputs=FIELDS)
def get_metadata(ctx, path):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    about = source.stat()
    found = {**dict.fromkeys(FIELDS, ""), "type": "other", "chapters": [], **describe(ctx, source),
             "name": source.name, "stem": source.stem, "ext": source.suffix, "size": about.st_size, "path": str(source),
             "modified": datetime.fromtimestamp(about.st_mtime).strftime("%Y-%m-%d %H:%M")}
    numbered = "\n".join(f"{n}. {title}" for n, title in enumerate(found["chapters"], 1))
    ctx.show("\n".join(f"{label}: {found[name]}" for name, label in FIELDS.items()
                       if found[name] not in ("", []) and name != "chapters") + (f"\n\n{numbered}" if numbered else ""))
    if numbered:
        ctx.tell(f"chapters:\n{numbered}")
    return found


def _human(size: float) -> str:
    for unit in ("B", "kB", "MB", "GB"):
        if size < 1000:
            break
        size /= 1000
    else:
        unit = "TB"
    return f"{size:.0f} {unit}" if unit == "B" or size >= 100 else f"{size:.1f} {unit}"
