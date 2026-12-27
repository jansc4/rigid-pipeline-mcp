"""Silnik makr bez sieci: logika, zatrzymywanie, edycja w trakcie."""

import threading
import time

import pytest

from engine.blocks import Module, load_modules, number, text
from engine.core import Engine
from engine.macros import MacroError, fill, outline, walk

gate = threading.Event()
TEST = Module("test", "Test")


@TEST.block("fail_if", "Błąd", "Fails when value is bad.", value=text("Wartość"))
def fail_if(ctx, value):
    if value == "bad":
        raise ValueError("this is bad")
    return value


@TEST.block("hold", "Czekaj na znak", "Waits for the test.", n=number("Liczba", 0))
def hold(ctx, n):
    while not gate.is_set():
        ctx.sleep(0.01)


@pytest.fixture
def engine(tmp_path):
    gate.clear()
    yield Engine(tmp_path, {**load_modules(), **{b.name: b for b in TEST.blocks}})
    gate.set()


def until(engine, name="t", status=None, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with engine.lock:
            run = engine.runs[engine._macro(name)["id"]]
            if run["status"] != "running" if status is None else status(run):
                return run
        time.sleep(0.005)
    raise AssertionError(f"still {run['status']} at {run['at']}")


def go(engine, *steps, params=None, name="t"):
    engine.op_create("user", name, params=params, steps=list(steps))
    engine.op_run("user", name)
    return until(engine, name)


def said(run):
    return [line["text"] for line in run["log"]]


def log(text):
    return {"block": "log", "args": {"text": text}}


def test_loops_nest_and_know_their_round(engine):
    run = go(engine, {"block": "each", "args": {"list": ["a", "b"]}, "steps": [
        {"block": "repeat", "args": {"times": "{n}"}, "steps": [log("{item}{i}")]}, log("{item} done, {i}")]},
        log("end"), params={"n": 2})
    assert run["status"] == "done", run
    assert said(run) == ["a1", "a2", "a done, 1", "b1", "b2", "b done, 2", "end"]


def test_empty_loops_are_passed(engine):
    run = go(engine, {"block": "repeat", "args": {"times": 0}, "steps": [log("no")]},
             {"block": "each", "args": {"list": []}, "steps": [log("no")]},
             {"block": "repeat", "args": {"times": 5}}, log("yes"))
    assert run["status"] == "done" and said(run) == ["yes"]


@pytest.mark.parametrize("left, how, right, true", [
    ("5", "equals", 5.0, True), ("Tak", "equals", "tak ", True), ("10", "greater", "9", True), ("a", "not_equals", "b", True),
    ("abc", "contains", "B", True), (["x", "y"], "contains", "y", True), ("", "empty", "", True), ("a", "not_empty", "", True),
    ("3", "less", "2", False), ("0", "empty", "", False),
])
def test_conditions(engine, left, how, right, true):
    run = go(engine, {"block": "if", "args": {"left": "{v}", "is": how, "right": right},
                      "steps": [log("yes")], "else": [log("no")]}, params={"v": left})
    assert said(run) == ["yes" if true else "no"], run


def test_break_leaves_only_the_nearest_loop(engine):
    run = go(engine, {"block": "repeat", "args": {"times": 2}, "steps": [
        {"block": "repeat", "args": {"times": 9}, "steps": [
            {"block": "if", "args": {"left": "{i}", "is": "greater", "right": 2}, "steps": [{"block": "break"}]},
            log("{i}")]}]})
    assert run["status"] == "done" and said(run) == ["1", "2", "1", "2"]
    assert run["frames"] == {}


def test_saved_values_keep_type_and_paths(engine):
    run = go(engine, {"block": "set", "args": {"value": {"a": [1, 2]}}, "save_as": "box"},
             {"block": "each", "args": {"list": "{box.a}"}, "steps": [log("n{item}")]}, log("{{x}} {box}"))
    assert said(run) == ["n1", "n2", '{x} {"a": [1, 2]}'], run


def test_question_waits_and_answer_is_usable_later(engine):
    run = go(engine, {"block": "ask", "args": {"question": "Ile dla {who}?"}, "save_as": "ile"},
             log("{ile}={answer}"), params={"who": "Jan"})
    assert run["status"] == "waiting" and run["ask"]["question"] == "Ile dla Jan?"
    with pytest.raises(MacroError, match="waits for an answer"):
        engine.op_resume("model", "t")
    engine.op_change("model", "t", 2, {"text": "{ile}!"})     # edycja nie gubi pytania
    engine.op_resume("model", "t", answer="7")
    assert said(until(engine)) == ["7!"]


def test_failed_step_is_fixed_and_finished_ones_not_repeated(engine):
    run = go(engine, log("one"), {"block": "repeat", "args": {"times": 2}, "steps": [
        {"block": "fail_if", "args": {"value": "{v}"}}, log("in {i}")]}, params={"v": "bad"})
    assert run["status"] == "failed" and run["error"] == "this is bad"
    assert "macro_change" in engine.text(engine._macro("t"))["next"]
    engine.op_change("model", "t", 3, {"value": "good"})
    engine.op_resume("model", "t")
    run = until(engine)
    assert run["status"] == "done" and said(run) == ["one", "in 1", "in 2"]


def test_step_inserted_before_the_failed_one_runs_first(engine):
    go(engine, {"block": "fail_if", "args": {"value": "{v}"}})
    assert engine.runs["t"]["status"] == "failed"
    engine.op_add("model", "t", {"block": "set", "args": {"value": "ok"}, "save_as": "v"}, before=1)
    engine.op_resume("model", "t")
    assert until(engine)["status"] == "done"


def test_skip_and_removing_the_step_it_stands_on(engine):
    bad = {"block": "fail_if", "args": {"value": "bad"}}
    go(engine, {"block": "repeat", "args": {"times": 1}, "steps": [bad]}, bad, log("end"))
    engine.op_resume("user", "t", skip=True)
    until(engine)
    assert engine.runs["t"]["at"] == engine._macro("t")["steps"][1]["id"]
    engine.op_remove("user", "t", 3)
    engine.op_resume("user", "t")
    assert said(until(engine)) == ["end"]


def test_only_the_working_step_is_locked(engine):
    engine.op_create("user", "t", steps=[{"block": "repeat", "args": {"times": 1}, "steps": [
        {"block": "hold"}, log("old")]}, log("gone")])
    engine.op_run("user", "t")
    until(engine, status=lambda r: any(s["state"] == "running" for s in r["steps"].values()))
    for refused in (lambda: engine.op_change("user", "t", 2, {"n": 1}), lambda: engine.op_remove("user", "t", 1),
                    lambda: engine.op_move("user", "t", 2, after=4), lambda: engine.op_undo("user", "t"),
                    lambda: engine.op_delete("user", "t"), lambda: engine.op_run("user", "t")):
        with pytest.raises(MacroError):
            refused()
    engine.op_change("user", "t", 3, {"text": "new"})
    engine.op_change("user", "t", 1, {"times": 2})            # liczba obrotów zmieniona w trakcie
    engine.op_remove("user", "t", 4)
    engine.op_add("model", "t", log("added"), after=3)
    gate.set()
    run = until(engine)
    assert run["status"] == "done" and said(run) == ["new", "added"] * 2


def test_stop_and_resume_repeat_only_the_interrupted_step(engine):
    engine.op_create("user", "t", steps=[log("one"), {"block": "hold"}, log("two")])
    engine.op_run("user", "t")
    until(engine, status=lambda r: any(s["state"] == "running" for s in r["steps"].values()))
    engine.op_stop("user", "t")
    assert until(engine)["status"] == "stopped"
    gate.set()
    engine.op_resume("user", "t")
    assert said(until(engine)) == ["one", "two"]


def test_model_changes_are_marked_and_can_be_rejected(engine):
    engine.op_create("user", "t", steps=[log("mine")])
    engine.op_change("model", "t", 1, {"text": "theirs"})
    engine.op_change("model", "t", 1, {"text": "again"})
    engine.op_add("model", "t", log("extra"))
    engine.op_edit("user", "t", desc="later")
    engine.op_reject("user", "t", 1)
    engine.op_reject("user", "t", 2)
    x = engine._macro("t")
    assert [s["args"]["text"] for s in x["steps"]] == ["mine"] and x["desc"] == "later"
    engine.op_undo("user", "t")
    assert len(x["steps"]) == 2


def test_macro_built_by_the_model_is_not_covered_with_marks(engine):
    engine.op_create("model", "t")
    engine.op_add("model", "t", log("a"))
    assert "mark" not in engine._macro("t")["steps"][0]
    engine.op_edit("user", "t", desc="moje")
    engine.op_add("model", "t", log("b"))
    assert engine._macro("t")["steps"][1]["mark"] == {"kind": "added"}


def test_undo_that_removes_the_current_step_resets_the_run(engine):
    engine.op_create("user", "t", steps=[log("a")])
    engine.op_add("user", "t", {"block": "fail_if", "args": {"value": "bad"}})
    engine.op_run("user", "t")
    until(engine)
    engine.op_undo("user", "t")
    assert "t" not in engine.runs


def test_do_saves_only_what_worked(engine):
    engine.op_create("model", "t")
    assert not engine.do("model", "t", {"block": "fail_if", "args": {"value": "bad"}})["ok"]
    assert engine._macro("t")["steps"] == []
    assert engine.do("model", "t", {"block": "set", "args": {"value": "5"}, "save_as": "x"})["ok"]
    assert engine.do("model", "t", log("{x}"))["output"] == "5"
    assert len(engine._macro("t")["steps"]) == 2
    engine.op_run("model", "t")
    assert said(until(engine)) == ["5"]


def test_library_survives_restart_and_broken_run_is_reported(engine, tmp_path):
    engine.op_create("user", "Rozdziały do Kokoro", steps=[{"block": "hold"}])
    engine.op_run("user", "rozdziały do kokoro")
    until(engine, "Rozdziały do Kokoro", lambda r: r["steps"])
    again = Engine(tmp_path, engine.blocks)
    assert again._macro("rozdzialy-do-kokoro")["name"] == "Rozdziały do Kokoro"
    assert again.runs["rozdzialy-do-kokoro"]["status"] == "failed"
    assert "closed" in again.runs["rozdzialy-do-kokoro"]["error"]


@pytest.mark.parametrize("step, message", [
    ({"block": "waitt"}, "known: "), ({"block": "wait", "args": {"second": 1}}, "it takes: seconds"),
    ({"block": "wait", "args": {"seconds": "abc"}}, "must be a number"), ({"block": "if", "args": {"is": "equals"}}, "needs left"),
    ({"block": "wait", "steps": [{"block": "break"}]}, "can't have steps inside"), ({"block": "wait", "seconds": 1}, "go in args"),
    ({"block": "if", "args": {"left": "a", "is": "same"}}, "one of equals"),
])
def test_mistakes_are_explained_and_change_nothing(engine, step, message):
    engine.op_create("user", "t")
    with pytest.raises(MacroError, match=message):
        engine.op_add("model", "t", step)
    assert engine._macro("t")["steps"] == [] and not engine.undo.get("t")


def test_moving(engine):
    engine.op_create("user", "t", steps=[log("a"), {"block": "repeat", "args": {"times": 1}, "steps": [log("b")]}])
    engine.op_move("user", "t", 1, inside=2)
    assert outline(engine._macro("t")).splitlines() == [
        ' 1 repeat times=1', ' 2   log text="b"', ' 3   log text="a"']
    with pytest.raises(MacroError, match="into itself"):
        engine.op_move("user", "t", 1, inside=1)
    with pytest.raises(MacroError, match="into itself"):
        engine.op_move("user", "t", 1, after=2)
    engine.op_move("user", "t", 3, before=1)
    assert [s["block"] for s in engine._macro("t")["steps"]] == ["log", "repeat"]


def test_unknown_name_says_what_is_known():
    with pytest.raises(MacroError, match="known: a"):
        fill("{b}", {"a": 1})


def test_model_is_sent_to_the_saved_macro_instead_of_a_copy(engine):
    step = {"block": "log", "args": {"text": "{folder} x"}}
    engine.op_create("user", "Katalog tekstów", "Opisuje każdy plik z folderu", {"folder": "/a"}, [step])
    engine.op_edit("user", "Katalog tekstów", params={"folder": "/a", "raport": "/r"})
    for name, desc, params in (("katalog tekstów", "", None), ("Katalog", "coś", None), ("Inne", "Opisuje każdy plik z folderu.", None),
                               ("Nowe", "", {"raport": "/x", "folder": "/y"})):
        with pytest.raises(MacroError, match=r"macro_run\(macro='Katalog tekstów', params="):
            engine.op_create("model", name, desc, params)
    assert engine.op_create("model", "Nowe", "", {"raport": "/x", "folder": "/y"})      # za drugim razem wie, co robi
    assert engine.op_create("model", "Spis filmów", "Lista filmów")["steps"] == []
    with pytest.raises(MacroError, match="uses the parameter {folder}"):
        engine.op_change("model", "Katalog tekstów", 1, {"text": "/b x"})
    engine.op_change("model", "Katalog tekstów", 1, {"text": "{folder} y"})
    engine.op_change("user", "Katalog tekstów", 1, {"text": "/b"})



def test_several_steps_move_wrap_and_go_together(engine):
    engine.op_create("user", "t", steps=[log(x) for x in "abcde"])
    order = lambda: [s["args"].get("text", s["block"]) for s, _ in walk(engine.macros["t"]["steps"])]
    engine.op_move("user", "t", [4, 2], before=1)
    assert order() == ["b", "d", "a", "c", "e"]
    engine.op_wrap("user", "t", [3, 1], {"block": "repeat", "args": {"times": 2}})
    assert order() == ["repeat", "b", "a", "d", "c", "e"]
    assert [s["args"]["text"] for s in engine.macros["t"]["steps"][0]["steps"]] == ["b", "a"]
    with pytest.raises(MacroError, match="into itself"):
        engine.op_move("user", "t", [1, 2], after=3)
    with pytest.raises(MacroError, match="can't hold steps"):
        engine.op_wrap("user", "t", [1], log("x"))
    engine.op_move("user", "t", [5, 6], inside=1)       # c, e na koniec pętli
    assert order() == ["repeat", "b", "a", "c", "e", "d"]
    engine.op_remove("user", "t", [1, 2])               # b jedzie razem z pętlą
    assert order() == ["d"]
    engine.op_undo("user", "t")
    assert order() == ["repeat", "b", "a", "c", "e", "d"]
