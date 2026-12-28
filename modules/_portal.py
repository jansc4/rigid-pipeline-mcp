"""
modules/_portal.py — sterowanie myszą i klawiaturą na Waylandzie przez
xdg-desktop-portal (RemoteDesktop + ScreenCast).

Wayland nie pozwala aplikacjom wprost ruszać cudzym kursorem. Portal
to oficjalna droga: system raz pyta użytkownika o zgodę w swoim oknie,
a zapamiętaną zgodę (restore token) trzymamy w pliku stanu.
"""

import os
import secrets
import time
from pathlib import Path

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

_BUS = "org.freedesktop.portal.Desktop"
_PATH = "/org/freedesktop/portal/desktop"
_REMOTE = DBusAddress(_PATH, _BUS, "org.freedesktop.portal.RemoteDesktop")
_CAST = DBusAddress(_PATH, _BUS, "org.freedesktop.portal.ScreenCast")

# KDE liczy tu 1/10 ząbka: dopiero 10 daje aplikacji pełny obrót (120).
NOTCH = 10

BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}

# Kody evdev (pozycja klawisza, nie znak) — skróty typu ctrl+c.
_ROWS = {2: "1234567890-=", 16: "qwertyuiop[]", 30: "asdfghjkl;'`", 44: "zxcvbnm,./"}
KEYCODES = {ch: base + i for base, row in _ROWS.items() for i, ch in enumerate(row)}
KEYCODES |= {
    "esc": 1, "backspace": 14, "tab": 15, "enter": 28, "ctrl": 29, "shift": 42,
    "\\": 43, "alt": 56, "space": 57, "altgr": 100, "home": 102, "up": 103,
    "pageup": 104, "left": 105, "right": 106, "end": 107, "down": 108,
    "pagedown": 109, "insert": 110, "delete": 111, "super": 125,
    **{f"f{n}": 58 + n for n in range(1, 11)}, "f11": 87, "f12": 88,
}


def parse_chord(chord: str) -> list[int]:
    """'ctrl+shift+v' -> kody klawiszy w kolejności wciskania."""
    names = [n.strip().lower() for n in chord.split("+")]
    unknown = [n for n in names if n not in KEYCODES]
    if unknown:
        raise ValueError(f"unknown key {unknown[0]!r} in {chord!r}")
    return [KEYCODES[n] for n in names]


def keysym(char: str) -> int:
    """Znak -> keysym X11 (Latin-1 wprost, reszta Unicode z przesunięciem)."""
    if char == "\n":
        return 0xFF0D
    if char == "\t":
        return 0xFF09
    code = ord(char)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 + code


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    path = Path(base) / "rigid-pipeline-mcp"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _token_file() -> Path:
    return state_dir() / "portal-token"


