"""Silnik jako osobny proces: narzędzia modelu, okno i zabezpieczenia."""

import importlib.util
import json
import stat

import httpx
import pytest
from fastmcp.exceptions import ToolError

from engine import client


def test_model_builds_runs_fixes_and_continues(macro):
    assert "none yet" in macro("list")
    macro("create", name="Rozdziały", desc="Test", params={"ile": 2})
    assert "result: 7" in macro("do", macro="rozdziały", block="set", args={"value": "7"}, save_as="x")
    macro("add", macro="Rozdziały", block="repeat", args={"times": "{ile}"})
    macro("add", macro="Rozdziały", block="log", args={"text": "{i} {y}"}, inside=2)
    text = macro("run", macro="Rozdziały", params={"ile": 3})
    assert "status: failed" in text and "Fix only step 3" in text and "known: i, ile, x" in text
    macro("change", macro="Rozdziały", step=3, args={"text": "{i} {x}"})
    text = macro("continue", macro="Rozdziały")
    assert "status: done" in text and "  3 7" in text, text
    assert "Rozdziały(ile=2) - Test [done]" in macro("list")


def test_question_goes_through_the_model_to_the_user(macro):
    macro("create", name="q", desc="")
    macro("add", macro="q", block="ask", args={"question": "Ile?"}, save_as="n")
    macro("add", macro="q", block="log", args={"text": "{n}"})
    text = macro("run", macro="q")
    assert "question: Ile?" in text and "ask them" in text
    assert "status: done" in macro("continue", macro="q", answer="5")


def test_model_is_told_when_the_user_moved_steps(macro):
    macro("create", name="t", desc="")
    macro("add", macro="t", block="log", args={"text": "a"})
    client.call("add", by="user", macro="t", step={"block": "log", "args": {"text": "first"}}, before=1)
    with pytest.raises(ToolError, match="the user has just changed(.|\n)*first(.|\n)*a"):
        macro("remove", macro="t", step=1)
    assert "first" in macro("remove", macro="t", step=2)


def test_window_api_needs_token_and_local_host(macro):
    info = client.ensure()
    base = f"http://127.0.0.1:{info['port']}"
    good = {"authorization": f"Bearer {info['token']}"}
    with httpx.Client(trust_env=False) as http:
        assert http.get(f"{base}/api/state").status_code == 401
        assert http.post(f"{base}/api/call", json={"op": "list"}).status_code == 401
        assert http.get(f"{base}/api/state", headers={**good, "host": "evil.example"}).status_code == 403
        state = http.get(f"{base}/api/state", headers=good).json()
        assert {b["name"] for b in state["blocks"]} >= {"repeat", "each", "if", "break", "ask", "wait", "set", "log"}
        bad = http.post(f"{base}/api/call", headers=good, json={"op": "run", "args": {"macro": "nope"}})
        assert bad.status_code == 400 and "no macro" in bad.json()["error"]
        assert http.post(f"{base}/api/call", headers=good, json={"op": "_load"}).status_code == 400
    mode = stat.S_IMODE((client.home() / "engine.json").stat().st_mode)
    assert mode == 0o600


def test_engine_restarts_with_the_same_token_and_macros(macro):
    macro("create", name="zostaje", desc="")
    before = client.ensure()["token"]
    assert client.stop()
    assert "zostaje" in macro("list")
    assert json.loads((client.home() / "engine.json").read_text())["token"] == before


def test_plugin_has_the_current_window():
    """Po zmianie window.js: uv run python dsh-plugin/build.py"""
    folder = client.ROOT / "dsh-plugin"
    spec = importlib.util.spec_from_file_location("plugin_build", folder / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert (folder / "client.js").read_text("utf-8") == build.client()


def test_model_wraps_ready_steps_in_a_loop(macro):
    macro("create", name="w", desc="")
    for text in "abc":
        macro("add", macro="w", block="log", args={"text": text})
    macro("add", macro="w", block="repeat", args={"times": 2}, around=[2, 3])
    text = macro("run", macro="w")
    assert "status: done" in text and [x.strip() for x in text.split("log:")[-1].split()][:5] == list("abcbc"), text


def test_model_sees_open_windows_and_server_instructions(macro, monkeypatch):
    spec = importlib.util.spec_from_file_location("gateway", client.ROOT / "gateway.py")
    gateway = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gateway)
    assert "macro_list" in gateway.mcp.instructions and "source" in gateway.mcp.instructions
    # bez pulpitu lista okien jest pusta, a macro_list dalej działa
    assert "blocks" in macro("list")
