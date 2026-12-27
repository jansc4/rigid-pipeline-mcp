"""Klocki modułu Pliki, uruchamiane przez silnik tak jak w makrze."""

import hashlib
import json
import os
import shutil
import wave
from pathlib import Path

import docx
import pytest
from ebooklib import epub
from pypdf import PdfWriter

from engine.core import Engine
from engine.macros import MacroError
from engine.server import chapters, folders


@pytest.fixture
def do(tmp_path):
    engine = Engine(tmp_path / "engine")
    engine.op_create("model", "t")
    return lambda block, **args: engine.do("model", "t", {"block": block, "args": args, "save_as": "x"})


@pytest.fixture
def books(tmp_path):
    root = tmp_path / "książki"
    (root / "serie" / "pusty.epub").mkdir(parents=True)      # folder o nazwie jak plik
    for name in ("b.epub", "a.epub", "notatka.txt", "serie/c.epub"):
        (root / name).write_text("x")
    return root


def test_find_files(do, books):
    names = lambda r: [p.removeprefix(f"{books}/") for p in r["output"]]
    assert names(do("find_files", folder=str(books), pattern="*.epub")) == ["a.epub", "b.epub", "serie/c.epub"]
    assert names(do("find_files", folder=str(books), recursive="nie")) == ["a.epub", "b.epub", "notatka.txt"]
    assert do("find_files", folder=str(books), pattern="*.pdf")["output"] == []
    missing = do("find_files", folder=str(books / "nie-ma"))
    assert not missing["ok"] and "there is no folder" in missing["error"]


def test_folder_choice_lists_only_visible_folders(books):
    (books / ".ukryty").mkdir()
    view = folders(str(books))
    assert view["folders"] == ["serie"] and view["parent"] == str(books.parent)
    assert folders("/nie/ma/takiego")["path"] == folders("")["path"]
    assert folders("/")["parent"] is None


