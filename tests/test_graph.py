"""Graf: kropki z configu, linie, rozgałęzienia, ramki, Pamięć i zamiana zwykłych makr."""

import json
import threading
from dataclasses import replace

import pytest

from engine import graph
from engine.blocks import Gives, Module, load_modules, number, text
from engine.core import Engine
from engine.macros import MacroError, walk
from engine.ports import fits, ports
from test_engine import TEST, go, log, said, until
from test_skill_examples import EXAMPLES, calls

SEEN: list = []
LAB = Module("lab", "Próby")


@LAB.block("look", "Popatrz", "Says yes, no or not_visible.", exits={"yes": "tak", "no": "nie", "not_visible": "nie widać"},
           gives=Gives("widok", "text", "yes"), what=text("Co"))
def look(ctx, what):
    SEEN.append(what)
    return {"a": "yes", "b": "no"}.get(what, "not_visible")


@LAB.block("book", "Książka", "Gives a record.", outputs={"title": ("tytuł", "text"), "pages": ("strony", "number")},
           gives=Gives("ksiazka", "record", "title"), name=text("Nazwa"))
def book(ctx, name):
    return {"title": name.upper(), "pages": len(name)}


@LAB.block("picky", "Wybredny", "Takes a number.", n=number("Liczba"))
def picky(ctx, n):
    SEEN.append(n)


@pytest.fixture
def engine(tmp_path):
    SEEN.clear()
    return Engine(tmp_path, {**load_modules(), **{b.name: b for b in [*TEST.blocks, *LAB.blocks]}})


class Draw:
    """Krótki zapis grafu w testach: g.add(...), g.link("a.ok", "b.enter")."""

    def __init__(self, engine, name="g", params=None, memory=()):
        self.e, self.name, self.ids = engine, name, {}
        x = engine.op_graph("user", name=name)
        self.ids["start"] = x["steps"][0]["id"]
        engine.op_edit("user", name, params=params or {})
        engine.op_memory("user", name, list(memory))

    @property
    def x(self):
        return self.e._macro(self.name)

    def add(self, key, block, inside=None, rows=None, **args):
        known = {s["id"] for s, _ in walk(self.x["steps"])}
        self.e.op_add("user", self.name, {"block": block, "args": args, **({"rows": rows} if rows else {})}, inside=self.ids.get(inside))
        self.ids[key] = next(s["id"] for s, _ in walk(self.x["steps"]) if s["id"] not in known)

    def end(self, ref):
        key, dot = ref.split(".", 1)
        return [self.ids[key], dot]

    def link(self, *pairs):
        for pair in pairs:
            a, b = pair.split(" -> ")
            self.e.op_link("user", self.name, self.end(a), self.end(b))

    def run(self, **params):
        self.e.op_run("user", self.name, params)
        return until(self.e, self.name)


def test_a_block_declares_only_its_config(engine):
    x = {"params": [], "memory": [], "wires": [], "steps": [{"id": "s", "block": "book", "args": {"name": "{tytul} {tytul}"}}]}
    dots = [(p.side, p.id, p.type) for p in ports(x, engine.blocks["book"], x["steps"][0])]
    assert dots == [("in", "enter", ""), ("out", "ok", ""), ("out", "error", ""), ("in", "field.name", "text"), ("in", "name.tytul", "any"),
                    ("out", "result", "record"), ("out", "result.title", "text"), ("out", "result.pages", "number")]


def test_every_installed_block_has_a_way_in_and_out(engine):
    for block in engine.blocks.values():
        step = {"id": "s", "block": block.name, "args": {}}
        found = {(p.side, p.id) for p in ports({"params": [], "memory": [], "wires": [], "steps": [step]}, block, step)}
        assert (("in", "enter") in found) == (not block.pure and block.name not in ("input", "memory", "start")), block.name
        assert len(found) == len(ports({"params": [], "memory": [], "wires": [], "steps": [step]}, block, step)), block.name


def test_config_does_not_swallow_fields(engine):
    assert "rows" in engine.blocks["save_rows"].fields
    assert engine.blocks["click"].uses == "mouse" and engine.blocks["write_file"].uses == ""
    for block in engine.blocks.values():
        json.dumps(block.view())


