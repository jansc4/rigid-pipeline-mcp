"""
modules/_extension.py — przeglądarka człowieka (Opera, Chrome…) przez wtyczkę z browser-extension/.

Wtyczka sama łączy się z silnikiem i czeka na polecenia. Sekret i port dostaje w pliku
link.json, który silnik zapisuje w jej folderze; strony internetowe nie mogą go odczytać.
Own i OwnPage mają te same metody co Chrome i Page w _chrome.py, więc klocki z browser.py
działają w obu przeglądarkach. Wtyczka nie rusza myszy ani nie włącza trybu debugowania.
"""

import asyncio
import base64
import hashlib
import hmac
import itertools
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from starlette.websockets import WebSocket, WebSocketDisconnect

from modules._chrome import SKIP, Lost

SOURCE = Path(__file__).parent.parent / "browser-extension"
MARK = "own:"               # po tym poznajemy kartę z przeglądarki człowieka
GONE = "the browser with the extension is not connected; open it, the extension connects within half a minute"


def install(home: Path, port: int, usual: bool) -> tuple[str, Path]:
    """Zapisuje wtyczce, jak się połączyć, i zwraca sekret oraz jej folder. Silnik z innym folderem danych ma własną kopię wtyczki."""
    folder = SOURCE
    if not usual:
        folder = home / "browser-extension"
        shutil.copytree(SOURCE, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("link.json"))
    path = folder / "link.json"
    try:
        secret = json.loads(path.read_text())["secret"]
    except (OSError, ValueError, KeyError):
        secret = secrets.token_urlsafe(24)
    fresh = path.with_suffix(".new")
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"port": port, "secret": secret}, f)
    fresh.replace(path)
    return secret, folder


def _proof(secret: str, text: str) -> str:
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()


