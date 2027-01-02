"""
engine/server.py — silnik jako osobny proces z małym API na 127.0.0.1.

Okno w przeglądarce, wtyczka do harnessa i narzędzia MCP to trzej klienci
tego samego API, więc wszyscy widzą te same makra i to samo uruchomienie.

Dostęp wymaga tokenu z pliku engine.json (tylko dla właściciela konta).
Bez tego dowolna strona otwarta w przeglądarce mogłaby uruchamiać makra.
"""

import asyncio
import atexit
import fcntl
import hmac
import json
import os
import secrets
import socket
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles

from engine.blocks import Context
from engine import desktop, flow
from engine.core import Engine, home
from engine.macros import MacroError, write_json
from engine.ports import is_graph
from engine.starts import autostart, set_autostart
from modules import _extension
from modules._desk import own_page

PORT = 8717
WEB = Path(__file__).parent / "web"
OPS = ("graph", "link", "unlink", "place", "memory", "forget", "duplicate", "fold", "group", "ungroup", "collapse", "create", "edit", "delete", "add", "change", "remove", "move", "wrap", "undo", "accept", "reject",
       "run", "resume", "allow", "live", "stop", "reset", "start", "ahead")
BY_USER = ("add", "change", "edit", "move", "remove", "undo", "reject")         # po tych zmianach człowieka klocek „Start” zostaje włączony
BY_NUMBER = ("add", "change", "remove", "move", "wrap")
MAX_WAIT = 300


def stamp() -> str:
    """Zmienia się po aktualizacji kodu; klient wie wtedy, że trzeba uruchomić silnik od nowa."""
    root = Path(__file__).parent.parent
    files = [*(root / "engine").glob("*.py"), *(root / "modules").glob("*.py")]
    return str(max(f.stat().st_mtime_ns for f in files)) + f"-{len(files)}"