@pytest.mark.parametrize("given, wanted, ok", [("number", "text", True), ("text", "number", False), ("file", "file[]", True), ("file[]", "file", False),
                                               ("record[]", "any[]", True), ("any", "pattern", True), ("pattern", "text", False), ("text[]", "text", False)])
def test_types(given, wanted, ok):
    assert fits(given, wanted) is ok


def test_ways_join_and_memory_collects(engine):
    g = Draw(engine, params={"co": ["a", "x", "a", "b", "a"]}, memory=[{"name": "dobre", "type": "any[]"}, {"name": "ile", "type": "number", "value": 0}])
    g.add("loop", "each", list="{co}")
    g.add("look", "look", inside="loop")
    g.add("skip", "change", inside="loop", name="ile", how="add", value="1")
    g.add("keep", "change", inside="loop", name="dobre", how="append", value="{item}{i}")
    g.add("said", "log", inside="loop", text="po {item}")
    g.add("end", "result", rows=[{"name": "dobre", "value": "{dobre}"}, {"name": "ile"}])
    g.add("mem", "memory", show=["ile"])
    g.link("start.start -> loop.enter", "loop.each -> look.enter", "loop.item -> look.field.what", "look.yes -> keep.enter", "look.no -> loop.break",
           "look.not_visible -> skip.enter", "keep.ok -> said.enter", "skip.ok -> said.enter", "loop.done -> end.enter", "loop.broken -> end.enter",
           "mem.var.ile -> end.row.ile")
    run = g.run()
    assert run["status"] == "done", run
    assert run["result"] == {"dobre": ["a1", "a3"], "ile": 1}
    assert said(run) == ["po a", "po x", "po a"]
    assert SEEN == ["a", "x", "a", "b"] and run["frames"] == {}
    assert run["history"]["dobre"] == [["1", '["a1"]'], ["3", '["a1", "a3"]']]


def test_values_travel_by_lines_and_are_not_read_as_names(engine):
    g = Draw(engine, params={"t": "{co}"})
    g.add("book", "book")
    g.add("text", "compose", content="{a}: {b}")
    g.add("log", "log")
    g.link("start.start -> book.enter", "book.ok -> log.enter", "start.param.t -> book.field.name", "book.result.title -> text.name.a",
           "book.result.pages -> text.name.b", "text.result -> log.field.text")
    assert said(g.run()) == ["{CO}: 4"]


def test_error_has_its_own_way_and_without_it_stops(engine):
    g = Draw(engine)
    g.add("bad", "fail_if", value="bad")
    g.add("log", "log", text="trudno")
    g.link("start.start -> bad.enter", "bad.error -> log.enter")
    run = g.run()
    assert run["status"] == "done" and said(run) == ["trudno"]
    engine.op_unlink("user", "g", next(w["id"] for w in g.x["wires"] if w["from"][1] == "error"))
    run = g.run()
    assert run["status"] == "failed" and run["error"] == "this is bad"
    engine.op_link("user", "g", g.end("bad.ok"), g.end("log.enter"))
    engine.op_change("model", "g", g.ids["bad"], {"value": "good"})     # poprawia tylko ten krok
    engine.op_resume("model", "g")
    assert said(until(engine, "g")) == ["trudno"]


def test_buttons_choose_the_way(engine):
    g = Draw(engine)
    g.add("ask", "ask_way", question="Co dalej?", rows=[{"name": "Pomiń"}, {"name": "Zakończ"}])
    g.add("a", "log", text="pominięte")
    g.add("b", "log", text="koniec")
    g.link("start.start -> ask.enter", "ask.case.Pomiń -> a.enter", "ask.case.Zakończ -> b.enter")
    run = g.run()
    assert run["status"] == "waiting" and run["ask"]["buttons"] == ["Pomiń", "Zakończ"]
    with pytest.raises(MacroError, match="one of"):
        engine.op_resume("user", "g", answer="nie wiem")
    engine.op_resume("user", "g", answer="zakończ")
    assert said(until(engine, "g")) == ["koniec"]
    engine.op_place("user", "g", [{"step": g.ids["ask"], "rows": ["Dalej", "Zakończ"], "renamed": {"Pomiń": "Dalej"}}])
    assert sum(w["from"][0] == g.ids["ask"] for w in g.x["wires"]) == 2


