"""Zmienne do wyłączenia silnika: pytanie raz, nic na dysku, czyszczenie i wymiana silnika na nowszy."""

import time
from pathlib import Path

import httpx
import pytest

from engine import client
from engine.core import Engine
from engine.macros import MacroError
from test_engine import said
from test_graph import Draw, engine  # noqa: F401

WORD = "Taj#ne hasło"
MEMORY = [{"name": "haslo", "type": "text", "keep": "session"}, {"name": "sciezka", "type": "file", "keep": "session"}]


def vault(e, tmp_path):
    (tmp_path / "sejf-jana").mkdir(exist_ok=True)
    g = Draw(e, memory=MEMORY)
    g.add("path", "ask", question="Gdzie?", answer="path", remember="sciezka", popup=False)
    g.add("word", "ask", question="Hasło?", answer="password", remember="haslo", popup=False)
    g.add("log", "log", text="{sciezka} {haslo}")
    g.link("start.start -> path.enter", "path.ok -> word.enter", "word.ok -> log.enter")
    return g


def on_disk(folder: Path, text: str) -> list:
    return [p for p in folder.rglob("*.json") if text in p.read_text("utf-8")]


def go(g, *answers):
    e, mid = g.e, g.x["id"]
    e.op_run("user", mid)
    e.wait(mid, 5)
    for a in answers:
        assert e.runs[mid]["status"] == "waiting", e.runs[mid]
        e.op_resume("user", mid, answer=a)
        e.wait(mid, 5)
    return e.runs[mid]


def test_it_asks_once_and_keeps_nothing_on_disk(engine, tmp_path):  # noqa: F811
    g, path = vault(engine, tmp_path), str(tmp_path / "sejf-jana")
    run = go(g, path, WORD)
    assert run["status"] == "done" and said(run)[0].startswith(path + " ••••••")
    run = go(g)                                     # drugi raz bez pytań, hasło dalej działa
    assert run["status"] == "done" and engine.secrets.reveal(said(run)[0]) == f"{path} {WORD}"
    assert WORD not in str(run) + str(engine.view(g.x)) + str(engine.text(g.x))
    assert on_disk(engine.folder, WORD) == [] and on_disk(engine.folder, path) == []
    assert Engine(engine.folder, engine.blocks).runs[g.x["id"]]["values"] == {}


def test_clearing_makes_it_ask_again(engine, tmp_path):  # noqa: F811
    g, path = vault(engine, tmp_path), str(tmp_path / "sejf-jana")
    go(g, path, WORD)
    engine.op_forget("user", g.x["id"], ["haslo"])
    assert engine.secrets._known == {} and "haslo" not in engine.session[g.x["id"]]
    assert go(g, "drugie hasło")["status"] == "done"
    (tmp_path / "sejf-jana").rmdir()                # ścieżki już nie ma, więc pyta o nią jeszcze raz
    engine.op_run("user", g.x["id"])
    engine.wait(g.x["id"], 5)
    assert engine.runs[g.x["id"]]["ask"]["answer"] == "path"


def test_a_wrong_password_is_cleared_by_the_macro(engine, tmp_path):  # noqa: F811
    g = Draw(engine, memory=MEMORY[:1])
    g.add("word", "ask", question="Hasło?", answer="password", remember="haslo", popup=False)
    g.add("clear", "change", name="haslo", how="clear")
    g.link("start.start -> word.enter", "word.ok -> clear.enter")
    assert go(g, WORD)["status"] == "done" and engine.secrets._known == {}
    assert go(g, WORD)["status"] == "done"          # znów zapytał


def test_the_variable_can_be_renamed_and_dropped(engine, tmp_path):  # noqa: F811
    g = vault(engine, tmp_path)
    mid = g.x["id"]
    go(g, str(tmp_path / "sejf-jana"), WORD)
    engine.op_memory("user", mid, [{**MEMORY[0], "name": "klucz"}, MEMORY[1]], {"haslo": "klucz"})
    assert g.x["steps"] and go(g)["status"] == "done"
    engine.op_memory("user", mid, [MEMORY[1]])
    assert list(engine.session[mid]) == ["sciezka"]
    assert any("'klucz' in memory" in p["text"] for p in engine.view(g.x)["problems"])
    with pytest.raises(MacroError, match="starting value"):
        engine.op_memory("user", mid, [{**MEMORY[0], "value": WORD}])


def test_a_password_in_a_permanent_variable_is_asked_again_after_a_restart(engine, tmp_path):  # noqa: F811
    g = Draw(engine, memory=[{**MEMORY[0], "keep": True}])
    g.add("word", "ask", question="Hasło?", answer="password", remember="haslo", popup=False)
    g.link("start.start -> word.enter")
    go(g, WORD)
    assert go(g, WORD)["status"] == "done"          # znacznik bez hasła nie udaje odpowiedzi


