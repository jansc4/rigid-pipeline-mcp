"""Klocek „Gdy błąd”, błędy po polsku i grupy."""

from dataclasses import replace

import pytest

from engine.blocks import NeedsSpot
from engine.macros import MacroError, walk
from engine.polish import _table, polish
from test_engine import said
from test_graph import Draw, engine  # noqa: F401


@pytest.fixture(autouse=True)
def fails(engine):  # noqa: F811
    """Klocek „look” zgłasza, że nie widzi elementu, gdy ma patrzeć na „brak”."""
    block, old = engine.blocks["look"], engine.blocks["look"].run

    def run(ctx, what):
        if what == "brak":
            raise NeedsSpot("what", "can't find the element: gone", None)
        if what == "źle":
            raise ValueError("path must be a full path, got x")
        return old(ctx, what=what)
    engine.blocks["look"] = replace(block, run=run)


def catch(g, inside=None, **args):
    g.add("catch", "on_error", inside=inside, **args)
    g.add("tell", "log", inside=inside, text="{m} | {t} | {b} | {n}")
    g.link("catch.ok -> tell.enter", "catch.result -> tell.name.m", "catch.result.text -> tell.name.t", "catch.result.block -> tell.name.b", "catch.result.number -> tell.name.n")


def test_one_block_catches_the_errors_of_all(engine):  # noqa: F811
    g = Draw(engine, params={"co": "źle"})
    g.add("a", "log", text="start")
    g.add("look", "look", what="{co}")
    g.link("start.start -> a.enter", "a.ok -> look.enter")
    catch(g)
    title, text = engine.blocks["look"].title, "Podaj pełną ścieżkę, na przykład /home/… albo ~/…"
    run = g.run()
    assert run["status"] == "done" and said(run) == ["start", f"{title} (klocek 3): {text} | {text} | {title} | 3"]
    assert run["steps"][g.ids["look"]]["state"] == "failed"
    assert "Nie widzę tego elementu." in said(g.run(co="brak"))[1]      # nie pyta o wskazanie
    assert engine.view(g.x)["problems"] == []


def test_a_missing_element_still_asks_without_a_way_for_errors(engine):  # noqa: F811
    g = Draw(engine)
    g.add("look", "look", what="brak")
    g.link("start.start -> look.enter")
    assert g.run()["status"] == "waiting"


def test_own_error_line_wins_and_many_lines_meet_in_one_block(engine):  # noqa: F811
    g = Draw(engine, params={"co": "źle"})
    g.add("look", "look", what="{co}")
    g.add("two", "look", what="źle")
    g.link("start.start -> look.enter", "look.yes -> two.enter")
    catch(g, which="wired")
    assert g.run()["status"] == "failed"
    g.link("look.error -> catch.enter", "two.error -> catch.enter")
    assert "klocek 2" in said(g.run())[0]
    assert "klocek 3" in said(g.run(co="a"))[0]


def test_an_error_while_handling_an_error_stops_the_macro(engine):  # noqa: F811
    g = Draw(engine)
    g.add("look", "look", what="źle")
    g.link("start.start -> look.enter")
    g.add("catch", "on_error")
    g.add("again", "look", what="źle")
    g.link("catch.ok -> again.enter")
    run = g.run()
    assert run["status"] == "failed" and run["at"] == g.ids["again"]


@pytest.mark.parametrize("where, lines", [("loop", 3), (None, 1)])
def test_in_a_loop_the_next_round_goes_on(engine, where, lines):  # noqa: F811
    g = Draw(engine)
    g.add("loop", "repeat", times=3)
    g.add("look", "look", inside="loop", what="źle")
    g.link("start.start -> loop.enter", "loop.each -> look.enter")
    catch(g, inside=where)
    run = g.run()
    assert run["status"] == "done" and len(said(run)) == lines and run["frames"] == {}


def test_errors_inside_parallel_ways_and_inner_macros(engine):  # noqa: F811
    inner = Draw(engine, "środek")
    inner.add("look", "look", what="źle")
    inner.link("start.start -> look.enter")
    g = Draw(engine)
    g.add("both", "together")
    g.add("bad", "macro", macro="środek")
    g.add("slow", "log", text="obok")
    g.link("start.start -> both.enter", "both.case.1 -> bad.enter", "both.case.2 -> slow.enter")
    catch(g)
    run = g.run()
    assert run["status"] == "done" and run["below"] == {}
    assert f"środek → {engine.blocks['look'].title} (klocek 3)" in said(run)[-1]


def test_two_catchers_in_one_place_are_a_problem(engine):  # noqa: F811
    g = Draw(engine)
    g.add("a", "on_error")
    g.add("b", "on_error")
    assert [p["step"] for p in engine.view(g.x)["problems"]] == [g.ids["b"]]


def test_errors_are_told_in_polish():
    assert len(_table()) > 120
    assert polish("the command did not finish within 5 s and was stopped") == "Komenda nie skończyła się w 5 s, więc ją zatrzymałem."
    assert polish("exit code 1: nope") == "Komenda skończyła się błędem (kod 1): nope"
    assert polish("something new") == "something new"


# --- grupy ----------------------------------------------------------------

