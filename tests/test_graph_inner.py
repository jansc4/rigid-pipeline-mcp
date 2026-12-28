"""Kolejka do myszy, klocek „Naraz” i makro jako klocek."""

import json
import threading
import time

import pytest

from engine.blocks import Gives, Module, load_modules, text
from engine.core import Engine
from engine.macros import MacroError
from test_engine import TEST, said, until
from test_graph import LAB, Draw

SEEN: list = []
GATE = threading.Event()
NOW: set = set()
YARD = Module("yard", "Próby")


@YARD.block("point", "Mysz", "Uses the mouse for a moment.", uses="mouse", what=text("Co"))
def point(ctx, what):
    assert not NOW, "two at once"
    NOW.add(what)
    SEEN.append(what)
    time.sleep(0.03)
    NOW.clear()


@YARD.block("hold", "Trzymaj", "Holds the mouse until the gate opens.", uses="mouse")
def hold(ctx):
    SEEN.append("hold")
    while not GATE.is_set():
        ctx.sleep(0.01)


@YARD.block("meet", "Spotkanie", "Ends only when both ways are here.", who=text("Kto"))
def meet(ctx, who):
    SEEN.append(who)
    end = time.monotonic() + 3
    while len({"m1", "m2"} & set(SEEN)) < 2:
        assert time.monotonic() < end, "the other way is not working"
        ctx.sleep(0.01)


@YARD.block("allow", "Zgoda", "Needs consent.", gives=Gives("zgoda", "text", "ok"), what=text("Co"))
def allow(ctx, what):
    ctx.need_consent("bash", what, what, lasting=what == "na zawsze")
    return f"ok {what}"


@pytest.fixture
def engine(tmp_path):
    SEEN.clear()
    NOW.clear()
    GATE.clear()
    yield Engine(tmp_path, {**load_modules(), **{b.name: b for b in [*TEST.blocks, *LAB.blocks, *YARD.blocks]}})
    GATE.set()


def plain(engine, name, steps):
    engine.op_create("user", name, steps=steps)


def when(check):
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


def split(engine, name="g", **more):
    """start -> naraz (1, 2) -> all -> log „razem”."""
    g = Draw(engine, name, **more)
    g.add("both", "together")
    g.add("end", "log", text="razem")
    g.link("start.start -> both.enter", "both.all -> end.enter")
    return g


def small(engine, name="małe", keep=False):
    """Makro z parametrem i wynikiem, do użycia jako klocek."""
    g = Draw(engine, name, params={"co": "x", "ile": 2}, memory=[{"name": "suma", "type": "number", "value": 0, "keep": keep}])
    g.add("add", "change", name="suma", how="add", value="{ile}")
    g.add("say", "log", text="w środku {co}")
    g.add("end", "result", rows=[{"name": "tekst", "value": "{co}!"}, {"name": "suma", "value": "{suma}"}])
    g.link("start.start -> add.enter", "add.ok -> say.enter", "say.ok -> end.enter")
    return g


# --- mysz ------------------------------------------------------------------

def test_the_second_macro_waits_for_the_mouse(engine):
    plain(engine, "pierwsze", [{"block": "hold", "args": {}}, {"block": "point", "args": {"what": "a"}}])
    plain(engine, "drugie", [{"block": "log", "args": {"text": "bez myszy"}}, {"block": "point", "args": {"what": "b"}}])
    plain(engine, "bez", [{"block": "log", "args": {"text": "nie czekam"}}])
    engine.op_run("user", "pierwsze")
    when(lambda: SEEN == ["hold"])
    engine.op_run("user", "drugie")
    when(lambda: any(s.get("progress") == "czeka na mysz" for s in engine.runs["drugie"]["steps"].values()))
    engine.op_run("user", "bez")
    assert until(engine, "bez")["status"] == "done"
    with pytest.raises(MacroError, match="another macro is using the mouse"):
        engine.do("user", "bez", {"block": "point", "args": {"what": "c"}})
    GATE.set()
    assert until(engine, "pierwsze")["status"] == until(engine, "drugie")["status"] == "done"
    assert SEEN == ["hold", "a", "b"] and engine.mouse == []


def test_waiting_for_the_mouse_can_be_stopped_and_a_pause_gives_it_back(engine):
    plain(engine, "pierwsze", [{"block": "hold", "args": {}}, {"block": "ask", "args": {"question": "?", "who": "user"}}])
    plain(engine, "drugie", [{"block": "point", "args": {"what": "b"}}])
    engine.op_run("user", "pierwsze")
    when(lambda: SEEN == ["hold"])
    engine.op_run("user", "drugie")
    when(lambda: len(engine.mouse) == 2)
    engine.op_stop("user", "drugie")
    assert until(engine, "drugie")["status"] == "stopped" and engine.mouse == ["pierwsze"]
    engine.op_resume("user", "drugie")
    GATE.set()
    assert until(engine, "pierwsze")["status"] == "waiting"
    assert until(engine, "drugie")["status"] == "done"


