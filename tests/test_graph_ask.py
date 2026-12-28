"""Powrót do pytania po błędzie, kilka pytań naraz, kilka zmiennych naraz i wejście „nowa zmienna”."""

import pytest

from engine.macros import MacroError
from test_engine import said, until
from test_graph import Draw, engine  # noqa: F401
from test_session import WORD, on_disk

ROWS = [{"name": "haslo", "value": "Hasło?", "answer": "password"}, {"name": "ile", "value": "Ile?", "answer": "number"}]


def start(g):
    g.e.op_run("user", g.name)
    return until(g.e, g.name)


def reply(g, answer, by="user"):
    g.e.op_resume(by, g.name, answer=answer)
    return until(g.e, g.name)


def texts(e, x):
    return [p["text"] for p in e.view(x)["problems"]]


def test_an_error_leads_back_to_the_question(engine, tmp_path):  # noqa: F811
    good = tmp_path / "dobry"
    good.mkdir()
    g = Draw(engine, memory=[{"name": "gdzie", "type": "file", "keep": "session"}])
    g.add("ask", "ask", question="Gdzie?", answer="path", popup=False)
    g.add("cmd", "bash", command="test {gdzie} = " + str(good) + " || exit 3", folder=str(tmp_path))
    g.add("way", "switch", rows=[{"name": "3"}])
    g.add("end", "log", text="ok {gdzie}")
    g.add("bank", "memory")
    g.link("start.start -> ask.enter", "ask.ok -> cmd.enter", "ask.result -> bank.var.gdzie", "cmd.ok -> end.enter", "cmd.error -> way.enter",
           "cmd.result.code -> way.field.value", "way.case.3 -> ask.enter")
    assert texts(engine, g.x) == []
    start(g)
    reply(g, str(tmp_path))
    engine.op_allow("user", "g")
    run = until(engine, "g")
    if run["status"] == "waiting" and run["ask"].get("consent"):
        engine.op_allow("user", "g")
        run = until(engine, "g")
    assert run["ask"]["was"] == str(tmp_path) and "3" in run["ask"]["after"]        # zna odpowiedź, ale wrócił, więc pyta
    assert g.ids["cmd"] not in run["steps"]
    run = reply(g, str(good))
    if run["status"] == "waiting":
        engine.op_allow("user", "g")
        run = until(engine, "g")
    assert run["status"] == "done" and said(run) == [f"ok {good}"]


def test_circles_without_a_question_are_still_refused(engine):  # noqa: F811
    g = Draw(engine)
    g.add("a", "log", text="a")
    g.add("b", "log", text="b")
    g.add("ask", "ask", question="?", popup=False)
    g.link("start.start -> a.enter", "a.ok -> b.enter")
    with pytest.raises(MacroError, match="circles"):
        g.link("b.ok -> a.enter")
    g.link("b.ok -> ask.enter", "ask.ok -> a.enter")
    engine.op_remove("user", "g", g.ids["ask"])
    assert len(g.x["wires"]) == 2


def test_on_error_catches_again_after_each_answer(engine):  # noqa: F811
    g = Draw(engine)
    g.add("ask", "ask", question="Ścieżka?", popup=False)
    g.add("read", "read_file", path="{p}")
    g.add("catch", "on_error")
    g.link("start.start -> ask.enter", "ask.ok -> read.enter", "ask.result -> read.name.p", "catch.ok -> ask.enter")
    start(g)
    for _ in range(3):
        run = reply(g, "/nie/ma")
        assert run["status"] == "waiting" and run["ask"]["after"]


def test_several_questions_in_one_block(engine, tmp_path):  # noqa: F811
    g = Draw(engine, memory=[{"name": "haslo", "type": "text", "keep": "session"}])
    g.add("ask", "ask", rows=ROWS, question="Kto?", popup=False)
    g.add("bank", "memory")
    g.add("log", "log", text="{kto} {haslo} {ile}")
    g.link("start.start -> ask.enter", "ask.ok -> log.enter", "ask.result -> log.name.kto", "ask.result.haslo -> bank.var.haslo", "ask.result.ile -> log.name.ile")
    run = start(g)
    assert [f["answer"] for f in run["ask"]["fields"]] == ["text", "password", "number"]
    with pytest.raises(MacroError, match="only the user"):
        reply(g, {"result": "Ala", "haslo": WORD, "ile": 2}, by="model")
    with pytest.raises(MacroError, match="no answer yet: ile"):
        reply(g, {"result": "Ala", "result.haslo": WORD})
    with pytest.raises(MacroError, match="must be a number"):
        reply(g, {"result": "Ala", "result.haslo": WORD, "result.ile": "x"})
    assert engine.secrets._known == {}
    run = reply(g, {"result": "Ala", "result.haslo": WORD, "result.ile": "2"})
    assert engine.secrets.reveal(said(run)[0]) == f"Ala {WORD} 2"
    run = start(g)                                  # hasło już zna, więc pyta tylko o resztę
    assert [f["id"] for f in run["ask"]["fields"]] == ["result", "result.ile"]
    run = reply(g, '{"answer": "Ola", "ile": 3}', by="model")
    assert engine.secrets.reveal(said(run)[0]) == f"Ola {WORD} 3" and on_disk(engine.folder, WORD) == []