class App:
    def __init__(self, engine: Engine, token: str):
        self.engine, self.token, self.stamp = engine, token, stamp()
        self.again = False
        self.server: uvicorn.Server | None = None

    def asgi(self) -> Starlette:
        guard = self.guard
        return Starlette(routes=[
            Route("/api/ping", guard(self.ping)),
            Route("/api/state", guard(self.state)),
            Route("/api/image", guard(self.image)),
            Route("/api/call", guard(self.call), methods=["POST"]),
            Route("/api/restart", guard(self.restart), methods=["POST"]),
            Route("/api/shutdown", guard(self.shutdown), methods=["POST"]),
            WebSocketRoute("/extension", self.extension),
            Mount("/", StaticFiles(directory=WEB, html=True)),
        ])

    def guard(self, handler):
        async def checked(request: Request):
            # nazwa hosta inna niż lokalna = obca strona podszywająca się przez DNS
            if (request.url.hostname or "") not in ("127.0.0.1", "localhost"):
                return JSONResponse({"error": "wrong host"}, 403)
            given = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(given.encode(), self.token.encode()):
                return JSONResponse({"error": "wrong or missing token"}, 401)
            return await handler(request)
        return checked

    async def extension(self, ws):
        """Wtyczka w przeglądarce człowieka; sama pilnuje, kto dzwoni."""
        if (ws.url.hostname or "") in ("127.0.0.1", "localhost"):
            await _extension.LINK.serve(ws)
        else:
            await ws.close(1008)

    async def ping(self, request: Request):
        busy = any(r["status"] == "running" for r in list(self.engine.runs.values())) or bool(self.engine.live)
        return JSONResponse({"stamp": self.stamp, "busy": busy, "holds": self.engine.holds(), "pid": os.getpid()})

    async def state(self, request: Request):
        """Stan dla okna. Z since=rev czeka do 20 s na nowszą zmianę."""
        since, end = request.query_params.get("since"), time.monotonic() + 20
        own_page(request.query_params.get("title", ""))
        while since == str(self.engine.rev) and time.monotonic() < end:
            if await request.is_disconnected() or (self.server and self.server.should_exit):
                break
            await asyncio.sleep(0.1)
        return JSONResponse(await run_in_threadpool(self._state, request.query_params.get("macro")))

    def _state(self, macro: str | None) -> dict:
        e = self.engine
        with e.lock:
            chosen = e.macros.get(macro or "")
            return {"rev": e.rev, "macros": [e.brief(x) for x in sorted(e.macros.values(), key=lambda x: x["name"].casefold())],
                    "macro": e.view(chosen) if chosen else None, "text": self._steps_text(chosen),
                    "blocks": [b.view() for b in e.blocks.values() if chosen and is_graph(chosen) or not b.graph_only], "best": flow.BEST,
                    "autostart": autostart(), "shelf": e.shelf() if chosen and is_graph(chosen) else [],
                    "extension": {"browser": _extension.LINK.browser, "folder": str(_extension.LINK.folder)}}

    def _steps_text(self, macro: dict | None) -> str | None:
        """To, co zobaczyłby model; bez oznaczania, że je zobaczył."""
        if not macro:
            return None
        saw = self.engine.model_saw.get(macro["id"])
        view = as_text(self.engine.text(macro))
        if saw is None:
            self.engine.model_saw.pop(macro["id"], None)
        else:
            self.engine.model_saw[macro["id"]] = saw
        return view

    async def image(self, request: Request):
        run = self.engine.runs.get(request.query_params.get("macro", ""), {})
        query = request.query_params
        if "seen" in query:
            picture = self.engine.seen_picture(query.get("macro", ""), query.get("step", ""), query["seen"])
            return Response(picture, media_type="image/jpeg") if picture else JSONResponse({"error": "no image"}, 404)
        if "shot" in query or "anchor" in query:
            from modules._desk import anchor_file, with_found
            home = str(self.engine.folder)
            try:
                return FileResponse(with_found(home, query["shot"]) if "shot" in query else anchor_file(home, query["anchor"]))
            except ValueError as e:
                return JSONResponse({"error": str(e)}, 404)
        if "example" in query:
            from modules._layout import example_file
            try:
                return FileResponse(example_file(str(self.engine.folder), query.get("layouts", ""), query["example"]))
            except ValueError as e:
                return JSONResponse({"error": str(e)}, 404)
        path = run.get("steps", {}).get(request.query_params.get("step", ""), {}).get("image")
        if not path or not Path(path).is_file():
            return JSONResponse({"error": "no image"}, 404)
        return FileResponse(path)

    async def call(self, request: Request):
        try:
            body = await request.json()
            result = await run_in_threadpool(self._call, body)
        except MacroError as e:
            return JSONResponse({"error": str(e)}, 400)
        except (TypeError, ValueError, AttributeError) as e:
            return JSONResponse({"error": f"bad request: {e}"}, 400)
        return JSONResponse(result)

    def _call(self, body: dict) -> dict:
        op, args, by = body.get("op"), dict(body.get("args") or {}), body.get("by", "user")
        if by not in ("user", "model"):
            raise MacroError("by must be user or model")
        e = self.engine
        wait = min(float(args.pop("wait_seconds", 0) or 0), MAX_WAIT)
        extra = {}
        if op == "blocks":
            return {"blocks": [b.view() for b in e.blocks.values() if not b.graph_only]}
        if op == "folders":
            return folders(str(args.get("path") or ""), bool(args.get("files")))
        if op == "try":
            try:
                return e.try_step(args.get("macro"), args.get("step"))
            except Exception as problem:
                raise MacroError(str(problem) or type(problem).__name__) from None
        if op == "schema":
            from modules.db import schema
            try:
                return {**schema(Context(settings=e.settings()), args.get("db") or ""), "default": e.settings()["db"]}
            except ValueError as problem:
                raise MacroError(str(problem)) from None
        if op == "targets":
            with e.lock:
                return {"targets": e.op_targets(by, **args)}
        if op == "default_db":
            if by != "user":
                raise MacroError("only the user can change the default database, in the window")
            e.set_default_db(str(args.get("db") or ""))
            return {"rev": e.rev}
        if op == "default_llm":
            if by != "user":
                raise MacroError("only the user can change the default model server, in the window")
            e.set_default_llm(str(args.get("url") or "").strip())
            return {"rev": e.rev}
        if op == "pick":
            if by != "user":
                raise MacroError("only the user can point at an element")
            try:
                return {"picked": _extension.pick("read" if args.get("which") == "read" else "click")}
            except ValueError as problem:
                raise MacroError(str(problem)) from None
        if op == "titles":
            from modules import _desk as desk
            try:
                return {"titles": [w["title"] for w in desk.windows()][:40]}
            except (ValueError, RuntimeError, OSError) as problem:
                raise MacroError(str(problem)) from None
        if op in ("windows", "look"):
            if by != "user":
                raise MacroError("use macro_do with the window block instead")
            try:
                return self._windows() if op == "windows" else {"shot": e.look(args.get("macro"), args.get("step"), str(args.get("back") or ""))}
            except (ValueError, RuntimeError) as problem:
                raise MacroError(str(problem)) from None
        if op == "here":
            if by != "user":
                raise MacroError("only the user can record")
            try:
                return {"shot": e.record_here(**args)}
            except (ValueError, RuntimeError) as problem:
                raise MacroError(str(problem)) from None
        if op == "network":
            from modules._net import manage
            if by != "user":
                raise MacroError("only the user can manage a network, in the window")
            try:
                return manage(str(e.folder), str(args.get("name") or ""), str(args.get("do") or ""))
            except ValueError as problem:
                raise MacroError(str(problem)) from None
        if op == "layouts":
            if by != "user":
                raise MacroError("only the user can manage the examples of layouts, in the window")
            return self._layouts(**{k: str(args.get(k) or "") for k in ("name", "do", "layout", "example", "shot")})
        if op == "autostart":
            if by != "user":
                raise MacroError("only the user can change this, in the window")
            set_autostart(bool(args.get("on")))
            e._touch()
            return {"rev": e.rev}
        if op == "shelf":
            if by != "user":
                raise MacroError("only the user can change the shelf, in the window")
            return {"id": e.shelf_do(**args), "rev": e.rev}
        if op == "models":
            from modules.llm import connect
            try:
                server = connect(Context(settings=e.settings()), args.get("url") or "", 10)
                return {"models": server.models(), "url": server.url, "default": e.settings().get("llm") or ""}
            except ValueError as problem:
                raise MacroError(str(problem)) from None
        if op == "chapters":
            return chapters(str(args.get("path") or ""))
        if op == "list":
            with e.lock:
                return {"macros": [e.brief(x) for x in e.macros.values()]}
        if op == "do":
            if by == "model":
                e.check_fresh(args.get("macro"))
            back = str(args.pop("back", "") or "")
            done = e.do(by, **args)
            if back and done.get("shot"):
                e.back_to(back)
            macro = done.pop("macro")
            extra = {"did": done}
        elif op == "show":
            macro = e._macro(args.get("macro"))
        elif op in OPS:
            with e.lock:
                if by == "model" and op in BY_NUMBER:
                    e.check_fresh(args.get("macro"))
                chosen = e._macro(args.get("macro")) if by == "user" and op in BY_USER else None
                before = chosen and e.starts.before(chosen)
                macro = getattr(e, f"op_{op}")(by, **args)
                if chosen:
                    e.starts.follow(macro, before)
        else:
            raise MacroError(f"unknown operation {op!r}")
        if macro is None:
            return {"rev": e.rev}
        if wait:
            macro = e.wait(macro["id"], wait, asked=op == "show")
        with e.lock:
            if by == "model" and op in ("run", "resume", "show"):
                e.last_shot = (e.runs.get(macro["id"]) or {}).get("shot") or e.last_shot
            return {"rev": e.rev, "id": macro["id"], **extra,
                    **({"text": e.text(macro)} if by == "model" else {"macro": e.view(macro)})}

    def _layouts(self, name: str, do: str, layout: str, example: str, shot: str) -> dict:
        from modules import _desk, _layout, _picture
        home = str(self.engine.folder)
        try:
            return _layout.manage(home, name, do, layout, example, _picture.load(str(_desk.shot_file(home, shot))) if do == "add" else None)
        except ValueError as problem:
            raise MacroError(str(problem)) from None

    @staticmethod
    def _windows() -> dict:
        from modules._desk import windows
        return {"windows": [{"id": w["id"], "title": w["title"], "app": w["app"]} for w in windows()]}

    async def restart(self, request: Request):
        """Nowszy kod w tym samym procesie, z tym, co ma przetrwać do wyłączenia silnika."""
        self.again = self.server.should_exit = True
        return JSONResponse({"ok": True})

    async def shutdown(self, request: Request):
        self.server.should_exit = True
        return JSONResponse({"ok": True})


