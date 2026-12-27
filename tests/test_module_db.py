"""Klocki bazy danych: SQLite w pliku tymczasowym."""

import sqlite3

import pytest

from engine.core import Engine
from engine.macros import bind_sql

BOOKS = [{"title": "Solaris", "author": "Lem", "year": 1961}, {"title": "Głos Pana", "author": "Lem", "year": 1968},
         {"title": "D'Artagnan", "author": "Żuławski", "year": None}]


@pytest.fixture
def engine(tmp_path):
    e = Engine(tmp_path / "engine")
    e.op_create("model", "t")
    return e


@pytest.fixture
def do(engine):
    def _do(block, **args):
        return engine.do("model", "t", {"block": block, "args": args, "save_as": "x"})
    return _do


@pytest.fixture
def books(do):
    assert do("save_rows", rows=BOOKS, table="books", key="title")["output"] == {"added": 3, "updated": 0, "skipped": 0}


def rows(engine):
    return engine.runs["t"]["values"]["x"]


def query(engine, text):
    con = sqlite3.connect(engine.settings()["db"])
    try:
        return con.execute(text).fetchall()
    finally:
        con.close()


def run(engine, *steps):
    if "w" in engine.macros:
        engine.op_delete("user", "w")
    engine.op_create("model", "w", steps=list(steps))
    engine.op_run("model", "w")
    engine.wait("w", 5)
    return engine.runs["w"]


def allow(engine):
    engine.op_allow("user", "w")
    engine.wait("w", 5)
    return engine.runs["w"]


def test_save_again_skips_or_updates(engine, do, books):
    changed = [{"title": "Solaris", "author": "Stanisław Lem", "year": 1961}, {"title": "Eden", "author": "Lem", "year": 1959}]
    assert do("save_rows", rows=changed, table="BOOKS", key="title")["output"] == {"added": 1, "updated": 0, "skipped": 1}
    assert do("save_rows", rows=changed, table="books", key="title", if_exists="update")["output"]["updated"] == 2
    assert query(engine, "SELECT author FROM books WHERE title = 'Solaris'") == [("Stanisław Lem",)]
    assert query(engine, "SELECT type FROM pragma_table_info('books')") == [("TEXT",), ("TEXT",), ("INTEGER",)]


def test_columns_are_matched_with_fields(engine, do):
    source = [{"m": {"author": "Lem"}, "tags": ["a", "b"], "ok": True}]
    do("save_rows", rows=source, table="t", columns=["writer = m.author", "tags", "status = 'nowa'", "ok = ok"])
    assert query(engine, "SELECT * FROM t") == [("Lem", '["a", "b"]', "nowa", 1)]
    assert "no field 'autor'" in do("save_rows", rows=source, table="t", columns={"writer": "autor"})["error"]
    assert do("save_rows", rows="a\nb", table="plain")["ok"]
    assert query(engine, "SELECT value FROM plain") == [("a",), ("b",)]


def test_all_rows_or_none(engine, do, books):
    out = do("save_rows", rows=[{"title": "Nowa"}, {"title": "Solaris"}], table="books")      # druga łamie unikalność
    assert "UNIQUE" in out["error"] and len(query(engine, "SELECT * FROM books")) == 3
    assert "no column 'tytul'; there are: title, author, year" in do("save_rows", rows=[{"tytul": "x"}], table="books")["error"]


@pytest.mark.parametrize("filter, titles", [
    ([], ["D'Artagnan", "Głos Pana", "Solaris"]), (["year > 1961"], ["Głos Pana"]), (["year >= 1961", "title contains SOL"], ["Solaris"]),
    ("author contains żuł", ["D'Artagnan"]), (["year empty"], ["D'Artagnan"]), (["year not empty", "author != Lem"], []),
    (["title = D'Artagnan"], ["D'Artagnan"]), (["title = x' OR '1'='1"], []),
])
def test_filters(engine, do, books, filter, titles):
    out = do("get_rows", table="books", filter=filter, sort="title")
    assert out["ok"], out
    assert [r["title"] for r in rows(engine)] == titles


