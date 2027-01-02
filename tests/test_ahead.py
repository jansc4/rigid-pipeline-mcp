"""Zgody z góry: makro nie pyta o to, co człowiek zaznaczył, a zmiana modelu je wyłącza."""

import pytest

from engine.core import Engine
from engine.macros import MacroError


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "engine")


def make(engine, *steps, name="m", on=True, params=None, **ticked):
    engine.op_create("user", name, params=params, steps=[{"block": "allow_ahead", "args": ticked}, *steps])
    if on:
        engine.op_ahead("user", name)
    return engine.macros[name]


def run(engine, name="m", by="user", **params):
    engine.op_run(by, name, params or None)
    engine.wait(name, 10)
    return engine.runs[name]


def bash(command):
    return {"block": "bash", "args": {"command": command}}


def test_it_runs_without_a_question_only_when_turned_on(engine):
    x = make(engine, bash("echo a"), on=False)
    assert run(engine)["ask"]["consent"] == "bash"
    with pytest.raises(MacroError, match="only the user"):
        engine.op_ahead("model", "m")
    engine.op_reset("user", "m")
    engine.op_ahead("user", "m")
    assert run(engine)["status"] == "done" and not engine.approved
    assert "allowed in advance: screen" in engine.text(x)["permissions"]
    engine.op_ahead("user", "m", False)
    assert run(engine)["ask"]["consent"] == "bash"


def test_what_is_not_ticked_still_asks(engine, tmp_path):
    (tmp_path / "a.txt").write_text("stare")
    write = {"block": "write_file", "args": {"path": str(tmp_path / "a.txt"), "content": "nowe", "mode": "overwrite"}}
    x = make(engine, write, bash("bash -c {co}"), params={"co": "true"})
    assert run(engine)["ask"]["consent"] == "overwrite" and (tmp_path / "a.txt").read_text() == "stare"
    assert [(u["kind"], u["ticked"], u["steps"]) for u in engine.view(x)["ahead"]["uses"]] == [("overwrite", False, [2]), ("values", False, [3])]
    engine.op_reset("user", "m")
    engine.op_change("user", "m", 1, {"overwrite": True, "values": True})
    assert run(engine)["status"] == "done" and (tmp_path / "a.txt").read_text() == "nowe"


def test_a_change_by_the_model_turns_it_off_and_by_the_user_does_not(engine, tmp_path):
    x = make(engine, bash("echo a"))
    engine.op_change("user", "m", 2, {"command": "echo b"})
    assert engine.ahead.is_on(x) and Engine(tmp_path / "engine").ahead.is_on(x)
    engine.op_change("model", "m", 2, {"command": "echo c"})
    assert not engine.ahead.is_on(x) and engine.view(x)["ahead"]["changed"]
    engine.op_edit("user", "m", desc="opis")        # zwykła zmiana człowieka nie zatwierdza zmian modelu
    assert not engine.ahead.is_on(x) and run(engine)["ask"]["consent"] == "bash"
    engine.op_reset("user", "m")
    engine.op_reject("user", "m", 2)
    assert engine.ahead.is_on(x)                    # wróciło dokładnie to, na co była zgoda


def test_it_covers_inserted_macros_until_the_model_changes_them(engine):
    engine.op_create("user", "w", steps=[bash("echo a")])
    engine.op_graph("user", name="g")
    engine.op_add("user", "g", {"block": "allow_ahead"})
    start = next(s["id"] for s in engine.macros["g"]["steps"] if s["block"] == "input")
    engine.op_add("user", "g", {"block": "macro", "args": {"macro": "w"}}, link=[start, "start", "out"])
    engine.op_ahead("user", "g")
    assert run(engine, "g")["status"] == "done", engine.runs["g"]
    assert engine.view(engine.macros["g"])["ahead"]["uses"][0]["macros"] == ["w"]
    assert run(engine, "w")["ask"]["consent"] == "bash"         # samo w środku nie ma zgód
    engine.op_reset("user", "w")
    engine.op_change("user", "w", 1, {"command": "echo b"})
    assert engine.ahead.is_on(engine.macros["g"])
    engine.op_change("model", "w", 1, {"command": "echo c"})
    assert not engine.ahead.is_on(engine.macros["g"]) and run(engine, "g")["ask"]["consent"] == "bash"


def test_values_from_the_model_do_not_reach_files(engine, tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).write_text("x")
    make(engine, {"block": "move_files", "args": {"files": "{co}", "to": str(tmp_path / "do")}}, params={"co": str(tmp_path / "a")})
    assert run(engine, by="model", co=str(tmp_path / "b"))["ask"]["consent"] == "move"
    engine.op_reset("user", "m")
    assert run(engine, by="model")["status"] == "done" and (tmp_path / "do/a").exists()


def test_single_steps_of_the_model_still_ask(engine):
    make(engine, bash("echo a"))
    assert "A question with a button" in engine.do("model", "m", {"block": "bash", "args": {"command": "echo a"}})["error"]


def test_one_block_right_after_start_and_outside_of_loops(engine, tmp_path):
    engine.op_create("user", "m", steps=[{"block": "start", "args": {"folder": str(tmp_path)}}, {"block": "repeat", "args": {"times": 1}, "steps": [bash("echo a")]}])
    with pytest.raises(MacroError, match="outside of loops"):
        engine.op_add("user", "m", {"block": "allow_ahead"}, inside=2)
    engine.op_add("user", "m", {"block": "allow_ahead"})
    assert [s["block"] for s in engine.macros["m"]["steps"]] == ["start", "allow_ahead", "repeat"]
    with pytest.raises(MacroError, match="already has"):
        engine.op_add("user", "m", {"block": "allow_ahead"})
    engine.op_graph("user", macro="m")
    engine.op_delete("user", "m")
