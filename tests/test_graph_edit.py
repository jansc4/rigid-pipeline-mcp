"""Większe zmiany grafu: zwijanie, powielanie, ramki, podpowiedzi i parametry z listą."""

import pytest

from engine.macros import MacroError, walk
from test_engine import said
from test_graph import Draw, engine  # noqa: F401


def block(g, kind):
    return next(s for s, _ in walk(g.x["steps"]) if s["block"] == kind)


def fold(e, g, name, *keys):
    """Zwija i zwraca wynik takiego samego uruchomienia."""
    e.op_fold("user", g.name, [g.ids[k] for k in keys], name)
    return block(g, "macro")


def test_fold_a_chain_with_names_lines_and_memory(engine):  # noqa: F811
    g = Draw(engine, params={"kto": "ala"}, memory=[{"name": "n", "type": "number", "value": 3}, {"name": "tytul", "type": "text"},
                                                    {"name": "lista", "type": "text[]"}, {"name": "pusta", "type": "text"}])
    g.add("before", "book", name="wstęp")
    g.add("book", "book", name="{kto}")
    g.add("log", "log", text="{n} {x}")
    g.add("plus", "change", name="n", how="add", value="2")
    g.add("app", "change", name="lista", how="append", value="{n}")
    g.add("set", "change", name="pusta", how="set", value="pełna")
    g.add("end", "log", text="{tytul} {n} {lista} {pusta} {s}")
    g.add("mem", "memory")
    g.link("start.start -> before.enter", "before.ok -> book.enter", "book.ok -> log.enter", "log.ok -> plus.enter", "plus.ok -> app.enter", "app.ok -> set.enter",
           "set.ok -> end.enter", "before.result.pages -> log.name.x", "book.result.title -> mem.var.tytul", "book.result.pages -> end.name.s")
    before = g.run()
    made = fold(engine, g, "środek", "book", "log", "plus", "app", "set")
    run = g.run()
    assert run["status"] == "done", run["error"]
    assert said(run) == said(before)
    assert run["values"] == before["values"]
    assert {p["name"] for p in engine._macro("środek")["params"]} == {"kto", "n", "lista", "pusta", "strony", "tytul"}
    assert made["args"]["macro"] == engine._macro("środek")["id"]
    assert engine.view(g.x)["problems"] == [] and engine.view(engine._macro("środek"))["problems"] == []
    engine.op_undo("user", "g")
    assert said(g.run()) == said(before) and not any(s["block"] == "macro" for s in g.x["steps"])


@pytest.mark.parametrize("what", ["a", "b", "x"])
def test_fold_with_several_ways_out(engine, what):  # noqa: F811
    g = Draw(engine, params={"co": what})
    g.add("look", "look", what="{co}")
    g.add("yes", "log", text="tak")
    g.add("no", "log", text="nie")
    g.add("after", "log", text="dalej")
    g.link("start.start -> look.enter", "look.yes -> yes.enter", "look.no -> no.enter", "yes.ok -> after.enter")
    before = said(g.run())
    fold(engine, g, "blok", "look", "yes")
    assert [r["name"] for r in block(g, "switch")["rows"]] == ["Zapisz w dzienniku", "koniec", "Zapisz w dzienniku 2"]
    run = g.run()
    assert run["status"] == "done", run["error"]
    assert said(run) == before


def test_fold_keeps_the_error_way(engine):  # noqa: F811
    g = Draw(engine)
    g.add("a", "log", text="a")
    g.add("bad", "fail_if", value="bad")
    g.add("help", "log", text="ratunek")
    g.link("start.start -> a.enter", "a.ok -> bad.enter", "bad.error -> help.enter")
    fold(engine, g, "blok", "a", "bad")
    assert said(g.run()) == ["a", "ratunek"]