def test_switch_and_if(engine):
    g = Draw(engine, params={"v": "Dwa"})
    g.add("switch", "switch", value="{v}", rows=["jeden", "dwa"])
    g.add("two", "if", left="{v}", **{"is": "contains", "right": "w"})
    g.add("log", "log", text="tak")
    g.add("other", "log", text="inne")
    g.link("start.start -> switch.enter", "switch.case.dwa -> two.enter", "two.yes -> log.enter", "switch.other -> other.enter")
    assert said(g.run()) == ["tak"]
    assert said(g.run(v="sto")) == ["inne"]


@pytest.mark.parametrize("line, why", [
    ("b.ok -> a.enter", "circles"), ("a.ok -> in.enter", "edge of a loop"), ("in.ok -> a.enter", "edge of a loop"), ("a.ok -> b.field.name", "can't be joined"),
    ("in.result.title -> b.field.name", "through memory"), ("a.result -> n.field.n", "doesn't fit"), ("a.nic -> b.enter", "has no output"), ("sum.result -> mem.var.v", "no moment"),
])
def test_lines_that_make_no_sense_are_refused(engine, line, why):
    g = Draw(engine, memory=[{"name": "v", "type": "number"}])
    for key, block in (("a", "book"), ("b", "book"), ("loop", "repeat"), ("n", "picky"), ("sum", "calc"), ("mem", "memory")):
        g.add(key, block)
    g.add("in", "book", inside="loop")
    g.link("start.start -> a.enter", "a.ok -> b.enter")
    before = json.dumps(g.x)
    with pytest.raises(MacroError, match=why):
        g.link(line)
    assert json.dumps(g.x) == before


def test_removed_dots_take_their_lines_and_undo_brings_them_back(engine):
    g = Draw(engine, params={"t": "x"})
    g.add("a", "book")
    g.link("start.start -> a.enter", "start.param.t -> a.field.name")
    engine.op_edit("user", "g", params={})
    assert len(g.x["wires"]) == 1
    engine.op_undo("user", "g")
    assert len(g.x["wires"]) == 2
    engine.op_remove("user", "g", g.ids["a"])
    assert g.x["wires"] == []


def test_renamed_variable_keeps_lines_and_names(engine):
    g = Draw(engine, memory=[{"name": "v", "type": "text", "value": "x"}])
    g.add("a", "book", name="{v}")
    g.add("m", "memory", show=["v"])
    g.add("log", "log", text="{nowa.title} {v}")
    g.link("start.start -> a.enter", "a.ok -> log.enter", "a.result.title -> m.var.v", "a.result -> log.name.nowa")
    engine.op_memory("user", "g", [{"name": "w", "type": "text", "value": "x"}], {"v": "w"})
    assert said(g.run()) == ["X X"]


def test_added_after_a_block_goes_into_its_line(engine):
    g = Draw(engine)
    g.add("a", "log", text="1")
    g.add("c", "log", text="3")
    g.link("start.start -> a.enter", "a.ok -> c.enter")
    engine.op_add("user", "g", log("2"), after=g.ids["a"])
    assert said(g.run()) == ["1", "2", "3"]
    done = engine.do("user", "g", log("4"), after=g.ids["c"])
    assert done["ok"] and said(g.run()) == ["1", "2", "3", "4"]


def test_empty_field_and_missing_input_are_shown_before_the_run(engine):
    g = Draw(engine)
    g.add("a", "book")
    g.add("t", "log", text="{nic}")
    texts = [p["text"] for p in engine.view(g.x)["problems"]]
    assert texts == ["name is empty", "{nic} is not in memory and has no line"]
    g.link("start.start -> a.enter")
    assert "name is empty" in g.run()["error"]


