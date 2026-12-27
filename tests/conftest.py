import asyncio

import pytest
from fastmcp import Client

from gateway import mcp


@pytest.fixture
def call():
    """Woła narzędzie przez protokół MCP na zmontowanym gatewayu (in-memory)."""
    def _call(name: str, **args):
        async def go():
            async with Client(mcp) as client:
                return (await client.call_tool(name, args)).structured_content
        return asyncio.run(go())
    return _call


@pytest.fixture(autouse=True)
def state_home(monkeypatch, tmp_path_factory):
    """Stan uruchomień w katalogu tymczasowym, nie w domowym."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("state")))


@pytest.fixture
def pipeline(call):
    """Wynik całego uruchomienia: lista kroków z pełnymi wynikami."""
    def _pipeline(*steps):
        view = call("run_pipeline", steps=list(steps))
        assert "steps" in view, view
        return [{"output": None, **s, "ok": s["status"] == "done"} for s in view["steps"]]
    return _pipeline
