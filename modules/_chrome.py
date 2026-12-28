"""
modules/_chrome.py — połączenie z Chrome przez jego port debugowania (CDP).

To ta sama przeglądarka, którą steruje agent w DeepSeek Harness: osobny profil
z zalogowanymi kontami i port 9222 tylko na tym komputerze. Chrome przyjmuje
kilka połączeń naraz, a makro trzyma się swojej karty po jej id, więc agent
może w tym czasie patrzeć na inną kartę.
"""

import base64
import itertools
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

SCRIPT, TEXT = (Path(__file__).with_name(name) for name in ("_page.js", "_text.js"))
EXTRA_ARGS: list[str] = []          # testy dokładają tu --headless=new
SKIP = ("chrome://", "chrome-untrusted://", "devtools://", "chrome-extension://", "chrome-search://")


def port() -> int:
    return int(os.environ.get("DSH_CHROME_PORT") or 9222)


def _get(what: str):
    try:
        with httpx.Client(trust_env=False, timeout=2) as c:
            return c.get(f"http://127.0.0.1:{port()}/json/{what}").raise_for_status().json()
    except (httpx.HTTPError, ValueError):
        return None


def start(ctx) -> dict:
    """Uruchamia Chrome tak samo jak start-chrome.sh z harnessa, więc agent dołączy do tej samej przeglądarki."""
    names = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
    program = os.environ.get("DSH_CHROME_BIN") or next(filter(None, map(shutil.which, names)), None)
    if not program:
        raise ValueError("Chrome is not running and no Chrome or Chromium is installed")
    profile = Path(os.environ.get("DSH_CHROME_PROFILE") or Path.home() / "chrome-profiles/dsh")
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus",
           "XDG_RUNTIME_DIR": runtime, **os.environ}
    if "XAUTHORITY" not in env and (found := sorted(Path(runtime).glob("xauth_*"))):
        env["XAUTHORITY"] = str(found[0])
    command = [program, f"--remote-debugging-port={port()}", f"--user-data-dir={profile}", "--no-first-run",
               "--no-default-browser-check", *EXTRA_ARGS]
    if not EXTRA_ARGS and shutil.which("systemd-run"):      # chromium ze snapa nie rusza poza sesją użytkownika
        command = ["systemd-run", "--user", "--collect", "--quiet", f"--unit=dsh-chrome-{int(time.time())}", "--", *command]
    ctx.progress("uruchamiam Chrome")
    subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    for _ in range(60):
        ctx.sleep(0.5)
        if version := _get("version"):
            return version
    raise ValueError(f"Chrome did not open its port {port()} within 30 s; if it is open without the port, close it and try again")


def running() -> bool:
    return _get("version") is not None


class Lost(ValueError):
    """Strona właśnie się przeładowuje: spróbuj jeszcze raz."""