def test_one_step_frees_the_mouse_also_after_an_error(engine):
    plain(engine, "w", [])
    assert engine.do("user", "w", {"block": "point", "args": {"what": "a"}})["ok"]
    NOW.add("x")
    assert not engine.do("user", "w", {"block": "point", "args": {"what": "a"}})["ok"]
    assert engine.mouse == []


def test_hands_belong_to_one_owner():
    from modules._desk import _Hands
    hands = _Hands()
    hands.owner, hands.stop = "a", "stop a"
    hands.rest("b")
    assert (hands.owner, hands.stop) == ("a", "stop a")
    hands.rest("a")
    assert hands.owner is None


# --- naraz -----------------------------------------------------------------

def test_ways_work_at_the_same_time_and_join(engine):
    g = split(engine)
    g.add("a", "meet", who="m1")
    g.add("b", "meet", who="m2")
    g.link("both.case.1 -> a.enter", "both.case.2 -> b.enter")
    run = g.run()
    assert run["status"] == "done", run["error"]
    assert said(run) == ["razem"] and run["below"] == {}
    assert run["steps"][g.ids["both"]]["state"] == "done"


def test_ways_take_turns_with_the_mouse(engine):
    g = split(engine)
    for way in "12":
        g.add(f"x{way}", "point", what=f"x{way}")
        g.add(f"y{way}", "point", what=f"y{way}")
        g.link(f"both.case.{way} -> x{way}.enter", f"x{way}.ok -> y{way}.enter")
    assert g.run()["status"] == "done"
    assert SEEN in (["x1", "y1", "x2", "y2"], ["x2", "y2", "x1", "y1"]) and engine.mouse == []


def test_ways_share_memory_and_one_way_may_be_empty(engine):
    g = split(engine, memory=[{"name": "n", "type": "number", "value": 1}])
    g.add("loop", "repeat", times=20)
    g.add("add", "change", inside="loop", name="n", how="add", value="1")
    g.link("both.case.1 -> loop.enter", "loop.each -> add.enter", "add.ok -> loop.next")
    run = g.run()
    assert run["status"] == "done" and run["values"]["n"] == 21
    assert run["history"]["n"][-1] == ["20", "21"]


def test_a_way_inside_a_loop_ends_the_way_and_not_the_round(engine):
    g = Draw(engine, params={"co": ["a", "b"]})
    g.add("loop", "each", list="{co}")
    g.add("both", "together", inside="loop")
    g.add("w", "log", inside="loop", text="droga {item}")
    g.add("end", "log", inside="loop", text="razem {item}")
    g.link("start.start -> loop.enter", "loop.each -> both.enter", "both.case.1 -> w.enter", "both.all -> end.enter")
    assert said(g.run()) == ["droga a", "razem a", "droga b", "razem b"]


def test_questions_of_both_ways_come_one_by_one(engine):
    g = split(engine, memory=[{"name": "a", "type": "text"}, {"name": "b", "type": "text"}])
    g.add("mem", "memory")
    for way, name in (("1", "a"), ("2", "b")):
        g.add(name, "ask", question=f"co {name}?", who="user")
        g.link(f"both.case.{way} -> {name}.enter", f"{name}.result -> mem.var.{name}")
    for _ in range(2):
        run = until(engine, "g") if engine.runs.get("g") else g.run()
        assert run["status"] == "waiting"
        engine._load()                  # to samo po ponownym uruchomieniu silnika
        engine.op_resume("user", "g", answer=f"odp {engine.runs['g']['ask']['question'][3]}")
    run = until(engine, "g")
    assert run["status"] == "done" and (run["values"]["a"], run["values"]["b"]) == ("odp a", "odp b")
    assert said(run) == ["razem"]


def test_an_error_in_one_way_stops_the_macro_and_the_other_way_goes_on_later(engine):
    g = split(engine, params={"v": "bad"})
    g.add("bad", "fail_if", value="bad")
    g.add("wait", "wait", seconds=0.2)
    g.add("other", "log", text="druga")
    g.link("both.case.1 -> bad.enter", "both.case.2 -> wait.enter", "wait.ok -> other.enter")
    run = g.run()
    assert run["status"] == "failed" and said(run) == []
    view = engine.view(g.x)
    assert g.x["steps"][view["run"]["step"] - 1]["id"] == g.ids["bad"]
    with pytest.raises(MacroError, match="reset the run first"):
        engine.op_remove("user", "g", run["below"][g.ids["both"]][1]["at"])     # druga droga stanęła przed albo za „wait”
    engine.op_change("model", "g", g.ids["bad"], {"value": "good"})
    engine.op_resume("user", "g")
    run = until(engine, "g")
    assert run["status"] == "done" and said(run) == ["druga", "razem"]


