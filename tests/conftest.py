import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


@pytest.fixture
def macro(monkeypatch, tmp_path):
    """Narzędzia macro_* na prawdziwym, osobnym procesie silnika. Zwraca tekst."""
    from engine import client
    monkeypatch.setenv("RIGID_ENGINE_HOME", str(tmp_path / "engine"))
    monkeypatch.setenv("RIGID_ENGINE_PORT", "0")

    def _macro(tool: str, /, **args):
        async def go():
            async with Client(mcp) as c:
                return (await c.call_tool(f"macro_{tool}", args)).content
        content = asyncio.run(go())
        return content[0].text
    yield _macro
    client.stop()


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


class Studio:
    def __init__(self):
        self.answers, self.asked, self.native, self.delay = [], [], True, 0
        self.other = {"id": "only"}
        self.models = [
            {"type": "embedding", "key": "embed", "loaded_instances": [{"id": "embed"}]},
            {"type": "llm", "key": "big", "display_name": "Big", "loaded_instances": []},
            {"type": "llm", "key": "small", "display_name": "Small", "loaded_instances": [{"id": "small:2"}],
             "capabilities": {"reasoning": {"allowed_options": ["off", "on"], "default": "on"}}}]


@pytest.fixture
def studio():
    s = Studio()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, data, status=200):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/v1/models" and s.native:
                self.reply({"models": s.models})
            elif self.path == "/v1/models":
                self.reply({"data": [s.other]})
            else:
                self.reply({"error": "no"}, 404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            s.asked.append(body)
            time.sleep(s.delay)
            said = s.answers.pop(0) if s.answers else "ok"
            try:
                if self.path == "/api/v1/chat":
                    self.reply({"output": [{"type": "reasoning", "content": "hmm"}, {"type": "message", "content": said}]})
                else:
                    self.reply({"choices": [{"message": {"content": f"<think>hmm</think>{said}"}}]})
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s.url = f"http://127.0.0.1:{server.server_port}"
    yield s
    server.shutdown()
    server.server_close()