def test_sort_limit_and_mistakes(engine, do, books):
    do("get_rows", table="books", sort="year", descending=True, limit=1)
    assert rows(engine)[0]["title"] == "Głos Pana"
    assert "there are: books" in do("get_rows", table="ksiazki")["error"]
    assert "there are: title, author, year" in do("get_rows", table="books", filter=["rok = 1"])["error"]
    assert "year > 1960" in do("get_rows", table="books", filter=["year"])["error"]
    assert "save_rows creates it" in do("get_rows", table="books", db="/tmp/nie-ma-takiej.db")["error"]


def test_a_value_can_not_add_its_own_condition(engine, books):
    out = run(engine, {"block": "set", "args": {"value": "Lem\nyear = 1961"}, "save_as": "kto"},
              {"block": "get_rows", "args": {"table": "books", "filter": "author = {kto}"}, "save_as": "r"})
    assert out["status"] == "done" and out["values"]["r"] == []


def test_delete_shows_rows_asks_and_backs_up(engine, books):
    out = run(engine, {"block": "delete_rows", "args": {"table": "books", "filter": ["author = Lem"]}, "save_as": "d"})
    assert out["status"] == "waiting" and out["ask"]["subject"] == "2 rows from books"
    assert "title: Solaris" in out["ask"]["plan"][0]["text"] and len(query(engine, "SELECT * FROM books")) == 3
    assert allow(engine)["values"]["d"] == {"deleted": 2}
    assert query(engine, "SELECT title FROM books") == [("D'Artagnan",)]
    (backup,) = (engine.folder / "backups").glob("*.db")
    assert len(sqlite3.connect(backup).execute("SELECT * FROM books").fetchall()) == 3
    again = run(engine, {"block": "delete_rows", "args": {"table": "books", "filter": ["author = Lem"]}, "save_as": "d"})
    assert again["status"] == "done" and again["values"]["d"] == {"deleted": 0}


def test_sql_reads_at_once_but_changes_wait(engine, books):
    out = run(engine, {"block": "set", "args": {"value": "D'Art"}, "save_as": "co"},
              {"block": "sql", "args": {"query": "SELECT title FROM books WHERE title LIKE '{co}%'"}, "save_as": "r"})
    assert out["values"]["r"] == [{"title": "D'Artagnan"}], out
    for statement in ("UPDATE books SET year = 1 WHERE author = 'Lem'",
                      "WITH x AS (SELECT 1) UPDATE books SET year = 1 WHERE author = 'Lem'"):
        out = run(engine, {"block": "sql", "args": {"query": statement}, "save_as": "r"})
        assert out["status"] == "waiting" and out["ask"]["plan"][0]["text"] == statement
        assert query(engine, "SELECT count(*) FROM books WHERE year = 1") == [(0,)]
    assert allow(engine)["values"]["r"] == {"changed": 2}
    assert run(engine, {"block": "sql", "args": {"query": "ATTACH 'x.db' AS y"}})["status"] == "failed"
    assert run(engine, {"block": "sql", "args": {"query": "SELECT 1; DROP TABLE books"}})["status"] == "failed"
    assert run(engine, {"block": "sql", "args": {"query": "SELEC"}})["status"] == "waiting"       # nieznane: traktuj jak zmianę


def test_values_in_sql_never_become_code():
    names = {"x": "a'; DROP", "n": 5, "l": [1]}
    assert bind_sql("a = {x} AND b = '{x}' AND c LIKE '%{x}_{n}' AND d = '{{y}}' AND e = 'it''s'", names) == (
        "a = ? AND b = ? AND c LIKE ('%' || ? || '_' || ?) AND d = '{y}' AND e = 'it''s'", ["a'; DROP", "a'; DROP", "a'; DROP", 5])
    assert bind_sql("{l}", names) == ("?", ["[1]"])


def test_default_database_can_be_changed(engine, do, tmp_path):
    engine.set_default_db(str(tmp_path / "moja.db"))
    do("save_rows", rows=[{"a": 1}], table="t")
    assert (tmp_path / "moja.db").is_file() and Engine(engine.folder).settings()["db"] == str(tmp_path / "moja.db")
