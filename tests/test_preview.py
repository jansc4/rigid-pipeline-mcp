"""Klocek „Podgląd”: skąd bierze wartość, numery obrotów, obrazy i to, że nic nie zostaje na dysku."""

import io

import pytest
from PIL import Image

from engine.macros import MacroError
from test_engine import until
from test_graph import Draw, engine  # noqa: F401
from test_session import WORD, on_disk


def seen(e, g, key):
    return [(s["round"], s["text"]) for s in e.view(g.x)["seen"].get(g.ids[key], [])]


def go(e):
    e.op_run("user", "g")
    return until(e, "g")


def test_values_of_each_round_also_outside_the_loop(engine):  # noqa: F811
    g = Draw(engine, memory=[{"name": "suma", "type": "number", "value": 5}])
    g.add("loop", "repeat", times=3)
    g.add("add", "change", inside="loop", name="suma", how="add", value="{i}")
    g.add("calc", "calc", inside="loop", how="*", b=10)
    g.add("out", "preview")
    g.add("inner", "preview", inside="loop", value="mam {i}")
    g.add("bank", "memory")
    g.add("mem", "preview")
    g.link("start.start -> loop.enter", "loop.each -> add.enter", "loop.i -> calc.field.a", "calc.result -> out.field.value", "bank.var.suma -> mem.field.value")
    assert engine.view(g.x)["problems"] == []
    assert go(engine)["status"] == "done"
    assert seen(engine, g, "out") == [("1", "10"), ("2", "20"), ("3", "30")]
    assert seen(engine, g, "inner") == [("1", "mam 1"), ("2", "mam 2"), ("3", "mam 3")]
    assert seen(engine, g, "mem") == [("", "5"), ("1", "6"), ("2", "8"), ("3", "11")]
    go(engine)
    assert len(seen(engine, g, "mem")) == 4 and len(seen(engine, g, "out")) == 3             # nowe uruchomienie zaczyna od pustego
    engine.op_reset("user", "g")
    assert engine.view(g.x)["seen"] == {}


def test_a_preview_is_not_on_the_way(engine):  # noqa: F811
    g = Draw(engine)
    g.add("see", "preview")
    with pytest.raises(MacroError, match="no input"):
        g.link("start.start -> see.enter")
    assert go(engine)["status"] == "done" and seen(engine, g, "see") == []


def test_a_typed_value_goes_through_blocks_that_only_count(engine):  # noqa: F811
    g = Draw(engine)
    g.add("cut", "edit_text", content="Zdjęcie - Anna - Opera", do="take", start=" - ", end=" - ")
    g.add("see", "preview")
    g.link("cut.result -> see.field.value")
    go(engine)
    assert seen(engine, g, "see") == [("", "Anna")]


def test_a_picture_is_a_small_copy(engine, tmp_path):  # noqa: F811
    path = tmp_path / "Zdjęcie.PNG"
    Image.new("RGBA", (3000, 1500), (255, 0, 0, 255)).save(path, "PNG")
    broken = tmp_path / "zle.png"
    broken.write_text("to nie obraz")
    g = Draw(engine)
    g.add("loop", "each", list=[str(path), str(broken), str(tmp_path / "brak.jpg")])
    g.add("see", "preview")
    g.link("start.start -> loop.enter", "loop.item -> see.field.value")
    g.add("log", "log", inside="loop", text="{item}")
    g.link("loop.each -> log.enter")
    assert go(engine)["status"] == "done"
    shown = engine.view(g.x)["seen"][g.ids["see"]]
    assert [s["image"] for s in shown] == [True, False, False] and shown[1]["text"] == str(broken)
    path.unlink()                                       # kopia zostaje, choć plik zniknął
    picture = Image.open(io.BytesIO(engine.seen_picture(g.x["id"], g.ids["see"], str(shown[0]["n"]))))
    assert picture.size == (1280, 640)
    assert engine.seen_picture(g.x["id"], g.ids["see"], str(shown[1]["n"])) is None


def test_long_and_many_values_are_cut(engine):  # noqa: F811
    g = Draw(engine)
    g.add("loop", "repeat", times=150)
    g.add("log", "log", inside="loop", text="{i}")
    g.add("see", "preview", inside="loop", value="x" * 9000 + "{i}")
    g.link("start.start -> loop.enter", "loop.each -> log.enter")
    go(engine)
    shown = engine.view(g.x)["seen"][g.ids["see"]]
    assert len(shown) == 100 and shown[-1]["round"] == "150"
    assert len(shown[0]["text"]) == 200 and shown[-1]["text"].endswith("… (9003 znaków)")


def test_a_password_and_a_session_value_stay_off_the_disk(engine, tmp_path):  # noqa: F811
    g = Draw(engine, memory=[{"name": "haslo", "type": "text", "keep": "session"}, {"name": "gdzie", "type": "file", "keep": "session"}])
    g.add("ask", "ask", question="Hasło?", answer="password", popup=False)
    g.add("way", "ask", question="Gdzie?", answer="path", popup=False)
    g.add("bank", "memory")
    g.add("one", "preview")
    g.add("two", "preview")
    g.link("start.start -> ask.enter", "ask.ok -> way.enter", "ask.result -> bank.var.haslo", "way.result -> bank.var.gdzie",
           "bank.var.haslo -> one.field.value", "bank.var.gdzie -> two.field.value")
    here = tmp_path / "Tajny folder"
    here.mkdir()
    go(engine)
    engine.op_resume("user", "g", answer=WORD)
    until(engine, "g")
    engine.op_resume("user", "g", answer=str(here))
    assert until(engine, "g")["status"] == "done"
    assert seen(engine, g, "one")[-1][1] == "••••••" and seen(engine, g, "two")[-1][1] == str(here)
    assert WORD not in str(engine.view(g.x))
    assert not on_disk(tmp_path, WORD) and not on_disk(tmp_path, "Tajny folder")


def test_a_preview_inside_another_macro_keeps_all_its_rounds(engine):  # noqa: F811
    inner = Draw(engine, "srodek", params=[{"name": "x", "value": 0}])
    inner.add("log", "log", text="{x}")
    inner.add("see", "preview")
    inner.link("start.start -> log.enter", "start.param.x -> see.field.value")
    g = Draw(engine)
    g.add("loop", "repeat", times=3)
    g.add("m", "macro", inside="loop", macro=inner.x["id"])
    g.link("start.start -> loop.enter", "loop.each -> m.enter", "loop.i -> m.arg.x")
    assert go(engine)["status"] == "done"
    assert [t for _, t in seen(engine, inner, "see")] == ["1", "2", "3"]
