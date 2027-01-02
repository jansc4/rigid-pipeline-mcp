"""Półka: zapisane klocki z kodem i gotowe przykłady."""

import json
import os

import pytest

from engine import pycode
from engine.macros import MacroError, walk
from engine.ports import ports
from modules._code_examples import EXAMPLES
from test_graph import Draw, engine  # noqa: F401

CODE = {name: code for name, _, code in EXAMPLES}


def own(e):
    return [x for x in e.shelf() if not x.get("ready")]


@pytest.fixture
def e(engine):  # noqa: F811
    return engine


def test_a_saved_block_is_inserted_as_a_copy(e):
    g = Draw(e)
    g.add("k", "python", code="node_input int n\nn * 2", timeout=7)
    g.add("log", "log", text="x")
    sid = e.shelf_do("save", macro="g", step=g.ids["k"], name="  Razy  dwa ", desc="Podwaja")
    [item] = own(e)
    assert (item["name"], item["desc"], item["args"]["timeout"]) == ("Razy dwa", "Podwaja", 7)
    other = Draw(e, name="drugie")
    e.op_add("user", "drugie", {"block": item["block"], "args": item["args"], "title": item["name"]})
    e.op_change("user", "g", step=g.ids["k"], args={"code": "node_input int n\nn * 3"})
    with pytest.raises(MacroError, match="already has"):
        e.shelf_do("save", macro="g", step=g.ids["k"], name="razy DWA")
    assert e.shelf_do("save", macro="g", step=g.ids["k"], name="razy dwa", replace=True) == sid
    [made] = [s for s, _ in walk(other.x["steps"]) if s["block"] == "python"]
    assert made["title"] == "Razy dwa" and made["args"]["code"].endswith("* 2") and own(e)[0]["args"]["code"].endswith("* 3")
    for step, name in ((g.ids["log"], "a"), (g.ids["k"], " "), (g.ids["k"], "x" * 81)):
        with pytest.raises(MacroError):
            e.shelf_do("save", macro="g", step=step, name=name)


def test_shelf_survives_changes_and_mistakes(e):
    g = Draw(e)
    g.add("b", "bash", command="ls {folder}")
    g.add("p", "python", code="")
    first, second = (e.shelf_do("save", macro="g", step=g.ids["b"], name=n) for n in ("b", "a"))
    assert [x["name"] for x in own(e)] == ["a", "b"]
    with pytest.raises(MacroError, match="no code"):
        e.shelf_do("save", macro="g", step=g.ids["p"], name="c")
    with pytest.raises(MacroError, match="already has"):
        e.shelf_do("change", id=first, name="A")
    e.shelf_do("change", id=first, name="B", desc="nowy")
    e.shelf_do("remove", id=second)
    assert [(x["name"], x["desc"]) for x in own(e)] == [("B", "nowy")]
    assert [json.loads(p.read_text("utf-8"))["name"] for p in (e.folder / "trash").glob("shelf-*")] == ["a"]
    for bad in ({"do": "remove", "id": second}, {"do": "write", "items": []}):
        with pytest.raises(MacroError):
            e.shelf_do(**bad)
    (e.folder / "shelf.json").write_text("{zepsute", "utf-8")
    assert own(e) == [] and (e.folder / "shelf.broken").exists()


def test_examples_are_correct_blocks(e):
    assert len({name for name in CODE}) == len(EXAMPLES) == sum(1 for x in e.shelf() if x.get("ready"))
    for name, desc, code in EXAMPLES:
        assert desc.endswith(".") and not pycode.problem(code) and not pycode.undeclared(code) and not pycode.lost_imports(code), name
        assert ports({"memory": [], "params": {}, "steps": [], "wires": []}, e.blocks["python"], {"id": "s", "block": "python", "args": {"code": code}}), name


@pytest.mark.parametrize("name, given, way, wanted", [
    ("Co któryś obrót", {"numer": 10}, "case.teraz", None), ("Co któryś obrót", {"numer": 11}, None, None),
    ("Liczba z tekstu", {"tekst": "Cena: 1 299,50 zł"}, None, {"liczba": 1299.5}), ("Liczba z tekstu", {"tekst": "brak"}, "case.brak", None),
    ("Liczba z tekstu", {"tekst": "Pozostało 12 z 40"}, None, {"liczba": 12.0}),
    ("Bezpieczna nazwa pliku", {"tekst": 'a/b: "c"?  d.'}, None, {"nazwa": "a b c d"}), ("Bezpieczna nazwa pliku", {"tekst": "//"}, None, {"nazwa": "bez nazwy"}),
    ("Lista bez powtórzeń", {"lista": ["b", "a", "b"]}, None, {"bez_powtorzen": ["b", "a"], "ile": 2}),
    ("Suma i średnia", {"liczby": ["1,5", 2, 4]}, None, {"suma": 7.5, "srednia": 2.5, "najmniejsza": 1.5, "najwieksza": 4.0}),
    ("Suma i średnia", {"liczby": []}, None, {"suma": 0.0, "srednia": None}),
    ("Wartość z JSON", {"tekst": '{"zamowienie": {"cena": 5}}'}, None, {"wartosc": 5}), ("Wartość z JSON", {"tekst": "[1]"}, "case.brak", None)])
def test_examples_do_what_they_say(e, tmp_path, name, given, way, wanted):
    got, taken = run(e, tmp_path, CODE[name], given)
    assert taken == way and (wanted is None or wanted.items() <= got.items())


def test_examples_with_files_and_the_clock(e, tmp_path):
    old, new = tmp_path / "a.txt", tmp_path / "b.txt"
    for path, when in ((old, 1000), (new, 2000)):
        path.write_text("x")
        os.utime(path, (when, when))
    assert run(e, tmp_path, CODE["Najnowszy plik z listy"], {"pliki": [str(new), str(old), "/nie/ma"]}) == ({"najnowszy": str(new)}, None)
    assert run(e, tmp_path, CODE["Najnowszy plik z listy"], {"pliki": []})[1] == "case.pusto"
    day = run(e, tmp_path, CODE["Dzisiejsza data"], {})[0]
    assert len(day["data"]) == 10 and len(day["godzina"]) == 5 and day["dzien"]


def run(e, tmp_path, code, given):
    from engine.blocks import Context
    from engine.macros import bind_python

    class Yes(Context):
        def need_consent(self, *a, **k):
            pass
    ctx = Yes(settings={"home": str(e.folder)})
    block = e.blocks["python"]
    out = block.run(ctx, code=bind_python(code, given), timeout=60, packages=[], folder=str(tmp_path))
    return out, ctx.way or None