def folders(path: str, files: bool = False) -> dict:
    """Podfoldery (i pliki) do wyboru w oknie. Bez ukrytych; zły adres prowadzi do katalogu domowego."""
    here = Path(path).expanduser() if path else Path.home()
    if here.is_file():
        here = here.parent
    here = here.resolve() if here.is_absolute() and here.is_dir() else Path.home()
    try:
        shown = sorted((p for p in here.iterdir() if not p.name.startswith(".")), key=lambda p: p.name.casefold())
    except PermissionError:
        raise MacroError(f"no access to {here}") from None
    return {"path": str(here), "parent": str(here.parent) if here.parent != here else None, "folders": [p.name for p in shown if p.is_dir()],
            "files": [p.name for p in shown if p.is_file()] if files else []}


def chapters(path: str) -> dict:
    """Rozdziały epuba do zaznaczenia w oknie."""
    from modules._documents import epub_chapters, open_epub
    source = Path(path).expanduser()
    if source.suffix.lower() != ".epub" or not source.is_file():
        raise MacroError("choose an epub file first")
    try:
        found = epub_chapters(Context(), open_epub(source))
    except Exception as e:
        raise MacroError(f"could not read {source.name}: {e}") from None
    return {"chapters": [{"title": title, "chars": len(text)} for title, text in found]}