def test_memory_kept_for_the_next_run(engine):
    g = Draw(engine, memory=[{"name": "ile", "type": "number", "value": 0, "keep": True}])
    g.add("a", "change", name="ile", how="add", value="2")
    g.link("start.start -> a.enter")
    assert [g.run()["values"]["ile"] for _ in range(3)] == [2, 4, 6]


def test_graph_survives_a_restart_and_goes_on(engine, tmp_path):
    g = Draw(engine)
    g.add("loop", "repeat", times="2")
    g.add("ask", "ask", inside="loop", question="{i}?")
    g.add("log", "log", inside="loop")
    g.link("start.start -> loop.enter", "loop.each -> ask.enter", "ask.ok -> log.enter", "ask.result -> log.field.text")
    assert g.run()["status"] == "waiting"
    other = Engine(tmp_path, engine.blocks)
    for answer in ("raz", "dwa"):
        other.op_resume("user", "g", answer=answer)
        run = until(other, "g")
    assert run["status"] == "done" and said(run) == ["raz", "dwa"]


def test_two_macros_work_at_the_same_time(engine):
    both = threading.Barrier(2, timeout=5)
    engine.blocks["meet"] = replace(engine.blocks["wait"], name="meet", fields={}, run=lambda ctx: both.wait() and None)
    for name in ("g1", "g2"):
        g = Draw(engine, name)
        g.add("a", "meet")
        g.link("start.start -> a.enter")
        engine.op_run("user", name)
    assert [until(engine, n)["status"] for n in ("g1", "g2")] == ["done", "done"]


def test_graph_blocks_stay_out_of_list_macros(engine):
    with pytest.raises(MacroError, match="only in a graph"):
        engine.op_create("user", "x", steps=[{"block": "switch", "args": {"value": "1"}}])


# --- zwykłe makra zamienione na graf robią to samo ----------------------------

LISTS = {
    "pętle": ([{"block": "each", "args": {"list": ["a", "b"]}, "steps": [
        {"block": "repeat", "args": {"times": "{n}"}, "steps": [log("{item}{i}")]}, log("{item} done, {i}")]}, log("end")], {"n": 2}),
    "przerwanie": ([{"block": "repeat", "args": {"times": 2}, "steps": [{"block": "repeat", "args": {"times": 9}, "steps": [
        {"block": "if", "args": {"left": "{i}", "is": "greater", "right": 2}, "steps": [{"block": "break"}]}, log("{i}")]}, log("dalej")]}, log("koniec")], {}),
    "warunki": ([{"block": "each", "args": {"list": [1, 2, 3]}, "steps": [
        {"block": "if", "args": {"left": "{item}", "is": "equals", "right": 2}, "steps": [log("dwa"), {"block": "set", "args": {"value": "{item}"}, "save_as": "x"}],
         "else": [{"block": "if", "args": {"left": "{item}", "is": "greater", "right": 2}, "steps": [], "else": [log("mało")]}, log("inne")]}, log("po {item}")]},
        log("x={x}")], {}),
    "nazwy": ([{"block": "set", "args": {"value": {"a": [1, 2]}}, "save_as": "box"}, {"block": "each", "args": {"list": "{box.a}"}, "steps": [
        {"block": "set", "args": {"value": "{p}{item}"}, "save_as": "p"}]}, log("{p} {{x}} {box}")], {"p": "0"}),
    "puste": ([{"block": "repeat", "args": {"times": 0}, "steps": [log("nie")]}, {"block": "each", "args": {"list": []}, "steps": [log("nie")]},
               {"block": "repeat", "args": {"times": 5}}, {"block": "look", "args": {"what": "b"}, "save_as": "w"}, log("{w}")], {}),
}


@pytest.mark.parametrize("name", LISTS)
def test_list_turned_into_a_graph_says_the_same(engine, name):
    steps, params = LISTS[name]
    expected = go(engine, *steps, params=params, name="lista")
    assert expected["status"] == "done", expected
    before = json.dumps(engine._macro("lista"))
    x = engine.op_graph("user", "lista")
    assert engine.view(x)["problems"] == []
    engine.op_run("user", "lista (graf)")
    run = until(engine, "lista (graf)")
    assert run["status"] == "done" and said(run) == said(expected), run
    assert json.dumps(engine._macro("lista")) == before