def test_fold_inside_a_loop(engine):  # noqa: F811
    g = Draw(engine, params={"co": ["a", "b", "c"]}, memory=[{"name": "ile", "type": "number", "value": 0}])
    g.add("loop", "each", list="{co}")
    g.add("inner", "repeat", inside="loop", times=2)
    g.add("in", "log", inside="inner", text="{item}{i}")
    g.add("plus", "change", inside="loop", name="ile", how="add", value="{i}")
    g.add("log", "log", inside="loop", text="{item} {i} {ile}")
    g.add("look", "look", inside="loop", what="{item}")
    g.link("start.start -> loop.enter", "loop.each -> inner.enter", "inner.each -> in.enter", "inner.done -> plus.enter", "plus.ok -> log.enter", "log.ok -> look.enter",
           "look.no -> loop.break")
    before = said(g.run())
    fold(engine, g, "obrót", "inner", "plus", "log")
    assert said(g.run()) == before == ["a1", "a2", "a 1 1", "b1", "b2", "b 2 3"]
    fold(engine, g, "wszystko", "loop")
    run = g.run()
    assert run["status"] == "done", run["error"]
    assert said(run) == before


def test_fold_refuses_what_it_cannot_keep(engine):  # noqa: F811
    g = Draw(engine)
    for k in "abc":
        g.add(k, "log", text=k)
    g.add("loop", "repeat", times=2)
    g.add("in", "log", inside="loop", text="x")
    g.link("start.start -> a.enter", "a.ok -> b.enter", "b.ok -> c.enter", "c.ok -> loop.enter", "loop.each -> in.enter")
    count = len(engine.macros)
    for keys, why in ((("a", "c"), "more than one place"), (("a", "in"), "same loop"), (("start",), "select the blocks")):
        with pytest.raises(MacroError, match=why):
            fold(engine, g, "x", *keys)
    assert len(engine.macros) == count
    assert said(g.run()) == ["a", "b", "c", "x", "x"]


def test_duplicate_keeps_inner_lines(engine):  # noqa: F811
    g = Draw(engine, params={"t": "x"})
    g.add("loop", "repeat", times=2)
    g.add("book", "book", inside="loop")
    g.add("log", "log", inside="loop")
    g.link("start.start -> loop.enter", "loop.each -> book.enter", "book.ok -> log.enter", "book.result.title -> log.field.text", "start.param.t -> book.field.name")
    engine.op_duplicate("user", "g", [g.ids["loop"]])
    first, second = [s for s in g.x["steps"] if s["block"] == "repeat"]
    engine.op_link("user", "g", [first["id"], "done"], [second["id"], "enter"])
    assert said(g.run()) == ["X"] * 4


def test_place_moves_between_frames_in_one_change(engine):  # noqa: F811
    g = Draw(engine)
    g.add("loop", "repeat", times=2)
    g.add("a", "log", text="a")
    g.link("start.start -> loop.enter", "loop.done -> a.enter")
    engine.op_place("user", "g", [{"step": g.ids["a"], "x": 900, "y": 500, "inside": g.ids["loop"]}])
    assert block(g, "repeat")["steps"][0]["id"] == g.ids["a"]
    assert len(g.x["wires"]) == 1 and block(g, "repeat")["w"] > 900      # linia przez brzeg znika, a ramka rośnie
    engine.op_undo("user", "g")
    assert len(g.x["wires"]) == 2 and block(g, "repeat")["steps"] == []
    with pytest.raises(MacroError, match="outside of loops"):
        engine.op_place("user", "g", [{"step": g.ids["start"], "inside": g.ids["loop"]}])
    with pytest.raises(MacroError, match="into itself"):
        engine.op_place("user", "g", [{"step": g.ids["loop"], "inside": g.ids["loop"]}])


def test_targets_and_adding_from_a_line(engine):  # noqa: F811
    g = Draw(engine)
    g.add("book", "book", name="x")
    g.add("log", "log")
    found = engine.op_targets("user", "g", g.ids["book"], "result.pages")
    assert [g.ids["log"], "field.text"] in found["out:result.pages"] and {"log", "picky", "calc"} <= set(found["blocks"]) and "together" not in found["blocks"]
    assert [g.ids["log"], "enter"] in engine.op_targets("user", "g", g.ids["book"])["out:ok"]
    engine.op_add("user", "g", {"block": "picky", "x": 5, "y": 5, "args": {}}, link=[g.ids["book"], "result.pages", "out"])
    assert g.x["wires"][-1]["to"][1] == "field.n"
    before = len(g.x["steps"])
    with pytest.raises(MacroError, match="no dot that fits"):
        engine.op_add("user", "g", {"block": "together", "args": {}}, link=[g.ids["book"], "result.pages", "out"])
    assert len(g.x["steps"]) == before


