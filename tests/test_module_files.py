"""Klocki modułu Pliki, uruchamiane przez silnik tak jak w makrze."""

import pytest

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