class Link:
    """Jedno połączenie z wtyczką; nowsze zastępuje starsze."""

    def __init__(self):
        self.secret, self.browser, self.folder = "", None, SOURCE
        self.changed = lambda: None
        self._socket, self._loop = None, None
        self._ids, self._waiting, self._lock = itertools.count(1), {}, threading.Lock()

    async def serve(self, ws: WebSocket) -> None:
        # stronie w przeglądarce nie wolno podać takiego nagłówka, więc odpada, zanim się odezwie
        if not self.secret or not ws.headers.get("origin", "").startswith("chrome-extension://"):
            await ws.close(1008)
            return
        await ws.accept()
        try:
            hello, nonce = await asyncio.wait_for(ws.receive_json(), 10), secrets.token_hex(16)
            version = json.loads((SOURCE / "manifest.json").read_text("utf-8"))["version"]
            await ws.send_json({"proof": _proof(self.secret, f"engine {hello['nonce']}"), "nonce": nonce, "version": version})
            answer = await asyncio.wait_for(ws.receive_json(), 10)
            if not hmac.compare_digest(str(answer.get("proof")), _proof(self.secret, f"extension {nonce}")):
                await ws.close(1008)
                return
            self._socket, self._loop, self.browser = ws, asyncio.get_running_loop(), str(answer.get("browser"))[:20]
            self.changed()
            while True:
                said = await ws.receive_json()
                with self._lock:
                    slot = self._waiting.pop(said.get("id"), None)
                if slot:
                    slot[1].update(said)
                    slot[0].set()
        except (WebSocketDisconnect, TimeoutError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            pass
        finally:
            if self._socket is ws:
                self._socket = self.browser = None
                with self._lock:
                    waiting, self._waiting = self._waiting, {}
                for ready, answer in waiting.values():
                    answer["error"] = GONE
                    ready.set()
                self.changed()

    def call(self, op: str, seconds: float = 15, check=lambda: None, **what):
        ws, loop, number = self._socket, self._loop, next(self._ids)
        if ws is None:
            raise ValueError(GONE)
        ready, answer = threading.Event(), {}
        with self._lock:
            self._waiting[number] = (ready, answer)
        try:
            asyncio.run_coroutine_threadsafe(ws.send_json({"id": number, "op": op, **what}), loop).result(5)
            end = time.monotonic() + seconds
            while not ready.wait(0.1):
                check()
                if time.monotonic() > end:
                    raise ValueError("the page does not answer; maybe it shows a question that the user has to close")
        except (TimeoutError, RuntimeError):
            raise ValueError(GONE) from None
        finally:
            with self._lock:
                self._waiting.pop(number, None)
        if problem := answer.get("error"):
            raise _error(problem)
        return answer.get("result")


class Failed(Lost):
    """Zamiast strony widać komunikat przeglądarki o błędzie."""


def _error(text: str) -> ValueError:
    if "No tab with id" in text:
        return ValueError("the tab this macro worked in was closed")
    if "error page" in text:
        return Failed("the browser can't open this page")
    if any(t in text for t in ("Frame with ID", "frame was removed", "was removed", "page changed", "Extension context")):
        return Lost("the page is loading again")
    if any(t in text for t in ("Cannot access", "cannot be scripted", "must request permission", "chrome://", "manifest")):
        return ValueError("the extension has no access to this page; allow it in the browser's extension settings, or open an ordinary web page")
    return ValueError(text if text == GONE else f"the browser refused: {text[:300]}")


LINK = Link()


PICK = 60               # tyle sekund strona czeka, aż człowiek wskaże element


def pick(which: str) -> dict | None:
    """Człowiek klika element na stronie, a klik nic na niej nie robi. which: click (przycisk, pole) albo read (tekst, obraz). None: zrezygnował."""
    try:
        found = LINK.call("pick", PICK + 5, which=which, limit=PICK)
    except Lost:
        return None
    return found and {"element": re.sub(r"[{}]", r"\g<0>\g<0>", found["spec"]), "label": found["label"]}


def matches(window: dict | None) -> bool:
    """Czy to okno należy do przeglądarki z wtyczką."""
    return bool(LINK.browser and window) and LINK.browser in (window.get("app") or window.get("title") or "").casefold()


class Own:
    def __init__(self, ctx):
        self.ctx = ctx

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def call(self, op: str, seconds: float = 15, **what):
        return LINK.call(op, seconds, self.ctx.check_stop, **what)

    def tabs(self) -> list[dict]:
        found = [t for t in self.call("tabs") if t["url"] and not t["url"].startswith((*SKIP, "opera://", "edge://", "vivaldi://", "about:"))]
        return [{**t, "id": f"{MARK}{t['id']}", "opener": t["opener"] and f"{MARK}{t['opener']}"} for t in sorted(found, key=lambda t: (t["window"], t["index"]))]

    def front(self) -> "OwnPage | None":
        tab = self.call("front", title=(self.ctx.shared.get("window") or {}).get("title", ""))
        return OwnPage(self, tab["id"]) if tab else None

    def page(self, tab: str) -> "OwnPage":
        number = int(tab.removeprefix(MARK))
        self.call("tab", tab=number)
        return OwnPage(self, number)

    def open(self, url: str, page: "OwnPage | None", seconds: float, active: bool = True) -> "OwnPage":
        opened = OwnPage(self, self.call("open", url=url, tab=page and page.number, active=active)["id"])
        self.ctx.sleep(0.3)                 # zanim zniknie poprzednia strona
        return opened

    def beside(self, page: "OwnPage", to: str) -> "OwnPage":
        tabs = self.tabs()
        here = next((t for t in tabs if t["id"] == page.id), None) or self.call("tab", tab=page.number)
        row = [t for t in tabs if t["window"] == here["window"]]
        found = [t for t in row if t["index"] > here["index"]][:1] if to == "next" else [t for t in row if t["index"] < here["index"]][-1:]
        if not found:
            raise ValueError(f"there is no {to} tab in this window")
        return self.page(found[0]["id"])


class OwnPage:
    def __init__(self, browser: Own, number: int):
        self.chrome, self.ctx, self.number, self.id = browser, browser.ctx, number, f"{MARK}{number}"

    def _call(self, op: str, seconds: float = 15, **what):
        return self.chrome.call(op, seconds, tab=self.number, **what)

    def find(self, **job) -> dict:
        out = self._call("find", job=job)
        if out is None:
            raise Lost("the page is loading again")
        if out["state"] == "own":
            raise ValueError("this page shows the macro window; a macro can't work in it, so start with open_page or go_to_tab")
        return out

    def title(self) -> str:
        return self._call("state")["title"]

    def url(self) -> str:
        return self._call("state")["url"]

    def text(self) -> str:
        return self._call("text")

    def front(self) -> None:
        """Wtyczka klika także w karcie w tle, więc niczego nie trzeba przełączać."""

    def show(self) -> None:
        self._call("activate")

    def loaded(self, seconds: float) -> None:
        started = time.monotonic()
        while (waited := time.monotonic() - started) < seconds:
            try:
                loading = self._call("tab")["loading"]
                if self._call("state")["ready"] != "loading" and (not loading or waited > 5):
                    return
            except Failed as e:
                if not self._call("tab")["loading"]:
                    raise ValueError(f"{e}: {self._call('tab')['url'][:200]}") from None
            except Lost:
                pass
            self.ctx.progress(f"strona się ładuje {waited:.0f} s")
            self.ctx.sleep(0.15)
        raise ValueError(f"the page did not load within {seconds:g} s")

    def click(self, x: float, y: float) -> None:
        self._call("press", x=x, y=y)

    def insert(self, text: str) -> None:
        self._call("insert", 60, text=text)

    def enter(self) -> None:
        self._call("insert", enter=True)

    def key(self, **key) -> None:
        self._call("key", key=key)

    def scroll(self, to: str) -> dict:
        """Przewija i mówi, ile strona ma teraz wysokości; to=element: do tego, który ostatnio znalazło find."""
        return self._call("scroll", to=to) or {}

    def move(self, where: str) -> bool:
        """Wstecz, dalej albo odśwież. False: nic się nie zmieniło, bo nie ma dokąd iść."""
        mark, url = secrets.token_hex(4), self.url()
        self._call("move", where=where, mark=mark)
        for _ in range(0 if where == "reload" else 20):
            self.ctx.sleep(0.15)
            try:
                now = self._call("mark")
            except Lost:
                return True
            if not now or now["mark"] != mark or now["url"] != url:
                return True
        return where == "reload"

    def selected(self) -> str:
        return self._call("selected") or ""

    def close(self) -> None:
        if sum(t["window"] == self._call("tab")["window"] for t in self.chrome.call("tabs")) < 2:
            raise ValueError("this is the only tab in its window, so it stays open")
        self._call("close")

    def original(self, url: str) -> bytes:
        return base64.b64decode(self._call("picture", 60, url=url) or "")

    def crop(self, found: dict) -> bytes:
        """Zrzut widocznej karty przycięty do elementu."""
        import cv2
        import numpy as np
        self.show()
        self.ctx.sleep(0.3)
        shot = cv2.imdecode(np.frombuffer(base64.b64decode(self._call("shot")), np.uint8), cv2.IMREAD_COLOR)
        scale = found.get("dpr") or 1
        x, y, w, h = (round(found[k] * scale) for k in "xywh")
        piece = shot[max(0, y):y + h, max(0, x):x + w]
        if not piece.size:
            raise ValueError("the picture is outside the window")
        return cv2.imencode(".png", piece)[1].tobytes()