class Chrome:
    def __init__(self, ctx, launch: bool = True):
        version = _get("version") or (start(ctx) if launch else None)
        if version is None:
            raise ValueError(f"Chrome is not running with its port {port()} open")
        self.ctx, self._ids = ctx, itertools.count(1)
        try:
            self._link = connect(version["webSocketDebuggerUrl"], proxy=None, max_size=None, open_timeout=5, close_timeout=1)
            self._ws = self._link.__enter__()
        except (OSError, WebSocketException) as e:
            raise ValueError(f"can't connect to Chrome: {e}") from None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._link.__exit__(None, None, None)

    def send(self, method: str, session: str | None = None, **params) -> int:
        number = next(self._ids)
        self._ws.send(json.dumps({"id": number, "method": method, "params": params, **({"sessionId": session} if session else {})}))
        return number

    def call(self, method: str, session: str | None = None, seconds: float = 15, **params) -> dict:
        try:
            number, end = self.send(method, session, **params), time.monotonic() + seconds
            while True:
                self.ctx.check_stop()
                try:
                    message = json.loads(self._ws.recv(timeout=0.2))
                except TimeoutError:
                    if time.monotonic() > end:
                        raise ValueError("the page does not answer; maybe it shows a question that the user has to close") from None
                    continue
                if message.get("method") == "Page.javascriptDialogOpening" and message.get("sessionId") == session:
                    raise ValueError(f"the page asks a question, only the user can answer it: {message['params']['message'][:200]}")
                if message.get("id") == number:
                    break
        except WebSocketException:
            raise ValueError("Chrome was closed during this step") from None
        if error := message.get("error"):
            text = error.get("message", "")
            if any(t in text for t in ("context", "navigated", "Inspected target")):
                raise Lost("the page is loading again")
            raise ValueError(f"Chrome refused {method}: {text}")
        return message["result"]

    def tabs(self) -> list[dict]:
        """Karty ze stronami. Chrome nie mówi, w jakiej kolejności leżą na pasku."""
        found = self.call("Target.getTargets")["targetInfos"]
        return [{"id": t["targetId"], "title": t["title"], "url": t["url"], "opener": t.get("openerId")}
                for t in found if t["type"] == "page" and not t["url"].startswith(SKIP)]

    def window(self, tab: str) -> int:
        return self.call("Browser.getWindowForTarget", targetId=tab)["windowId"]

    def front(self, window: int | None = None) -> "Page | None":
        """Karta, którą widać (w tym oknie). Agent potrafi udawać na karcie w tle, że ją widać, więc sam
        visibilityState nie wystarcza: Chrome podaje /json/list od karty używanej ostatnio i wygrywa pierwsza."""
        for t in _get("list") or []:
            if t["type"] == "page" and (window is None or self.window(t["id"]) == window):
                page = self.page(t["id"])
                if page.js("document.visibilityState") == "visible":
                    return page
        return None

    def beside(self, page: "Page", to: str) -> "Page":
        """Chrome nie podaje kolejności kart, więc przełącza je tak jak człowiek: Ctrl+PageDown, ale wysłane prosto do karty."""
        window, start = self.window(page.id), page.id
        page.front()
        pages = {t["id"] for t in self.tabs()}
        for _ in range(20):             # po drodze mogą być karty bez strony, np. nowa karta
            page.key(*(("PageDown", 34) if to == "next" else ("PageUp", 33)), modifiers=2)
            for _ in range(20):
                self.ctx.sleep(0.1)
                if (shown := self.front(window)) and shown.id != page.id:
                    break
            else:
                break
            if shown.id in pages or shown.id == start:
                break
            page = shown
        if not shown or shown.id == start or shown.id not in pages:
            raise ValueError(f"there is no {to} tab in this window")
        return shown

    def open(self, url: str, page: "Page | None", seconds: float) -> "Page":
        page = page or self.page(self.call("Target.createTarget", url="about:blank")["targetId"])
        if problem := page.call("Page.navigate", seconds, url=url).get("errorText"):
            raise ValueError(f"can't open {url}: {problem}")
        return page

    def page(self, tab: str) -> "Page":
        try:
            session = self.call("Target.attachToTarget", targetId=tab, flatten=True)["sessionId"]
        except ValueError as e:
            if "No target" in str(e):
                raise ValueError("the tab this macro worked in was closed") from None
            raise
        return Page(self, tab, session)