def test_a_list_has_no_memory_to_remember_in(engine):  # noqa: F811
    engine.op_create("user", "w", steps=[{"block": "ask", "args": {"question": "?", "remember": "x", "popup": False}}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    assert "only in a graph" in engine.runs["w"]["error"]


def test_a_newer_engine_takes_the_session_over(macro):
    def call(op, **args):
        return client.call(op, by="user", **args)
    call("create", name="g", steps=[])
    call("graph", macro="g")
    info = client.ensure()
    with httpx.Client(trust_env=False, headers={"authorization": f"Bearer {info['token']}"}, base_url=f"http://127.0.0.1:{info['port']}") as http:
        def state():
            return http.get("/api/state", params={"macro": mid}).json()["macro"]
        mid = next(m["id"] for m in http.get("/api/state").json()["macros"] if m["graph"])
        call("memory", macro=mid, variables=MEMORY[:1])
        start = state()["steps"][0]["id"]
        call("add", macro=mid, step={"block": "ask", "args": {"question": "?", "answer": "password", "remember": "haslo", "popup": False}}, link=[start, "start", "out"])
        call("run", macro=mid)
        while state()["run"]["status"] == "running":
            time.sleep(0.05)
        call("resume", macro=mid, answer=WORD)
        while state()["run"]["status"] != "done":
            time.sleep(0.05)
    before = client.ping()
    assert before["holds"] and client._renew()
    end = time.monotonic() + 15
    while b"RIGID_ENGINE_SESSION=" not in Path(f"/proc/{before['pid']}/environ").read_bytes() or not client.ping():
        assert time.monotonic() < end
        time.sleep(0.05)
    after = client.ping()
    assert after["pid"] == before["pid"] and after["holds"]
    assert on_disk(client.home(), WORD) == []
    info = client.ensure()
    with httpx.Client(trust_env=False, headers={"authorization": f"Bearer {info['token']}"}, base_url=f"http://127.0.0.1:{info['port']}") as http:
        call("run", macro=mid)
        end = time.monotonic() + 5
        while http.get("/api/state", params={"macro": mid}).json()["macro"]["run"]["status"] != "done":
            assert time.monotonic() < end           # nie zapytał drugi raz
            time.sleep(0.05)
    assert client.stop() and client.ensure() and not client.ping()["holds"]


def test_a_folded_question_still_asks_once(engine, tmp_path):  # noqa: F811
    g, path = vault(engine, tmp_path), str(tmp_path / "sejf-jana")
    engine.op_fold("user", g.x["id"], [g.ids["path"], g.ids["word"]], name="Dane")
    assert go(g, path, WORD)["status"] == "done"
    run = go(g)
    assert run["status"] == "done" and engine.secrets.reveal(said(run)[0]) == f"{path} {WORD}"
    assert on_disk(engine.folder, WORD) == [] and on_disk(engine.folder, path) == []


def wired(e, tmp_path, **args):
    (tmp_path / "sejf-jana").mkdir(exist_ok=True)
    g = Draw(e, memory=[MEMORY[1]])
    g.add("path", "ask", question="Gdzie?", answer="path", popup=False, **args)
    g.add("log", "log", text="{sciezka}")
    g.add("bank", "memory")
    g.link("start.start -> path.enter", "path.ok -> log.enter", "path.result -> bank.var.sciezka")
    return g, str(tmp_path / "sejf-jana")


def test_a_line_to_a_session_variable_is_enough(engine, tmp_path):  # noqa: F811
    g, path = wired(engine, tmp_path)
    assert engine.view(g.x)["remembers"] == {g.ids["path"]: {"result": "sciezka"}}
    go(g, path)
    run = go(g)
    assert run["status"] == "done" and said(run) == [path] and on_disk(engine.folder, path) == []
    engine.op_change("user", "g", g.ids["path"], args={"remember": "-"})        # człowiek woli pytanie za każdym razem
    assert engine.view(g.x)["remembers"] == {} and said(go(g, path)) == [path]


def test_a_line_to_other_variables_still_asks(engine, tmp_path):  # noqa: F811
    g, path = wired(engine, tmp_path)
    for other in ({"keep": True}, {"keep": False}, {"type": "file[]"}):
        engine.op_memory("user", "g", [{**MEMORY[1], **other}])
        go(g, path)
        assert go(g, path)["status"] == "done"


def test_a_folded_question_with_a_line_still_asks_once(engine, tmp_path):  # noqa: F811
    g, path = wired(engine, tmp_path)
    engine.op_fold("user", "g", [g.ids["path"]], name="Dane")
    assert go(g, path)["status"] == "done" and said(go(g)) == [path]
