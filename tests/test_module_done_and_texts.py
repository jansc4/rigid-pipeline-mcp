"""„Już było?”, „Zrobione”, „Obróbka tekstu” i „Czekaj na plik”."""

import os
import threading
import time

import pytest

from engine import starts
from engine.blocks import Context
from engine.core import Engine
from engine.macros import MacroError
from modules.files import wait_file
from modules.texts import edit_text
from test_engine import said, until
from test_graph import Draw, engine  # noqa: F401
from test_session import WORD, on_disk


def go(e, name="g"):
    e.op_run("user", name)
    return until(e, name)


def worker(e, name="g", remember="now", fails="nic", list_name=""):
    """Pętla po a, b, c: nowe pozycje idą do pracy, która dla jednej z nich się wywraca."""
    g = Draw(e, name)
    g.add("loop", "each", list=["a", "b", "c"])
    g.add("seen", "seen_before", inside="loop", remember=remember, list=list_name)
    g.add("work", "bash", inside="loop", command=f"test {{item}} != {fails}")
    g.add("log", "log", inside="loop", text="praca {item}")
    g.add("done", "mark_done", inside="loop", list=list_name)
    g.link("start.start -> loop.enter", "loop.each -> seen.enter", "loop.item -> seen.field.value", "seen.new -> work.enter", "seen.known -> loop.next",
           "work.ok -> log.enter", "log.ok -> done.enter", "loop.item -> done.field.value")
    e.approved.setdefault(g.x["id"], [])
    return g


def finish(e, name="g"):
    run = go(e, name)
    while run["status"] == "waiting":
        e.op_allow("user", name)
        run = until(e, name)
    return run


def test_the_list_lasts_after_a_restart(engine):  # noqa: F811
    worker(engine)
    assert said(finish(engine)) == ["praca a", "praca b", "praca c"]
    again = Engine(engine.folder)
    assert said(finish(again)) == []
    worker(again, "inne")
    assert len(said(finish(again, "inne"))) == 3            # każde makro ma własną listę


def test_unfinished_work_comes_back_only_with_later(engine):  # noqa: F811
    for remember, left in (("now", ["praca c"]), ("later", ["praca b", "praca c"])):
        g = worker(engine, remember, remember, fails="b")
        assert finish(engine, remember)["status"] == "failed"
        engine.op_change("user", remember, g.ids["work"], {"command": "true {item}"})
        assert said(finish(engine, remember)) == left


def test_a_named_list_is_shared_and_can_be_cleared(engine):  # noqa: F811
    worker(engine, "jeden", list_name="Zdjęcia")
    worker(engine, "dwa", list_name=" zdjęcia ")
    assert len(said(finish(engine, "jeden"))) == 3 and said(finish(engine, "dwa")) == []
    engine.op_create("user", "z", steps=[{"block": "mark_done", "args": {"do": "forget", "value": "b", "list": "zdjęcia"}}])
    go(engine, "z")
    assert said(finish(engine, "dwa")) == ["praca b"]
    engine.op_change("user", "z", 1, {"do": "clear"})
    go(engine, "z")
    assert len(said(finish(engine, "dwa"))) == 3


def test_the_list_does_not_hold_the_values(engine, tmp_path):  # noqa: F811
    engine.op_create("user", "z", steps=[{"block": "seen_before", "args": {"value": "{gdzie}"}, "save_as": "x"}], params={"gdzie": ""})
    assert "no value" in go(engine, "z")["error"]
    engine.op_run("user", "z", params={"gdzie": "Tajny folder 77"})
    until(engine, "z")
    assert [p.name for p in on_disk(tmp_path, "Tajny folder 77") if "done" in p.name] == []
    engine.op_create("user", "h", steps=[{"block": "ask", "args": {"question": "?", "answer": "password", "popup": False}}, {"block": "seen_before", "args": {"value": "{answer}"}}])
    go(engine, "h")
    engine.op_resume("user", "h", answer=WORD)
    assert "can't take a password" in until(engine, "h")["error"]


CHAPTER = "Reklama\r\nRozdział 1\n\n\n\nTekst   tu.\n[przypis 1] Dalej. [PRZYPIS 2] Koniec\nPrzejdź do następnego rozdziału"