def test_several_questions_survive_a_fold(engine):  # noqa: F811
    g = Draw(engine, memory=[{"name": "haslo", "type": "text", "keep": "session"}])
    g.add("ask", "ask", rows=ROWS[:1], question="Kto?", popup=False)
    g.add("bank", "memory")
    g.link("start.start -> ask.enter", "ask.result.haslo -> bank.var.haslo")
    engine.op_fold("user", "g", [g.ids["ask"]], name="Dane")
    start(g)
    assert reply(g, {"result": "a", "haslo": WORD})["status"] == "done"
    run = engine._path(start(g))[-1]
    assert [f["id"] for f in run["ask"]["fields"]] == ["result"]


def test_one_block_changes_several_variables(engine):  # noqa: F811
    g = Draw(engine, memory=[{"name": n, "type": t, "value": v} for n, t, v in (("a", "text", "x"), ("b", "number", 1), ("c", "text", "z"))])
    g.add("change", "change", rows=[{"name": "b", "how": "add", "value": "4"}, {"name": "c", "value": "{a}!"}], name="a", how="clear")
    g.add("log", "log", text="[{a}] {b} {c}")
    g.link("start.start -> change.enter", "change.ok -> log.enter")
    assert said(g.run()) == ["[] 5 x!"]
    engine.op_memory("user", "g", [{**v, "name": {"b": "licznik"}.get(v["name"], v["name"])} for v in g.x["memory"]], {"b": "licznik"})
    assert said(g.run()) == ["[] 5 x!"] and texts(engine, g.x) == []


def test_a_line_to_the_new_variable_dot_makes_it(engine):  # noqa: F811
    g = Draw(engine)
    g.add("path", "ask", question="Gdzie?", answer="path", rows=ROWS)
    g.add("bank", "memory")
    g.link("path.result -> bank.var.+", "path.result.haslo -> bank.var.+", "path.result.ile -> bank.var.+", "path.result -> bank.var.+")
    assert [(v["name"], v["type"], v["keep"]) for v in g.x["memory"]] == [
        ("sciezka", "file", "session"), ("haslo", "text", "session"), ("ile", "number", False), ("sciezka2", "file", "session")]
    assert len(g.x["wires"]) == 4 and engine.op_targets("user", "g", g.ids["path"])["out:result"]
    engine.op_undo("user", "g")
    assert len(g.x["memory"]) == 3 and len(g.x["wires"]) == 3


def test_traps_are_pointed_out(engine, tmp_path):  # noqa: F811
    g = Draw(engine, memory=[{"name": "path_to_vault", "type": "text", "keep": "session"}])
    g.add("path", "ask", question="Gdzie?", answer="path")
    g.add("word", "ask", question="Hasło?", answer="password")
    g.add("bank", "memory")
    g.add("cmd", "bash", command="ls {path_to_valut}", folder=str(tmp_path))
    g.add("if", "if", **{"is": "not_equals", "right": "0"})
    g.link("start.start -> path.enter", "path.ok -> word.enter", "word.ok -> cmd.enter", "cmd.ok -> if.enter", "cmd.result.code -> if.field.left",
           "path.result -> bank.var.path_to_vault", "word.result -> bank.var.path_to_vault")
    g.add("change", "change", name="path_to_vault", how="clear")
    engine.op_change("user", "g", g.ids["change"], args={"name": "password"})
    found = " | ".join(texts(engine, g.x))
    for part in ("did you mean {path_to_vault}?", "two questions save", "exit code is always 0", "there is no 'password' in memory"):
        assert part in found, found


def test_known_names_show_their_own_dot(engine):  # noqa: F811
    g = Draw(engine, params={"kto": "ala"}, memory=[{"name": "sejf", "type": "text", "value": "dom"}])
    g.add("other", "book", name="inny")
    g.add("cmd", "bash", command="ls {sejf} {kto} {autor}")
    g.add("log", "log", text="{sejf} {kto}")
    found = {p["id"]: p["source"] for p in engine.view(g.x)["ports"][g.ids["cmd"]] if p["id"].startswith("name.")}
    assert found == {"name.sejf": "memory", "name.kto": "param", "name.autor": ""}
    assert [t for t in texts(engine, g.x) if "no line" in t] == ["{autor} is not in memory and has no line"]
    engine.op_remove("user", "g", g.ids["cmd"])
    g.link("start.start -> other.enter", "other.ok -> log.enter")
    assert said(g.run()) == ["dom ala"]
    g.link("other.result.title -> log.name.sejf")           # linia wygrywa z Pamięcią
    linked = said(g.run())
    assert linked[0] != "dom ala" and linked[0].endswith(" ala")
    engine.op_memory("user", "g", [{**g.x["memory"][0], "name": "skrytka"}], {"sejf": "skrytka"})
    assert said(g.run()) == linked and any(w["to"][1] == "name.skrytka" for w in g.x["wires"])
