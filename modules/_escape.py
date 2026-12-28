"""
modules/_escape.py — klawisze, które działają także wtedy, gdy aktywne jest inne okno:
Esc zatrzymuje makro, F5–F11 nagrywają w samym programie (modules/_live.py), a skróty
z klocków „Start” uruchamiają makra (engine/starts.py).

Skróty globalne KDE rejestruje osobny mały proces, a nie silnik. Gdy silnik
zniknie, nawet nagle, proces widzi koniec wejścia i oddaje klawisze aplikacjom.
Rozmowa: silnik pisze „on” albo „off”, a proces odpowiada „ok” z nazwami klawiszy,
których nie dostał, bo są zajęte, i zgłasza „pressed” z nazwą naciśniętego.
"""

import subprocess
import sys
import threading
from pathlib import Path

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

_ACCEL = DBusAddress("/kglobalaccel", "org.kde.kglobalaccel", "org.kde.KGlobalAccel")
_COMPONENT = "rigid-macros"
_KEYS = {"esc": 0x01000000, **{f"f{n}": 0x01000030 + n - 1 for n in range(1, 13)}}      # Qt::Key
_LABELS = {"esc": "Zatrzymaj makro"}
_MODIFIERS = {"shift": 0x02000000, "ctrl": 0x04000000, "control": 0x04000000, "alt": 0x08000000, "meta": 0x10000000, "super": 0x10000000, "win": 0x10000000}
_NAMED = {"space": 0x20, "tab": 0x01000001, "backspace": 0x01000003, "enter": 0x01000004, "return": 0x01000004, "insert": 0x01000006, "delete": 0x01000007,
          "pause": 0x01000008, "print": 0x01000009, "home": 0x01000010, "end": 0x01000011, "left": 0x01000012, "up": 0x01000013, "right": 0x01000014,
          "down": 0x01000015, "pageup": 0x01000016, "pagedown": 0x01000017}
_PRESENT, _NO_AUTOLOADING = 2, 4        # bez drugiej flagi KDE bierze klawisz zapisany wcześniej


def qt_key(chord: str) -> int:
    """„ctrl+alt+m” -> kod Qt. Sam zwykły klawisz jest niedozwolony, bo przestałby działać w innych programach."""
    *held, last = [part.strip().casefold() for part in chord.split("+")]
    if unknown := [part for part in held if part not in _MODIFIERS]:
        raise ValueError(f"unknown key {unknown[0]!r} in {chord!r}")
    alone = last in _KEYS and last != "esc"
    code = _KEYS.get(last) or _NAMED.get(last) or (ord(last.upper()) if len(last) == 1 and last.isascii() and last.isalnum() else None)
    if code is None:
        raise ValueError(f"unknown key {last!r} in {chord!r}")
    if not alone and not set(held) - {"shift"}:
        raise ValueError(f"the shortcut {chord!r} needs ctrl, alt or meta, or a key from f1 to f12")
    for part in set(held):
        code |= _MODIFIERS[part]
    return code


class GlobalKeys:
    """Zajmuje klawisze między on() a off() i woła pressed(nazwa). Bez KDE nic nie robi.
    keys: {nazwa: (kod, opis w ustawieniach KDE)} dla skrótów innych niż Esc i F1–F12."""

    def __init__(self, names: tuple[str, ...], pressed, keys: dict[str, tuple[int, str]] | None = None):
        self.names, self.pressed = names, pressed
        self.given = [f"{n}:{keys[n][0]}:{keys[n][1]}" if keys else n for n in names]
        self.taken: list[str] = []      # zajęte przez coś innego
        self.owners: dict[str, str] = {}        # zajęty klawisz -> kto go ma
        self.process = None
        self.works = True
        self.ready = threading.Event()

    def _tell(self, word: str) -> None:
        """Czeka na potwierdzenie, bo zaraz potem makro może samo nacisnąć Esc."""
        self.ready.clear()
        try:
            self.process.stdin.write(word + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            return
        self.ready.wait(2)

    def _listen(self, process) -> None:
        for line in process.stdout:
            word, *names = line.split()
            if word == "pressed":
                self.pressed(names[0])
            elif word == "holds":
                self.owners[names[0]] = " ".join(names[1:])
            elif word == "ok":
                self.taken = names
                self.ready.set()
        self.works = self.works and process is not self.process      # zniknął sam: nie ma KDE albo skrótów
        self.ready.set()

    def on(self) -> None:
        if not self.works:
            return
        if self.process is None:
            self.process = subprocess.Popen([sys.executable, "-m", "modules._escape", *self.given], cwd=Path(__file__).parent.parent, text=True,
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            threading.Thread(target=self._listen, args=(self.process,), daemon=True).start()
        self._tell("on")

    def off(self) -> None:
        if self.process:
            self._tell("off")

    def close(self) -> None:
        process, self.process = self.process, None
        if process:
            process.stdin.close()
            try:
                process.wait(2)
            except subprocess.TimeoutExpired:
                process.kill()


class EscapeKey(GlobalKeys):
    """Zajmuje Esc na czas, gdy makro trzyma mysz."""

    def __init__(self, pressed):
        super().__init__(("esc",), lambda name: pressed())


def _call(bus, method: str, signature: str, body: tuple):
    return unwrap_msg(bus.send_and_get_reply(new_method_call(_ACCEL, method, signature, body), timeout=2))


def _owner(bus, code: int) -> str:
    try:
        found = _call(bus, "getGlobalShortcutsByKey", "i", (code,))[0]
        return f"{found[0][3]}, {found[0][1]}".replace("\n", " ") if found else ""
    except Exception:       # starsze KDE nie zna tego pytania
        return ""


def _say(word: str) -> None:
    print(word, flush=True)


def _signals(rule: MatchRule, names: list[str], listening: threading.Event) -> None:
    with open_dbus_connection() as bus:
        unwrap_msg(bus.send_and_get_reply(message_bus.AddMatch(rule), timeout=2))
        with bus.filter(rule, bufsize=8) as queue:
            listening.set()
            while True:
                component, name = bus.recv_until_filtered(queue).body[:2]
                if component == _COMPONENT and name in names:
                    _say(f"pressed {name}")


def main(given: list[str]) -> None:
    ids, codes = {}, {}
    for one in given:
        name, code, label = one.split(":", 2) if ":" in one else (one, _KEYS[one], _LABELS.get(one, f"Nagrywanie: {one.upper()}"))
        ids[name], codes[name] = [_COMPONENT, name, "Makra", label], int(code)
    names = list(ids)
    with open_dbus_connection() as bus:
        try:
            for one in ids.values():
                _call(bus, "doRegister", "as", (one,))
            path = _call(bus, "getComponent", "s", (_COMPONENT,))[0]
            rule = MatchRule(type="signal", interface="org.kde.kglobalaccel.Component", member="globalShortcutPressed", path=path)
            listening = threading.Event()
            threading.Thread(target=_signals, args=(rule, names, listening), daemon=True).start()
            listening.wait(2)
            for line in sys.stdin:
                on, busy = line.strip() == "on", []
                for name, one in ids.items():
                    keys = [codes[name]] if on else []
                    got = _call(bus, "setShortcut", "asaiu", (one, keys, _PRESENT | _NO_AUTOLOADING))[0]
                    if on and codes[name] not in got:
                        busy.append(name)
                        _say(f"holds {name} {_owner(bus, codes[name])}")
                _say(" ".join(["ok", *busy]))
        finally:
            for name in names:
                _call(bus, "unregister", "ss", (_COMPONENT, name))


if __name__ == "__main__":
    main(sys.argv[1:])