def as_text(view: dict) -> str:
    """Widok makra jako zwykły tekst: tyle czyta model."""
    lines = [f"macro: {view['macro']}"]
    if view.get("desc"):
        lines.append(f"desc: {view['desc']}")
    if view.get("params"):
        lines.append("params: " + json.dumps(view["params"], ensure_ascii=False))
    lines += ["steps:", view["steps"]]
    if view.get("problems"):
        lines += ["fix before running:", *(f"  {p}" for p in view["problems"])]
    for key in ("start", "permissions", "status", "error", "question", "goal", "progress"):
        if view.get(key):
            lines.append(f"{key}: {view[key]}")
    if view.get("saved"):
        lines.append("saved: " + json.dumps(view["saved"], ensure_ascii=False, default=str))
    if view.get("log"):
        lines += ["log:", *(f"  {line}" for line in view["log"])]
    if view.get("next"):
        lines.append(f"next: {view['next']}")
    return "\n".join(lines)


def _listen() -> socket.socket:
    wanted = int(os.environ.get("RIGID_ENGINE_PORT", PORT))
    for port in (wanted, 0):        # zajęty port: weź dowolny wolny
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return sock
        except OSError:
            sock.close()
    raise OSError("no free port on 127.0.0.1")


def serve() -> None:
    folder = home()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = open(folder / "engine.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return                      # silnik już działa
    info = folder / "engine.json"
    try:
        token = json.loads(info.read_text())["token"]   # stały, żeby zakładka z oknem działała dalej
    except (OSError, ValueError, KeyError):
        token = secrets.token_urlsafe(24)
    desktop.join()
    app = App(Engine(folder), token)
    app.engine.take_over()
    sock = _listen()
    write_json(info, {"port": sock.getsockname()[1], "token": token, "pid": os.getpid()})
    _extension.LINK.secret, _extension.LINK.folder = _extension.install(folder, sock.getsockname()[1], usual="RIGID_ENGINE_HOME" not in os.environ)
    _extension.LINK.changed = app.engine._touch
    app.server = uvicorn.Server(uvicorn.Config(app.asgi(), log_level="warning", timeout_graceful_shutdown=2, ws_max_size=128 * 2**20))
    app.engine.starts.begin()
    app.server.run(sockets=[sock])
    if app.again:
        atexit._run_exitfuncs()
        app.engine.become_newer()
