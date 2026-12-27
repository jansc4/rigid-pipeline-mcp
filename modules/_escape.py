"""
modules/_escape.py — klawisze, które działają także wtedy, gdy aktywne jest inne okno:
Esc zatrzymuje makro, a F7–F10 nagrywają w samym programie (modules/_live.py).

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
_PRESENT, _NO_AUTOLOADING = 2, 4        # bez drugiej flagi KDE bierze klawisz zapisany wcześniej


class GlobalKeys:
    """Zajmuje klawisze między on() a off() i woła pressed(nazwa). Bez KDE nic nie robi."""

    def __init__(self, names: tuple[str, ...], pressed):
        self.names, self.pressed = names, pressed
        self.taken: list[str] = []      # zajęte przez coś innego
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
            elif word == "ok":
                self.taken = names
                self.ready.set()
        self.works = self.works and process is not self.process      # zniknął sam: nie ma KDE albo skrótów
        self.ready.set()

    def on(self) -> None:
        if not self.works:
            return
        if self.process is None:
            self.process = subprocess.Popen([sys.executable, "-m", "modules._escape", *self.names], cwd=Path(__file__).parent.parent, text=True,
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


def main(names: list[str]) -> None:
    ids = {n: [_COMPONENT, n, "Makra", _LABELS.get(n, f"Nagrywanie: {n.upper()}")] for n in names}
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
                    keys = [_KEYS[name]] if on else []
                    got = _call(bus, "setShortcut", "asaiu", (one, keys, _PRESENT | _NO_AUTOLOADING))[0]
                    if on and _KEYS[name] not in got:
                        busy.append(name)
                _say(" ".join(["ok", *busy]))
        finally:
            for name in names:
                _call(bus, "unregister", "ss", (_COMPONENT, name))


if __name__ == "__main__":
    main(sys.argv[1:])