def chain(engine):  # noqa: F811
    g = Draw(engine)
    for n, key in enumerate("abcd"):
        g.add(key, "log", text=key)
        engine.op_place("user", "g", [{"step": g.ids[key], "x": 300 * (n + 1), "y": 0}])
    g.link("start.start -> a.enter", "a.ok -> b.enter", "b.ok -> c.enter", "c.ok -> d.enter")
    return g


def at(g, key):
    return next(s["x"] for s, _ in walk(g.x["steps"]) if s["id"] == g.ids[key])


def test_a_group_hides_blocks_and_changes_nothing_else(engine):  # noqa: F811
    g = chain(engine)
    engine.op_group("user", "g", [g.ids[k] for k in "abc"], name="Logowanie", closed=True)
    [group] = engine.view(g.x)["groups"]
    assert group["name"] == "Logowanie" and group["closed"] and at(g, "d") == 1200 - 600
    assert said(g.run()) == ["a", "b", "c", "d"]
    engine.op_group("user", "g", group=group["id"], closed=False)
    assert at(g, "d") == 1200
    engine.op_group("user", "g", group=group["id"], closed=True)
    engine.op_ungroup("user", "g", group["id"])
    assert at(g, "d") == 1200 and g.x["groups"] == []
    for _ in range(4):
        engine.op_undo("user", "g")
    assert not g.x.get("groups") and len(g.x["wires"]) == 4


def test_group_members_come_and_go(engine):  # noqa: F811
    g = chain(engine)
    engine.op_group("user", "g", [g.ids["a"], g.ids["b"]])
    [first] = g.x["groups"]
    engine.op_add("user", "g", {"block": "log", "args": {"text": "nowy"}}, after=g.ids["a"])
    assert len(first["steps"]) == 3
    engine.op_group("user", "g", group=first["id"], add=[g.ids["c"]], take=[g.ids["a"]])
    assert g.ids["c"] in first["steps"] and g.ids["a"] not in first["steps"]
    engine.op_group("user", "g", [g.ids["b"], g.ids["d"]])
    assert g.ids["b"] not in first["steps"]
    engine.op_duplicate("user", "g", [g.ids["b"], g.ids["d"]])
    assert len(g.x["groups"]) == 3
    engine.op_remove("user", "g", first["steps"][:])
    assert first["id"] not in [x["id"] for x in g.x["groups"]]
    with pytest.raises(MacroError):
        engine.op_group("user", "g", group="nic", closed=True)



def nested(engine):  # noqa: F811
    """Pętla „out” z pętlą „in” i trzema klockami, a za nią klocek „z”; wszystko w jednym rzędzie."""
    g = Draw(engine)
    g.add("out", "repeat", times=2)
    g.add("in", "repeat", inside="out", times=1)
    for key in "abc":
        g.add(key, "log", inside="in", text=key)
    g.add("z", "log", text="z")
    places = {"out": (300, 0), "in": (430, 80), "a": (560, 160), "b": (860, 160), "c": (1160, 160), "z": (2000, 0)}
    engine.op_place("user", "g", [{"step": g.ids[k], "x": x, "y": y} for k, (x, y) in places.items()])
    g.link("start.start -> out.enter", "out.each -> in.enter", "in.each -> a.enter", "a.ok -> b.enter", "b.ok -> c.enter",
           "c.ok -> in.next", "in.done -> out.next", "out.done -> z.enter")
    return g


def frame(g, key):
    return next(s for s, _ in walk(g.x["steps"]) if s["id"] == g.ids[key])


def sizes(g):
    return {key: (frame(g, key).get("w"), frame(g, key).get("h"), frame(g, key)["x"]) for key in g.ids if key != "start"}


def test_a_collapsed_loop_takes_one_block_and_the_loop_around_it_shrinks(engine):  # noqa: F811
    g = nested(engine)
    before = sizes(g)
    engine.op_collapse("user", "g", g.ids["in"])
    after = sizes(g)
    assert frame(g, "in")["closed"] and after["out"][0] == 430 + 225 + 120 - 300
    assert after["z"][2] == before["z"][2] - (before["out"][0] - after["out"][0])
    assert said(g.run()) == ["a", "b", "c", "a", "b", "c", "z"]
    engine.op_place("user", "g", [{"step": g.ids["z"], "y": 5}])           # zapis innej zmiany nie rozpycha ramki z powrotem
    assert sizes(g)["out"][:2] == after["out"][:2]
    engine.op_collapse("user", "g", g.ids["in"], closed=False)
    assert sizes(g) == before and "closed" not in frame(g, "in") and "room" not in frame(g, "in")


def test_a_group_inside_a_loop_makes_the_loop_smaller_too(engine):  # noqa: F811
    g = nested(engine)
    before = sizes(g)
    engine.op_group("user", "g", [g.ids[k] for k in "abc"], closed=True)
    small = sizes(g)
    assert small["in"][0] == 560 + 225 + 120 - 430 and small["out"][0] < before["out"][0]
    engine.op_ungroup("user", "g", g.x["groups"][0]["id"])
    assert sizes(g) == before
    engine.op_collapse("user", "g", g.ids["out"])
    engine.op_undo("user", "g")
    assert sizes(g) == before
    with pytest.raises(MacroError):
        engine.op_collapse("user", "g", g.ids["a"])