def test_saved_run_keeps_shared_things_once(engine, tmp_path):
    g = split(engine)
    g.add("a", "ask", question="?", who="user")
    g.link("both.case.1 -> a.enter")
    g.run()
    saved = json.loads((tmp_path / "runs" / "g.json").read_text())
    ways = saved["below"][g.ids["both"]]
    assert [w["way"] for w in ways] == ["1", "2"] and "values" not in ways[0]
    again = Engine(tmp_path, engine.blocks)
    run = again.runs["g"]
    assert run["below"][g.ids["both"]][0]["values"] is run["values"]
    again.op_resume("user", "g", skip=True)
    assert until(again, "g")["status"] == "done"


def test_stopping_reaches_every_way(engine):
    g = split(engine)
    for way in "12":
        g.add(way, "wait", seconds=30)
        g.link(f"both.case.{way} -> {way}.enter")
    engine.op_run("user", "g")
    when(lambda: sum(s["state"] == "running" for s in engine.runs["g"]["steps"].values()) == 2)
    with pytest.raises(MacroError, match="working right now"):
        engine.op_change("user", "g", g.ids["2"], {"seconds": 1})
    engine.op_stop("user", "g")
    assert until(engine, "g")["status"] == "stopped"


def test_ways_cannot_meet_or_end_the_macro(engine):
    g = split(engine)
    for name in "abc":
        g.add(name, "log", text=name)
    g.add("res", "result")
    g.link("both.case.1 -> a.enter", "both.case.2 -> b.enter", "a.ok -> c.enter")
    for line, why in (("b.ok -> c.enter", "can't meet"), ("end.ok -> c.enter", "can't meet"), ("b.ok -> res.enter", "can't end the macro")):
        with pytest.raises(MacroError, match=why):
            g.link(line)
    g.link("end.ok -> res.enter")
    before = len(g.x["steps"])
    with pytest.raises(MacroError, match="can't end the macro"):
        engine.op_add("user", "g", {"block": "result", "args": {}}, after=g.ids["b"])
    assert len(g.x["steps"]) == before and g.run()["status"] == "done"
    g2 = Draw(engine, "h")
    g2.add("loop", "repeat", times=2)
    g2.add("both", "together", inside="loop")
    with pytest.raises(MacroError, match="can't end the round"):
        g2.link("both.case.1 -> loop.next")
    g2.link("both.all -> loop.next")


def test_a_block_added_after_together_goes_behind_all_ways(engine):
    g = split(engine)
    engine.op_add("user", "g", {"block": "log", "args": {"text": "po"}}, after=g.ids["both"])
    assert said(g.run()) == ["po", "razem"]


# --- makro jako klocek -------------------------------------------------------

def test_a_macro_is_a_block(engine):
    small(engine)
    g = Draw(engine, params={"kto": "Ala"})
    g.add("m", "macro", macro="małe", values={"ile": 5})
    g.add("log", "log")
    g.link("start.start -> m.enter", "m.ok -> log.enter", "start.param.kto -> m.arg.co", "m.result.tekst -> log.field.text")
    dots = {(p["side"], p["id"], p["type"]) for p in engine.view(g.x)["ports"][g.ids["m"]]}
    assert {("in", "arg.co", "text"), ("in", "arg.ile", "number"), ("out", "result.tekst", "any"), ("out", "error", "")} <= dots
    run = g.run()
    assert run["status"] == "done", run["error"]
    assert said(run) == ["w środku Ala", "Ala!"]
    assert run["steps"][g.ids["m"]]["output"] == {"tekst": "Ala!", "suma": 5}
    assert "małe" not in engine.runs and "male" not in engine.runs


def test_a_list_macro_is_a_block_too(engine):
    engine.op_create("user", "lista", params={"a": 1}, steps=[{"block": "set", "args": {"value": "{a}{a}"}, "save_as": "para"}])
    g = Draw(engine)
    g.add("m", "macro", macro="lista", values={"a": 7})
    g.add("log", "log")
    g.link("start.start -> m.enter", "m.ok -> log.enter", "m.result.para -> log.field.text")
    assert said(g.run()) == ["77"]


