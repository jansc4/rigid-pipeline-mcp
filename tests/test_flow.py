"""Co klocki dają i czego brakuje w makrze, zanim ruszy."""

import pytest

from engine import flow
from engine.core import Engine


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path)


def problems(engine, *steps, params=None):
    if "w" in engine.macros:
        engine.op_delete("user", "w")
    engine.op_create("model", "w", steps=list(steps), params=params)
    return [(p["n"], p["field"], p["text"]) for p in engine.view(engine.macros["w"])["problems"]]


FIND = {"block": "find_files", "args": {"folder": "/x"}, "save_as": "pliki"}


def test_every_block_says_what_it_gives(engine):
    for b in engine.blocks.values():
        if b.gives:
            assert b.gives.kind in flow.KINDS and b.gives.example and b.gives.name.isascii(), b.name
        assert not b.outputs or b.gives.kind == "record" or b.graph_only, b.name        # w grafie każde pole ma własną kropkę
        assert all(kind in flow.KINDS for _, kind in b.outputs.values()), b.name


def test_good_macro_has_no_problems(engine):
    assert problems(engine, FIND, {"block": "each", "args": {"list": "{pliki}"}, "steps": [
        {"block": "read_file", "args": {"path": "{item}"}, "save_as": "tekst"},
        {"block": "get_metadata", "args": {"path": "{item}"}, "save_as": "m"},
        {"block": "local_model", "args": {"prompt": "{i}: {tekst} {m.author}", "answer": "fields", "options": ["kto"]}, "save_as": "o"},
        {"block": "log", "args": {"text": "{o.kto}"}},
        {"block": "bash", "args": {"command": "echo {o.kto} ${HOME}; awk '{print}'"}}]},
        {"block": "wait", "args": {"seconds": "{ile}"}}, params={"ile": 2}) == []


@pytest.mark.parametrize("steps, text", [
    ([FIND, {"block": "wait", "args": {"seconds": "{pliki}"}}], "{pliki} is a list of paths, but this needs a number"),
    ([FIND, {"block": "read_file", "args": {"path": "{pliki}"}}], "{pliki} is a list of paths, but this needs a path"),
    ([{"block": "log", "args": {"text": "{x}"}}], "nothing earlier in the macro gives {x}"),
    ([{"block": "bash", "args": {"command": "ls {x.y}"}}], "nothing earlier in the macro gives {x}"),
    ([{"block": "log", "args": {"text": "{pliki}"}}, FIND], "{pliki} is given only later, in step 2"),
    ([FIND, {"block": "log", "args": {"text": "{pliki.title}"}}], "{pliki} is a list of paths; use an each block and {item.title}"),
    ([{"block": "get_metadata", "args": {"path": "/x"}, "save_as": "m"}, {"block": "log", "args": {"text": "{m.autor}"}}], "{m} has no field 'autor'"),
    ([{"block": "read_file", "args": {"path": "/x"}, "save_as": "t"}, {"block": "log", "args": {"text": "a {t.x}"}}], "{t} is text, it has no fields"),
])
def test_problems_are_named_before_the_run(engine, steps, text):
    (found,) = problems(engine, *steps)
    assert text in found[2]
    assert any(text in line for line in engine.text(engine.macros["w"])["problems"])


def test_new_steps_get_a_name_for_their_result(engine):
    engine.op_create("model", "w")
    for save_as in (None, None, "", "moje"):
        engine.op_add("user", "w", {"block": "find_files", "args": {"folder": "/x"}, "save_as": save_as})
    engine.op_add("user", "w", {"block": "wait", "args": {}})
    assert [s.get("save_as") for s in engine.macros["w"]["steps"]] == ["pliki", "pliki2", None, "moje", None]


def test_model_sees_what_a_block_gives(macro):
    listed = macro("list")
    assert "Gives a list of paths, e.g." in listed and "Gives a record with fields output, errors, code." in listed
