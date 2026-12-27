"""Klocki modułu Pliki, uruchamiane przez silnik tak jak w makrze."""

import docx
import pytest
from ebooklib import epub
from pypdf import PdfWriter

from engine.core import Engine
from engine.macros import MacroError
from engine.server import folders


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
    assert not out["ok"] and "macro_run" in out["error"] and (tmp_path / "a").read_text() == "old"
