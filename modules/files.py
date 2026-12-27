"""modules/files.py — klocki do plików. Dochodzą po jednym, po przeglądzie starych z blocks/."""

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from engine.blocks import Module, choice, file, files, flag, folder, long_text, new_file, number, text
from modules._documents import read_docx, read_epub, read_pdf

MODULE = Module("files", "Pliki")


@MODULE.block("find_files", "Znajdź pliki", "Finds files in a folder. Returns a list of full paths: give save_as, "
              "then use it as the list of an each block. pattern: for example *.epub.", kind="files",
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


@MODULE.block("read_file", "Czytaj plik", "Reads the text of a file: plain text, epub, pdf or docx. lines: empty for the "
              "whole file, or a range such as 10-50. You see only the beginning, but save_as keeps the full text for "
              "later steps.", kind="files",
              path=file("Plik"), lines=text("Linie, np. 10-50 (puste = cały plik)", ""),
              max_chars=number("Najwięcej znaków (0 = bez limitu)", 0, advanced=True))
def read_file(ctx, path, lines, max_chars):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    read = {".epub": read_epub, ".pdf": read_pdf, ".docx": read_docx}.get(source.suffix.lower(), _plain)
    content = read(ctx, source)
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
              kind="files", path=new_file("Plik"), content=long_text("Treść"),
              mode=choice("Tryb", {"new": "nowy plik", "append": "dopisz", "overwrite": "nadpisz"}, "new"),
              separator=text("Między elementami listy (\\n to nowa linia)", "\\n", advanced=True))
def write_file(ctx, path, content, mode, separator):
    target = Path(path).expanduser()
    if not target.is_absolute():
        raise ValueError(f"path must be a full path, got {path}")
    if target.is_dir():
        raise ValueError(f"{path} is a folder, not a file")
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
              "the name.", kind="files", path=file("Plik"))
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
              "new_name renames, for a single file.", kind="files",
              files=files("Pliki lub foldery"), to=folder("Folder docelowy"), new_name=text("Nowa nazwa (tylko dla jednego pliku)", ""),
              if_exists=choice("Gdy plik już tam jest", IF_EXISTS, "stop"))
def move_files(ctx, files, to, new_name, if_exists):
    return _transfer(ctx, "move", files, to, new_name, if_exists)


@MODULE.block("copy_files", "Kopiuj", "Copies files or folders into a folder and returns the list of new paths. The "
              "originals stay. Give the whole list at once. new_name: for a single file. Only overwriting needs the "
              "user's permission.", kind="files",
              files=files("Pliki lub foldery"), to=folder("Folder docelowy"), new_name=text("Nowa nazwa (tylko dla jednego pliku)", ""),
              if_exists=choice("Gdy plik już tam jest", IF_EXISTS, "stop"))
def copy_files(ctx, files, to, new_name, if_exists):
    return _transfer(ctx, "copy", files, to, new_name, if_exists)


@MODULE.block("delete_files", "Usuń", "Moves files or folders to the system trash, so they can be restored. Give the whole "
              "list at once: the user sees all of it in the window and allows it once.", kind="files",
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