class PortalInput:
    """Jedna sesja sterowania. Używać jako context manager: po wyjściu
    sesja się zamyka i system przestaje pokazywać zdalne sterowanie."""

    def __init__(self, consent_timeout: float = 60.0):
        self._consent_timeout = consent_timeout
        self._conn = None
        self._session = None
        self._streams: list[tuple[int, int, int, int, int]] = []
        self._held: list[tuple[str, int]] = []

    def __enter__(self):
        self._conn = open_dbus_connection(bus="SESSION")
        try:
            self._start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self._conn is None:
            return
        try:
            for method, code in reversed(self._held):
                self._notify(method, "iu", (code, 0))
            if self._session:
                addr = DBusAddress(self._session, _BUS, "org.freedesktop.portal.Session")
                self._call(addr, "Close")
        except Exception:
            pass  # sesja mogła już zostać zamknięta przez użytkownika
        finally:
            self._conn.close()
            self._conn = None

    def _call(self, addr, method, signature=None, body=()):
        msg = new_method_call(addr, method, signature, body)
        return unwrap_msg(self._conn.send_and_get_reply(msg, timeout=10))

    def _request(self, addr, method, signature, args, options, timeout=10.0) -> dict:
        """Metody portalu odpowiadają sygnałem Response na obiekcie Request."""
        token = "rp" + secrets.token_hex(8)
        sender = self._conn.unique_name[1:].replace(".", "_")
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request",
                         member="Response", path=f"{_PATH}/request/{sender}/{token}")
        unwrap_msg(self._conn.send_and_get_reply(message_bus.AddMatch(rule)))
        with self._conn.filter(rule) as responses:
            self._call(addr, method, signature, (*args, {**options, "handle_token": ("s", token)}))
            try:
                reply = self._conn.recv_until_filtered(responses, timeout=timeout)
            except TimeoutError:
                raise TimeoutError(f"no answer to the system permission dialog ({method}) "
                                   f"within {timeout:g}s") from None
        code, results = reply.body
        if code != 0:
            raise PermissionError(f"screen control was not allowed ({method}, code {code})")
        return results

    def _start(self):
        created = self._request(_REMOTE, "CreateSession", "a{sv}", (),
                                {"session_handle_token": ("s", "rp" + secrets.token_hex(8))})
        self._session = created["session_handle"][1]
        token_file = _token_file()
        devices = {"types": ("u", 3), "persist_mode": ("u", 2)}
        if token_file.exists():
            devices["restore_token"] = ("s", token_file.read_text().strip())
        self._request(_REMOTE, "SelectDevices", "oa{sv}", (self._session,), devices)
        self._request(_CAST, "SelectSources", "oa{sv}", (self._session,),
                      {"types": ("u", 1), "multiple": ("b", True)})
        started = self._request(_REMOTE, "Start", "osa{sv}", (self._session, ""), {},
                                timeout=self._consent_timeout)
        if started.get("devices", ("u", 0))[1] & 3 != 3:
            raise PermissionError("the system allowed the session without mouse and keyboard")
        for node, props in started.get("streams", ("", []))[1]:
            x, y = props.get("position", ("", (0, 0)))[1]
            w, h = props["size"][1]
            self._streams.append((node, x, y, w, h))
        if not self._streams:
            raise PermissionError("no screen was shared, so the pointer cannot be positioned")
        if "restore_token" in started:
            token_file.touch(mode=0o600)
            token_file.write_text(started["restore_token"][1])

    def _notify(self, method, signature, args):
        self._call(_REMOTE, method, "oa{sv}" + signature, (self._session, {}, *args))

    def _press(self, method, code, hold=0.02):
        self._held.append((method, code))
        self._notify(method, "iu", (code, 1))
        time.sleep(hold)

    def _release(self, method, code):
        self._notify(method, "iu", (code, 0))
        self._held.remove((method, code))

    @property
    def size(self) -> tuple[int, int]:
        """Wysokość i szerokość całego pulpitu, jak w image.shape."""
        return max(y + h for _, _, y, _, h in self._streams), max(x + w for _, x, _, w, _ in self._streams)

    def move(self, x: float, y: float):
        for node, sx, sy, w, h in self._streams:
            if sx <= x < sx + w and sy <= y < sy + h:
                self._notify("NotifyPointerMotionAbsolute", "udd", (node, float(x - sx), float(y - sy)))
                return
        raise ValueError(f"point ({x:g}, {y:g}) is not on any shared screen")

    def click(self, button: str = "left", count: int = 1):
        for _ in range(count):
            self._press("NotifyPointerButton", BUTTONS[button])
            self._release("NotifyPointerButton", BUTTONS[button])
            time.sleep(0.04)

    def drag(self, x1, y1, x2, y2, steps: int = 12):
        self.move(x1, y1)
        time.sleep(0.05)
        self._press("NotifyPointerButton", BUTTONS["left"], hold=0.08)
        for i in range(1, steps + 1):
            self.move(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps)
            time.sleep(0.02)
        time.sleep(0.08)
        self._release("NotifyPointerButton", BUTTONS["left"])

    def scroll(self, clicks: int):
        """Dodatnie = w dół, w ząbkach kółka."""
        step = 1 if clicks > 0 else -1
        for _ in range(abs(clicks)):
            self._notify("NotifyPointerAxisDiscrete", "ui", (0, step * NOTCH))
            time.sleep(0.03)

    def key(self, chord: str):
        codes = parse_chord(chord)
        for code in codes:
            self._press("NotifyKeyboardKeycode", code)
        for code in reversed(codes):
            self._release("NotifyKeyboardKeycode", code)

    def type(self, text: str):
        for char in text:
            sym = keysym(char)
            self._press("NotifyKeyboardKeysym", sym, hold=0.005)
            self._release("NotifyKeyboardKeysym", sym)
            time.sleep(0.005)