def pdf_with_text(path, text):
    """Najmniejszy PDF z jedną linią tekstu; pypdf sam nie umie jej dopisać."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    data, starts = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        starts.append(len(data))
        data += b"%d 0 obj%s endobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % s for s in starts)
    path.write_bytes(data + b"xref\n0 6\n0000000000 65535 f \n" + table
                     + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(data))


@pytest.mark.parametrize("lines, expected", [
    ("", "1\n2\n3\n4\n"), ("2-3", "2\n3\n"), ("3-", "3\n4\n"), ("2", "2\n"), (2, "2\n"), ("3–9", "3\n4\n"),
])
def test_read_lines(do, tmp_path, lines, expected):
    (tmp_path / "a.txt").write_text("1\n2\n3\n4\n")
    assert do("read_file", path=str(tmp_path / "a.txt"), lines=lines)["output"] == expected


@pytest.mark.parametrize("lines, message", [("9-10", "only 4 lines"), ("3-2", "10-50"), ("abc", "10-50"), ("0-2", "10-50")])
def test_wrong_lines_are_explained(do, tmp_path, lines, message):
    (tmp_path / "a.txt").write_text("1\n2\n3\n4\n")
    assert message in do("read_file", path=str(tmp_path / "a.txt"), lines=lines)["error"]


def test_model_sees_the_beginning_and_later_steps_get_everything(tmp_path):
    (tmp_path / "long.txt").write_text("zażółć\n" * 1000)
    engine = Engine(tmp_path / "engine")
    engine.op_create("model", "t")
    out = engine.do("model", "t", {"block": "read_file", "args": {"path": str(tmp_path / "long.txt")}, "save_as": "tekst"})
    assert len(out["output"]) < 800 and "7000 characters" in out["output"]
    assert len(str(engine.text(engine._macro("t")))) < 1500
    assert len(str(engine.view(engine._macro("t"))["run"])) < 2500
    assert engine.runs["t"]["values"]["tekst"] == "zażółć\n" * 1000
    limited = engine.do("model", "t", {"block": "read_file", "args": {"path": str(tmp_path / "long.txt"), "max_chars": 6}})
    assert limited["output"] == "zażółć"


def test_books_and_documents(do, tmp_path):
    book = epub.EpubBook()
    book.set_identifier("x")
    pages = [epub.EpubHtml(title=t, file_name=f"{t}.xhtml", content=c) for t, c in (
        ("drugi", "<h1>Rozdział 2</h1><p>Zażółć <b>gęślą</b>\n jaźń.</p><!-- nie --><style>p{}</style><p>Koniec<br/>wiersza</p>"),
        ("pierwszy", "<h1>Rozdział 1</h1><div>Początek</div>"))]
    for page in pages:
        book.add_item(page)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", pages[1], pages[0]]
    epub.write_epub(str(tmp_path / "a.epub"), book)
    assert do("read_file", path=str(tmp_path / "a.epub"))["output"] == (
        "Rozdział 1\nPoczątek\n\nRozdział 2\nZażółć gęślą jaźń.\nKoniec\nwiersza")

    document = docx.Document()
    document.add_paragraph("Przed tabelą")
    document.add_table(1, 2).rows[0].cells[1].text = "B"
    document.add_paragraph("Po tabeli")
    document.save(str(tmp_path / "a.docx"))
    assert do("read_file", path=str(tmp_path / "a.docx"))["output"] == "Przed tabelą\n\tB\nPo tabeli"

    pdf_with_text(tmp_path / "a.pdf", "Hello PDF")
    assert do("read_file", path=str(tmp_path / "a.pdf"))["output"] == "Hello PDF"
    scan = PdfWriter()
    scan.add_blank_page(100, 100)
    scan.write(str(tmp_path / "scan.pdf"))
    assert "no text in scan.pdf" in do("read_file", path=str(tmp_path / "scan.pdf"))["error"]


def test_not_a_text_file(do, tmp_path):
    (tmp_path / "x.bin").write_bytes(b"\x00\xff\x10")
    assert "not a text file" in do("read_file", path=str(tmp_path / "x.bin"))["error"]
    assert "there is no file" in do("read_file", path=str(tmp_path / "nie-ma"))["error"]
    (tmp_path / "win.txt").write_bytes("zażółć\r\nx".encode("utf-16"))
    assert do("read_file", path=str(tmp_path / "win.txt"))["output"] == "zażółć\nx"


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "engine")


def finish(engine, *steps):
    engine.op_create("model", "w", steps=list(steps))
    engine.op_run("model", "w")
    engine.wait("w", 5)
    return engine.runs["w"]


def write(path, content, **args):
    return {"block": "write_file", "args": {"path": str(path), "content": content, **args}}


def test_new_file_never_replaces(do, tmp_path):
    target = tmp_path / "nowy" / "a.txt"
    assert do("write_file", path=str(target), content="raz")["output"] == str(target)
    assert "already exists" in do("write_file", path=str(target), content="dwa")["error"]
    assert target.read_text() == "raz"
    assert do("write_file", path=str(target), content="dwa\n", mode="append")["ok"]
    assert do("write_file", path=str(target), content="trzy", mode="append")["ok"]
    assert target.read_text() == "raz\ndwa\ntrzy"
    assert "is a folder" in do("write_file", path=str(tmp_path), content="x")["error"]
    assert "full path" in do("write_file", path="a.txt", content="x")["error"]


def test_whole_results_go_straight_to_a_file(engine, tmp_path):
    long = "zażółć\n" * 5000
    (tmp_path / "in.txt").write_text(long)
    run = finish(
        engine,
        {"block": "read_file", "args": {"path": str(tmp_path / "in.txt")}, "save_as": "tekst"},
        write(tmp_path / "copy.txt", "{tekst}"),
        {"block": "find_files", "args": {"folder": str(tmp_path), "pattern": "*.txt"}, "save_as": "pliki"},
        write(tmp_path / "list.md", "{pliki}"),
        write(tmp_path / "list.csv", "{pliki}", separator=";"),
    )
    assert run["status"] == "done", run
    assert (tmp_path / "copy.txt").read_text() == long
    paths = [str(tmp_path / "copy.txt"), str(tmp_path / "in.txt")]
    assert (tmp_path / "list.md").read_text() == "\n".join(paths) + "\n"
    assert (tmp_path / "list.csv").read_text() == ";".join(paths)


def test_overwriting_asks_the_user_once_per_run(engine, tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).write_text("old")
    run = finish(engine, {"block": "each", "args": {"list": ["a", "b"]}, "steps": [
        write(f"{tmp_path}/{{item}}", "new", mode="overwrite")]})
    assert run["status"] == "waiting" and run["ask"]["subject"] == str(tmp_path / "a")
    assert "Only the user" in engine.text(engine._macro("w"))["next"]
    for refused in (lambda: engine.op_resume("model", "w", answer="yes"), lambda: engine.op_allow("model", "w")):
        with pytest.raises(MacroError, match="only the user"):
            refused()
    assert (tmp_path / "a").read_text() == "old"
    engine.op_allow("user", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "done"
    assert (tmp_path / "a").read_text() == (tmp_path / "b").read_text() == "new"
    engine.op_run("user", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "waiting"      # nowe uruchomienie, nowa zgoda


def test_refused_overwrite_changes_nothing_and_can_be_fixed(engine, tmp_path):
    (tmp_path / "a").write_text("old")
    finish(engine, write(tmp_path / "a", "new", mode="overwrite"))
    engine.op_allow("user", "w", yes=False)
    assert engine.runs["w"]["status"] == "failed" and (tmp_path / "a").read_text() == "old"
    engine.op_change("model", "w", 1, {"path": str(tmp_path / "b")})
    engine.op_resume("model", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "done" and (tmp_path / "b").read_text() == "new"


def test_changing_a_waiting_step_asks_again(engine, tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).write_text("old")
    finish(engine, write(tmp_path / "a", "new", mode="overwrite"))
    engine.op_change("model", "w", 1, {"path": str(tmp_path / "b")})
    with pytest.raises(MacroError, match="nothing waits"):
        engine.op_allow("user", "w")
    engine.op_resume("model", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["ask"]["subject"] == str(tmp_path / "b")


def test_trying_an_overwrite_does_not_skip_the_permission(do, tmp_path):
    (tmp_path / "a").write_text("old")
    out = do("write_file", path=str(tmp_path / "a"), content="new", mode="overwrite")
    assert not out["ok"] and "repeat this call" in out["error"] and (tmp_path / "a").read_text() == "old"


# --- przenieś, kopiuj, usuń -----------------------------------------------

@pytest.fixture
def trash(monkeypatch, tmp_path):
    """Kosz w folderze testu, żeby nie zaśmiecać prawdziwego."""
    folder = tmp_path / "kosz"
    folder.mkdir()

    def fake(path):
        os.rename(path, folder / os.path.basename(path))
    monkeypatch.setattr("send2trash.send2trash", fake)
    return folder


@pytest.fixture
def stuff(tmp_path):
    root = tmp_path / "stuff"
    (root / "dir").mkdir(parents=True)
    for name in ("a.txt", "b.txt", "dir/c.txt"):
        (root / name).write_text(name)
    (root / "out").mkdir()
    return root


def names(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def block(name, files, **args):
    return {"block": name, "args": {"files": [str(f) for f in files], **{k: str(v) for k, v in args.items()}}, "save_as": "out"}


def allow(engine):
    engine.op_allow("user", "w")
    engine.wait("w", 5)
    return engine.runs["w"]


def test_move_shows_the_whole_list_and_asks_once(engine, stuff):
    run = finish(engine, block("move_files", [stuff / "a.txt", stuff / "b.txt", stuff / "dir"], to=stuff / "out"))
    assert run["status"] == "waiting" and names(stuff / "out") == []
    assert [(p["path"], p["size"], p["folder"]) for p in run["ask"]["plan"]] == [
        (str(stuff / "a.txt"), 5, False), (str(stuff / "b.txt"), 5, False), (str(stuff / "dir"), 9, True)]
    assert "3 files" in engine.text(engine._macro("w"))["question"]
    run = allow(engine)
    assert run["status"] == "done", run
    assert names(stuff) == ["out/a.txt", "out/b.txt", "out/dir/c.txt"]
    assert run["values"]["out"][0] == str(stuff / "out" / "a.txt")
    journal = [json.loads(line) for line in (engine.folder / "journal.jsonl").read_text().splitlines()]
    assert [(j["action"], j["macro"]) for j in journal] == [("move", "w")] * 3 and journal[0]["to"].endswith("out/a.txt")


def test_existing_targets_stop_everything(engine, stuff):
    (stuff / "out" / "b.txt").write_text("old")
    run = finish(engine, block("move_files", [stuff / "a.txt", stuff / "b.txt"], to=stuff / "out"))
    assert run["status"] == "failed" and "b.txt. Nothing was changed" in run["error"]
    engine.op_change("user", "w", 1, {"if_exists": "number"})
    engine.op_resume("user", "w")
    engine.wait("w", 5)
    allow(engine)
    assert names(stuff / "out") == ["a.txt", "b (2).txt", "b.txt"]
    assert (stuff / "out" / "b.txt").read_text() == "old"


def test_replaced_file_goes_to_trash(engine, stuff, trash):
    (stuff / "out" / "a.txt").write_text("old")
    run = finish(engine, block("copy_files", [stuff / "a.txt", stuff / "b.txt"], to=stuff / "out", if_exists="overwrite"))
    assert [p["replaces"] for p in run["ask"]["plan"]] == [True, False]
    assert allow(engine)["status"] == "done"
    assert (stuff / "out" / "a.txt").read_text() == "a.txt" and (trash / "a.txt").read_text() == "old"
    assert (stuff / "a.txt").exists()


def test_copy_does_not_ask_and_renames_one(engine, stuff):
    run = finish(engine, block("copy_files", [stuff / "a.txt"], to=stuff / "nowy", new_name="x.txt"),
                 block("copy_files", [stuff / "dir", stuff / "dir/c.txt"], to=stuff / "nowy"))
    assert run["status"] == "done", run
    assert names(stuff / "nowy") == ["dir/c.txt", "x.txt"]


def test_delete_goes_to_trash_after_permission(engine, stuff, trash):
    run = finish(engine, block("delete_files", [stuff / "a.txt", stuff / "dir", stuff / "a.txt"]))
    assert run["status"] == "waiting" and len(run["ask"]["plan"]) == 2 and (stuff / "a.txt").exists()
    engine.op_allow("user", "w", yes=False)
    assert names(trash) == [] and (stuff / "a.txt").exists()
    engine.op_resume("user", "w")
    engine.wait("w", 5)
    assert allow(engine)["status"] == "done"
    assert names(trash) == ["a.txt", "dir/c.txt"] and names(stuff) == ["b.txt"]


def test_permission_covers_only_the_list_that_was_shown(engine, stuff, trash):
    listed = {"block": "set", "args": {"value": f"{stuff}/a.txt"}, "save_as": "lista"}
    run = finish(engine, listed, {"block": "delete_files", "args": {"files": "{lista}"}})
    engine.op_add("model", "w", {"block": "set", "args": {"value": f"{stuff}/b.txt"}, "save_as": "lista"}, before=2)
    run["values"]["lista"] = f"{stuff}/b.txt"       # lista zmieniona już po pokazaniu
    run = allow(engine)
    assert run["status"] == "waiting" and run["ask"]["plan"][0]["path"] == f"{stuff}/b.txt" and names(trash) == []


def test_half_done_list_is_finished_without_repeating(engine, stuff, monkeypatch):
    real, broken = shutil.move, [True]

    def move(source, target):
        if source.endswith("b.txt") and broken:
            broken.pop()
            raise OSError("disk problem")
        return real(source, target)
    monkeypatch.setattr("modules.files.shutil.move", move)
    finish(engine, block("move_files", [stuff / "a.txt", stuff / "b.txt"], to=stuff / "out"))
    assert allow(engine)["error"] == "disk problem" and names(stuff / "out") == ["a.txt"]
    engine.op_resume("model", "w")                  # ten sam zatwierdzony plan: bez drugiego pytania
    engine.wait("w", 5)
    run = engine.runs["w"]
    assert run["status"] == "done" and names(stuff / "out") == ["a.txt", "b.txt"]
    assert len(run["values"]["out"]) == 2 and run["memory"] == {}


@pytest.mark.parametrize("name, files, args, message", [
    ("move_files", ["a.txt", "brak"], {"to": "out"}, "there is no file"),
    ("move_files", ["a.txt"], {"to": ""}, "already in this folder"),
    ("move_files", ["dir"], {"to": "dir/x"}, "into itself"),
    ("move_files", ["a.txt", "b.txt"], {"to": "out", "new_name": "x"}, "single file"),
    ("copy_files", ["a.txt"], {"to": "out", "new_name": "../x"}, "without a folder"),
    ("copy_files", ["a.txt"], {"to": "b.txt"}, "is a file"),
    ("copy_files", ["a.txt"], {"to": "", "if_exists": "overwrite"}, "replace itself"),
])
def test_bad_lists_change_nothing(engine, stuff, name, files, args, message):
    before = names(stuff)
    args = {**args, "to": stuff / args["to"]}
    run = finish(engine, block(name, [stuff / f for f in files], **args))
    assert run["status"] == "failed" and message in run["error"], run["error"]
    assert names(stuff) == before


def test_home_folder_can_not_be_deleted(engine):
    assert "home folder" in finish(engine, block("delete_files", [Path.home()]))["error"]


def test_file_hash(do, stuff):
    (stuff / "copy").write_text("a.txt")
    one, two = (do("file_hash", path=str(stuff / n))["output"] for n in ("a.txt", "copy"))
    assert one == two == hashlib.sha1(b"a.txt").hexdigest()


# --- rozeznanie -----------------------------------------------------------

@pytest.fixture
def novel(tmp_path):
    book = epub.EpubBook()
    book.set_identifier("urn:isbn:978-83-1")
    book.set_title("Solaris")
    book.set_language("pl")
    book.add_author("Stanisław Lem")
    book.add_metadata("DC", "date", "1961-05-01")
    pages = [epub.EpubHtml(title=t, file_name=f"{n}.xhtml", content=c) for n, (t, c) in enumerate((
        ("Okładka", "<img src='x.png'/>"), ("Przybysz", "<h1>I</h1><p>pierwszy</p>"),
        ("Solaryści", "<h1>II</h1><p>drugi</p>"), ("", "<p>Bez tytułu</p>")))]
    for page in pages:
        book.add_item(page)
    book.toc = (epub.Link("1.xhtml", "Przybysz", "a"), (epub.Section("Część druga"), (epub.Link("2.xhtml#x", "Solaryści", "b"),)))
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *pages]
    path = tmp_path / "solaris.epub"
    epub.write_epub(str(path), book)
    return path


def test_metadata_has_the_same_names_for_every_type(engine, novel, tmp_path):
    run = finish(engine, {"block": "get_metadata", "args": {"path": str(novel)}, "save_as": "m"},
                 {"block": "log", "args": {"text": "{m.author} - {m.title} ({m.year}) {m.series}{m.ext}"}})
    assert run["log"][0]["text"] == "Stanisław Lem - Solaris (1961) .epub", run
    assert run["values"]["m"]["isbn"] == "978-83-1"
    assert "autor: Stanisław Lem" in run["steps"][engine._macro("w")["steps"][0]["id"]]["view"]
    with wave.open(str(tmp_path / "x.wav"), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(8000), f.writeframes(b"\0" * 16000)
    (tmp_path / "x.txt").write_text("x")
    fields = set(run["values"]["m"])
    for name, kind in (("x.wav", "audio"), ("x.txt", "other")):
        engine.op_create("model", name)
        engine.do("model", name, {"block": "get_metadata", "args": {"path": str(tmp_path / name)}, "save_as": "m"})
        data = engine.runs[engine._macro(name)["id"]]["values"]["m"]
        assert set(data) == fields and data["type"] == kind and data["author"] == ""
        assert data["seconds"] == (1.0 if kind == "audio" else "")


def test_chapters_have_the_same_numbers_everywhere(do, engine, novel):
    out = do("get_metadata", path=str(novel))
    assert "1. Przybysz\n2. Część druga / Solaryści\n3. Bez tytułu" in out["text"]
    assert [c["title"] for c in chapters(str(novel))["chapters"]] == ["Przybysz", "Część druga / Solaryści", "Bez tytułu"]
    assert do("read_file", path=str(novel), chapters="2")["output"] == "II\ndrugi"
    assert do("read_file", path=str(novel), chapters="1, 3")["output"] == "I\npierwszy\n\nBez tytułu"
    assert "chapters 1-3" in do("read_file", path=str(novel), chapters="2-4")["error"]
    assert "1,3-5" in do("read_file", path=str(novel), chapters="x")["error"]
    run = finish(engine, {"block": "get_metadata", "args": {"path": str(novel)}, "save_as": "m"},
                 {"block": "each", "args": {"list": "{m.chapters}"}, "steps": [
                     {"block": "read_file", "args": {"path": str(novel), "chapters": "{i}"}, "save_as": "t"},
                     {"block": "log", "args": {"text": "{item}: {t}"}}]})
    assert run["log"][1]["text"] == "Część druga / Solaryści: II\ndrugi", run


def test_folder_summary_is_short_and_the_tree_is_optional(do, stuff):
    (stuff / "node_modules").mkdir()
    (stuff / "node_modules" / "x.js").write_text("x")
    short = do("analyze_folder", folder=str(stuff))
    assert short["text"] == ""
    assert short["output"] == {"files": 3, "folders": 2, "size": "19 B", "bytes": 19, "types": {".txt": 3}}
    tree = do("analyze_folder", folder=str(stuff), tree=True, depth=1, per_folder=4)["text"].splitlines()
    assert tree[1:] == ["  dir/", "  node_modules/ (pominięty)", "  out/", "  a.txt  5 B", "  … i jeszcze 1"]


def test_looking_without_saving(engine, stuff):
    engine.op_create("model", "t")
    out = engine.do("model", "t", {"block": "analyze_folder", "args": {"folder": str(stuff)}, "save_as": "x"}, save=False)
    assert out["ok"] and engine._macro("t")["steps"] == [] and "t" not in engine.runs