@pytest.mark.parametrize("args, wanted", [
    ({"content": "a.b.A", "do": "replace", "find": "A", "put": "\\1$&"}, "\\1$&.b.\\1$&"),
    ({"content": "a.b.A", "do": "replace", "find": "A", "case": "same"}, "a.b."),
    ({"content": "Zdjęcie - Anna Nowak - Opera", "do": "take", "start": " - ", "end": " - "}, "Anna Nowak"),
    ({"content": "Zdjęcie - Anna", "do": "take", "start": " - "}, "Anna"),
    ({"content": "Anna | Opera", "do": "take", "end": "|"}, "Anna"),
    ({"content": "Anna", "do": "take", "start": "|"}, ""),
    ({"content": "Anna", "do": "take", "end": "|"}, ""),
    ({"content": CHAPTER, "do": "drop", "start": "[przypis", "end": "]"}, CHAPTER.replace("[przypis 1]", "").replace("[PRZYPIS 2]", "")),
    ({"content": "ab [x", "do": "drop", "start": "[", "end": "]"}, "ab [x"),
    ({"content": "śmieci START treść", "do": "drop", "end": "start"}, " treść"),
    ({"content": "treść KONIEC śmieci KONIEC", "do": "drop", "start": "koniec"}, "treść "),
    ({"content": "a\nPrzejdź dalej\nb", "do": "drop_lines", "find": "przejdź"}, "a\nb"),
    ({"content": CHAPTER, "do": "tidy"}, "Reklama\nRozdział 1\n\nTekst tu.\n[przypis 1] Dalej. [PRZYPIS 2] Koniec\nPrzejdź do następnego rozdziału"),
    ({"content": "a, b,,c", "do": "split", "between": ","}, ["a", "b", "c"]),
    ({"content": "a\n\nb", "do": "split"}, ["a", "b"]),
    ({"content": ["a", 2, None], "do": "join", "between": ", "}, "a, 2, "),
    ({"content": ["a", "b"], "do": "join"}, "a\nb"),
    ({"content": 12.5, "do": "replace", "find": ".", "put": ","}, "12,5"),
])
def test_edit_text(args, wanted):
    default = {"find": "", "put": "", "start": "", "end": "", "between": "\\n", "case": "any"}
    assert edit_text(Context(), **{**default, **args}) == wanted


def test_edit_text_stays_quick():
    started = time.monotonic()
    edit_text(Context(), "[" * 300_000, "drop", "", "", "[", "]", "", "any")
    assert time.monotonic() - started < 2


def test_edit_text_in_both_kinds_of_macros(engine):  # noqa: F811
    engine.op_create("user", "z", steps=[{"block": "edit_text", "args": {"content": "a;b", "do": "split", "between": ";"}, "save_as": "l"},
                                         {"block": "each", "args": {"list": "{l}"}, "steps": [{"block": "log", "args": {"text": "{item}"}}]}])
    assert engine.view(engine._macro("z"))["problems"] == []
    assert said(go(engine, "z")) == ["a", "b"]
    g = Draw(engine)
    g.add("cut", "edit_text", content="a;b", do="split", between=";")
    g.add("loop", "each")
    g.add("log", "log", inside="loop", text="{item}")
    g.link("start.start -> loop.enter", "cut.result -> loop.field.list", "loop.each -> log.enter")
    assert said(go(engine)) == ["a", "b"]


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(starts, "SETTLE", 0.6)


def test_wait_file_takes_only_whole_new_files(quick, tmp_path):
    (tmp_path / "stary.mp3").write_text("x")
    time.sleep(0.05)
    ctx = Context(shared={"began": time.time()})
    time.sleep(0.05)

    def download():
        with open(tmp_path / "nowy.mp3.opdownload", "w") as f:
            for _ in range(8):
                f.write("część")
                f.flush()
                time.sleep(0.2)
        os.rename(tmp_path / "nowy.mp3.opdownload", tmp_path / "nowy.mp3")
    thread = threading.Thread(target=download)
    thread.start()
    started = time.monotonic()
    assert wait_file(ctx, str(tmp_path), "*.mp3", "new", 10) == str(tmp_path / "nowy.mp3")
    assert time.monotonic() - started > 1.9
    thread.join()
    with pytest.raises(ValueError, match="no whole file"):          # ten sam plik drugi raz nie jest nowy
        wait_file(ctx, str(tmp_path), "*.mp3", "new", 1)
    (tmp_path / "drugi.mp3").write_text("y")
    assert wait_file(ctx, str(tmp_path), "*.mp3", "new", 5).endswith("drugi.mp3")


def test_wait_file_sees_a_file_held_open(quick, tmp_path):
    with open(tmp_path / "a.txt", "w") as f:
        f.write("część")
        f.flush()
        with pytest.raises(ValueError, match="still being written: a.txt"):
            wait_file(Context(), str(tmp_path), "*", "any", 1.5)
    assert wait_file(Context(), str(tmp_path), "a.txt", "any", 3).endswith("a.txt")
    with pytest.raises(ValueError, match="no folder"):
        wait_file(Context(), str(tmp_path / "brak"), "*", "any", 1)


def test_wait_file_in_a_loop_gives_the_next_one_each_round(quick, engine, tmp_path_factory):  # noqa: F811
    here = tmp_path_factory.mktemp("Pobrane")
    engine.op_create("user", "z", steps=[{"block": "repeat", "args": {"times": 2}, "steps": [
        {"block": "write_file", "args": {"path": str(here / "{i}.txt"), "content": "{i}"}},
        {"block": "wait_file", "args": {"folder": str(here), "timeout": 5}, "save_as": "plik"}, {"block": "log", "args": {"text": "{plik}"}}]}])
    run = go(engine, "z")
    assert run["status"] == "done", (run["error"], run["ask"])
    assert [t[-5:] for t in said(run)] == ["1.txt", "2.txt"]