def test_no_line_is_lost_when_turning(engine):
    for steps, params in LISTS.values():
        made = graph.from_list({"steps": engine.op_create("user", str(id(steps)), steps=steps, params=params)["steps"], "params": engine._macro(str(id(steps)))["params"]}, engine.blocks)
        x = {**made, "params": engine._macro(str(id(steps)))["params"]}
        count = len(x["wires"])
        graph.prune(x, engine.blocks)
        assert len(x["wires"]) == count


def test_answers_reach_later_steps_after_turning(engine):
    engine.op_create("user", "lista", steps=[{"block": "ask", "args": {"question": "Ile?"}, "save_as": "ile"}, log("{ile}={answer}")])
    engine.op_graph("user", "lista")
    engine.op_run("user", "lista (graf)")
    until(engine, "lista (graf)")
    engine.op_resume("user", "lista (graf)", answer="7")
    assert said(until(engine, "lista (graf)")) == ["7=7"]


def test_model_sees_the_lines(engine):
    engine.op_create("user", "lista", steps=[{"block": "look", "args": {"what": "a"}, "save_as": "w"}, log("{w}")])
    engine.op_graph("user", "lista")
    shown = engine.text(engine._macro("lista (graf)"))["steps"]
    assert "yes->3" in shown and "w<-2.result" in shown, shown


@pytest.mark.parametrize("number", EXAMPLES)
def test_examples_from_the_skill_turn_into_graphs(engine, number):
    engine._pinned = lambda step: {**step, "args": {k: {"anchor": "a"} if k == "at" else v for k, v in step.get("args", {}).items()}}
    for tool, args in calls(number):
        if tool == "create":
            name = args["name"]
            engine.op_create("user", name, args.get("desc", ""), args.get("params"), args.get("steps"))
        elif tool in ("add", "do") and args.get("save", True):
            step = {k: args[k] for k in ("block", "args", "save_as", "steps", "else") if k in args}
            engine.op_add("user", name, step, **{k: args[k] for k in ("after", "before", "inside", "branch") if k in args})
    if any(engine.view(engine._macro(name))["problems"]):
        pytest.skip("the example is not finished on purpose")
    made = graph.from_list(engine._macro(name), engine.blocks)
    x = engine.op_graph("user", name)
    assert engine.view(x)["problems"] == [] and len(x["wires"]) == len(made["wires"])


def test_permission_waits_in_a_graph_too(engine, tmp_path_factory):
    file = tmp_path_factory.mktemp("pliki") / "a.txt"
    file.write_text("stare")
    g = Draw(engine)
    g.add("w", "write_file", path=str(file), mode="overwrite")
    g.add("l", "from_list", list=["nowe"])
    g.add("end", "result", rows=["plik"])
    g.link("start.start -> w.enter", "l.result.item -> w.field.content", "w.ok -> end.enter", "w.result -> end.row.plik")
    run = g.run()
    assert run["status"] == "waiting", run
    assert run["ask"]["consent"] == "overwrite" and file.read_text() == "stare"
    engine.op_allow("user", "g")
    assert until(engine, "g")["result"] == {"plik": str(file)} and file.read_text() == "nowe"


def test_window_gets_dots_and_the_model_can_run_a_graph(macro):
    from engine import client
    macro("create", name="lista", desc="Test", params={"co": "a"})
    macro("add", macro="lista", block="log", args={"text": "{co}!"})
    seen = client.call("graph", by="user", macro="lista")["macro"]
    assert len(seen["wires"]) == 1 and {p["id"] for p in seen["ports"][seen["steps"][0]["id"]]} == {"start", "param.co"}
    text = macro("run", macro="lista (graf)", params={"co": "b"})
    assert "status: done" in text and "b!" in text, text
    assert "switch" not in macro("list")


def test_every_block_has_help_for_people(engine):
    for block in load_modules().values():
        parts = block.help.split("\n\n")
        assert len(parts) == 3 and parts[2].startswith("Przykład:"), block.name
