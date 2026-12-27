"""Klocki modułu Pliki, uruchamiane przez silnik tak jak w makrze."""

import docx
import pytest
from ebooklib import epub
from pypdf import PdfWriter

from engine.core import Engine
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