def test_dots_follow_the_inner_macro(engine):
    inner = small(engine)
    g = Draw(engine)
    g.add("m", "macro", macro="małe")
    engine.op_edit("user", "małe", params={"co": "x", "ile": 2, "nowy": 1})
    engine.op_place("user", "małe", [{"step": inner.ids["end"], "rows": ["inny"]}])
    dots = {p["id"] for p in engine.view(g.x)["ports"][g.ids["m"]]}
    assert {"arg.nowy", "result.inny"} <= dots and "result.tekst" not in dots


def test_error_inside_goes_out_by_error_or_waits_for_a_fix_inside(engine):
    inner = Draw(engine, "środek")
    inner.add("bad", "fail_if", value="bad")
    inner.link("start.start -> bad.enter")
    g = Draw(engine)
    g.add("m", "macro", macro="środek")
    g.add("ok", "log", text="dobrze")
    g.add("bad", "log", text="źle")
    g.link("start.start -> m.enter", "m.ok -> ok.enter")
    run = g.run()
    assert run["status"] == "failed"
    assert engine.view(g.x)["run"]["inside"][0]["name"] == "środek"
    assert "of the macro 'środek'" in engine.text(g.x)["next"]
    with pytest.raises(MacroError, match="the run of 'g' stands in"):
        engine.op_remove("user", "środek", inner.ids["bad"])
    engine.op_change("user", "środek", inner.ids["bad"], {"value": "good"})
    engine.op_resume("user", "g")
    assert said(until(engine, "g")) == ["dobrze"]
    engine.op_change("user", "środek", inner.ids["bad"], {"value": "bad"})
    g.link("m.error -> bad.enter")
    run = g.run()
    assert run["status"] == "done" and said(run) == ["źle"]


def test_question_and_consent_inside(engine):
    inner = Draw(engine, "środek")
    inner.add("ask", "ask", question="kto?", who="user")
    inner.add("a", "allow", what="raz")
    inner.add("b", "allow", what="na zawsze")
    inner.link("start.start -> ask.enter", "ask.ok -> a.enter", "a.ok -> b.enter")
    g = Draw(engine)
    g.add("m", "macro", macro="środek")
    g.link("start.start -> m.enter")
    assert g.run()["ask"]["question"] == "kto?"
    engine.op_resume("user", "g", answer="ja")
    for _ in range(2):
        assert until(engine, "g")["ask"]["consent"] == "bash"
        with pytest.raises(MacroError, match="only the user"):
            engine.op_allow("model", "g")
        engine.op_allow("user", "g")
    assert until(engine, "g")["status"] == "done"
    assert engine.approved == {inner.x["id"]: ["na zawsze"]}
    g.run()
    engine.op_resume("user", "g", answer="ja")
    until(engine, "g")
    engine.op_allow("user", "g", yes=False)
    run = engine.runs["g"]
    assert run["status"] == "failed" and run["error"] == "the user did not allow this" and run["ask"] is None


def test_kept_memory_of_the_inner_macro(engine):
    small(engine, keep=True)
    g = Draw(engine)
    g.add("loop", "repeat", times=3)
    g.add("m", "macro", inside="loop", macro="małe")
    g.link("start.start -> loop.enter", "loop.each -> m.enter")
    assert g.run()["steps"][g.ids["m"]]["output"]["suma"] == 6


def test_a_macro_cannot_contain_itself_and_is_not_deleted_while_used(engine):
    a, b = small(engine, "a"), Draw(engine, "b")
    b.add("m", "macro", macro="a")
    for target in ("a", "b"):
        with pytest.raises(MacroError, match="inside itself"):
            a.add("m", "macro", macro=target)
    with pytest.raises(MacroError, match="is a block in 'b'"):
        engine.op_delete("user", "a")
    b.link("start.start -> m.enter")
    x = engine._macro("a")              # cofanie zmian potrafi zrobić kółko, więc pilnuje go też uruchomienie
    x["steps"].append({"id": "loop", "block": "macro", "args": {"macro": "b"}, "x": 0, "y": 0})
    next(w for w in x["wires"] if w["from"][1] == "start")["to"] = ["loop", "enter"]
    run = b.run()
    assert run["status"] == "failed" and "would run itself" in run["error"]


def test_macros_side_by_side(engine):
    small(engine)
    g = split(engine)
    for way in "12":
        g.add(way, "macro", macro="małe", values={"co": way})
        g.link(f"both.case.{way} -> {way}.enter")
    run = g.run()
    assert run["status"] == "done" and sorted(said(run)[:2]) == ["w środku 1", "w środku 2"] and said(run)[2] == "razem"