def test_a_block_added_in_the_middle_makes_room(engine):  # noqa: F811
    g = Draw(engine)
    engine.op_add("user", "g", {"block": "log", "args": {"text": "b"}}, after=g.ids["start"])
    engine.op_add("user", "g", {"block": "log", "args": {"text": "a"}}, after=g.ids["start"])
    assert said(g.run()) == ["a", "b"]
    xs = {s["args"].get("text"): s["x"] for s in g.x["steps"]}
    assert xs[None] < xs["a"] < xs["b"]


def commands(e):
    """Makro programu z listą komend."""
    p = Draw(e, "Program")
    e.op_edit("user", "Program", params=[{"name": "komenda", "value": "otwórz", "choices": ["otwórz", "zapisz"]},
                                         {"name": "plik", "value": "", "type": "file", "when": {"komenda": ["otwórz"]}},
                                         {"name": "nazwa", "value": "nowa", "when": {"komenda": ["zapisz"]}}])
    p.add("way", "switch", value="{komenda}", rows=["otwórz", "zapisz"])
    p.add("o", "log", text="otwieram {plik}")
    p.add("z", "log", text="zapisuję {nazwa}")
    p.link("start.start -> way.enter", "way.case.otwórz -> o.enter", "way.case.zapisz -> z.enter")
    return p


def test_a_macro_with_commands(engine):  # noqa: F811
    p = commands(engine)
    g = Draw(engine)
    g.add("m", "macro", macro="Program", values={"plik": "a.txt"})
    g.link("start.start -> m.enter")
    dots = lambda: {q["id"] for q in engine.view(g.x)["ports"][g.ids["m"]] if q["id"].startswith("arg.")}  # noqa: E731
    assert dots() == {"arg.komenda", "arg.plik"}
    assert said(g.run()) == ["otwieram a.txt"]
    engine.op_change("user", "g", g.ids["m"], {"values": {"komenda": "zapisz"}})
    assert dots() == {"arg.komenda", "arg.nazwa"} and said(g.run()) == ["zapisuję nowa"]
    engine.op_change("user", "g", g.ids["m"], {"values": {"komenda": "skasuj"}})
    assert "must be one of otwórz, zapisz" in g.run()["error"]
    engine.op_change("user", "g", g.ids["m"], {"values": {"komenda": "zapisz", "nazwa": "x"}})
    params = [dict(q) for q in p.x["params"]]
    params[2]["name"] = "tytuł"
    engine.op_edit("user", "Program", params=params, renamed={"nazwa": "tytuł"})
    assert said(g.run()) == ["zapisuję x"]
    with pytest.raises(MacroError, match="another parameter with choices"):
        engine.op_edit("user", "Program", params=[{"name": "a", "when": {"b": ["c"]}}])


def test_result_gives_empty_for_a_way_not_taken(engine):  # noqa: F811
    g = Draw(engine)
    g.add("book", "book", name="x")
    g.add("end", "result", rows=["t"])
    g.link("start.start -> end.enter", "book.result.title -> end.row.t")
    assert g.run()["result"] == {"t": ""}




def test_a_second_graph_of_the_same_list_gets_its_own_name(engine):  # noqa: F811
    engine.op_create("user", "lista", steps=[{"block": "log", "args": {"text": "a"}}])
    assert [engine.op_graph("user", "lista")["name"] for _ in range(2)] == ["lista (graf)", "lista (graf 2)"]


def test_a_question_with_buttons_starts_with_two_ways(engine):  # noqa: F811
    g = Draw(engine)
    g.add("ask", "ask_way", question="Dalej?")
    assert [r["name"] for r in block(g, "ask_way")["rows"]] == ["Tak", "Nie"]