class Page:
    def __init__(self, chrome: Chrome, tab: str, session: str):
        self.chrome, self.ctx, self.id, self.session = chrome, chrome.ctx, tab, session
        self.call("Page.enable")

    def call(self, method: str, seconds: float = 15, **params) -> dict:
        return self.chrome.call(method, self.session, seconds, **params)

    def js(self, code: str, wait: bool = False, seconds: float = 15):
        out = self.call("Runtime.evaluate", seconds, expression=code, returnByValue=True, awaitPromise=wait, userGesture=True)
        if problem := out.get("exceptionDetails"):
            raise ValueError(f"the page failed: {problem.get('exception', {}).get('description', problem['text'])[:300]}")
        return out["result"].get("value")

    def find(self, **job) -> dict:
        out = self.js(f"({SCRIPT.read_text('utf-8')}\n)({json.dumps(job)})")
        if out["state"] == "own":
            raise ValueError("this page shows the macro window; a macro can't work in it, so start with open_page or go_to_tab")
        return out

    def front(self) -> None:
        """Karta w tle nie przyjmuje kliknięć, więc wysuwa ją w przeglądarce."""
        window = self.chrome.window(self.id)
        shown = self.chrome.front(window)
        # Karta agenta w tle bywa „nowsza” od naszej, choć naszą już widać; przejście tam i z powrotem to prostuje.
        for back in (None, shown and shown.id):
            if shown and shown.id == self.id:
                break
            if back:
                self.chrome.call("Target.activateTarget", targetId=back)
            self.chrome.call("Target.activateTarget", targetId=self.id)
            for _ in range(8):
                self.ctx.sleep(0.1)
                if (shown := self.chrome.front(window)) and shown.id == self.id:
                    break
        if not shown or shown.id != self.id:
            raise ValueError("Chrome did not bring the tab to the front; is its window minimized?")
        # pola działają, choć okno Chrome nie jest na wierzchu; dopiero tu, bo potem karta zawsze wygląda na widoczną
        self.call("Emulation.setFocusEmulationEnabled", enabled=True)

    show = front

    def title(self) -> str:
        return self.js("document.title")

    def url(self) -> str:
        return self.js("location.href")

    def text(self) -> str:
        return self.js(f"({TEXT.read_text('utf-8')}\n)()")

    def insert(self, text: str) -> None:
        if text:
            self.call("Input.insertText", 60, text=text)
        else:
            self.key("Delete", 46)

    def enter(self) -> None:
        self.key("Enter", 13, text="\r")

    def original(self, url: str) -> bytes:
        """Z pamięci przeglądarki albo pobrany jeszcze raz przez stronę."""
        try:
            frame = self.call("Page.getFrameTree")["frameTree"]["frame"]["id"]
            out = self.call("Page.getResourceContent", 30, frameId=frame, url=url)
            data = base64.b64decode(out["content"]) if out["base64Encoded"] else out["content"].encode()
            if data:
                return data
        except Lost:
            raise
        except ValueError:
            pass
        return base64.b64decode(self.js(f"""fetch({json.dumps(url)}).then((r) => r.ok ? r.blob() : Promise.reject(new Error(r.status))).then((b) => new Promise((done) => {{
            const r = new FileReader(); r.onload = () => done(r.result.split(',')[1]); r.readAsDataURL(b); }}))""", wait=True, seconds=30) or "")

    def crop(self, found: dict) -> bytes:
        self.front()
        clip = {"x": found["x"] + found["sx"], "y": found["y"] + found["sy"], "width": found["w"], "height": found["h"], "scale": 1}
        self.ctx.sleep(0.2)
        return base64.b64decode(self.call("Page.captureScreenshot", format="png", clip=clip, captureBeyondViewport=True)["data"])

    def loaded(self, seconds: float) -> None:
        """Czeka na całą stronę; po 5 s wystarczy sama treść, bo reklamy potrafią ładować się bez końca."""
        started = time.monotonic()
        while (waited := time.monotonic() - started) < seconds:
            try:
                state = self.js("document.readyState")
                if state == "complete" or state == "interactive" and waited > 5:
                    return
            except Lost:
                pass
            self.ctx.progress(f"strona się ładuje {waited:.0f} s")
            self.ctx.sleep(0.15)
        raise ValueError(f"the page did not load within {seconds:g} s")

    def click(self, x: float, y: float) -> None:
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            press = {} if kind == "mouseMoved" else {"button": "left", "clickCount": 1}
            self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **press)

    def key(self, key: str, code: int, modifiers: int = 0, text: str = "") -> None:
        """Bez czekania na odpowiedź: skrót, który zmienia kartę, nigdy jej nie dostaje."""
        typed = {"text": text} if text else {}
        for kind in ("keyDown" if text else "rawKeyDown", "keyUp"):
            self.chrome.send("Input.dispatchKeyEvent", self.session, type=kind, key=key, code=key, modifiers=modifiers,
                             windowsVirtualKeyCode=code, nativeVirtualKeyCode=code, **(typed if kind != "keyUp" else {}))
