"""
modules/_escape.py — klawisz Esc zatrzymuje makro, także gdy aktywne jest inne okno.

Skrót globalny KDE rejestruje osobny mały proces, a nie silnik. Gdy silnik
zniknie, nawet nagle, proces widzi koniec wejścia i oddaje Esc aplikacjom.
Rozmowa: silnik pisze „on” albo „off”, a proces odpowiada „ok” i zgłasza „esc”.
"""

import subprocess
import sys
import threading
from pathlib import Path

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

_ACCEL = DBusAddress("/kglobalaccel", "org.kde.kglobalaccel", "org.kde.KGlobalAccel")
_NAME = ("rigid-macros", "stop-macro")
_ID = [*_NAME, "Makra", "Zatrzymaj makro"]
_ESC = 0x01000000                       # Qt::Key_Escape
_PRESENT, _NO_AUTOLOADING = 2, 4        # bez drugiej flagi KDE bierze klawisz zapisany wcześniej


class EscapeKey:
    """Zajmuje Esc na czas, gdy makro trzyma mysz. Bez KDE nic nie robi."""

    def __init__(self, pressed):
        self.pressed = pressed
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
            if line.strip() == "esc":
                self.pressed()
            elif line.strip() == "ok":
                self.ready.set()
        self.works = self.works and process is not self.process      # zniknął sam: nie ma KDE albo skrótów
        self.ready.set()

    def on(self) -> None:
        if not self.works:
            return
        if self.process is None:
            self.process = subprocess.Popen([sys.executable, "-m", "modules._escape"], cwd=Path(__file__).parent.parent, text=True,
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


def _call(bus, method: str, signature: str, body: tuple):
    return unwrap_msg(bus.send_and_get_reply(new_method_call(_ACCEL, method, signature, body), timeout=2))


def _say(word: str) -> None:
    print(word, flush=True)


def _signals(rule: MatchRule, listening: threading.Event) -> None:
    with open_dbus_connection() as bus:
        unwrap_msg(bus.send_and_get_reply(message_bus.AddMatch(rule), timeout=2))
        with bus.filter(rule, bufsize=8) as queue:
            listening.set()
            while True:
                if tuple(bus.recv_until_filtered(queue).body[:2]) == _NAME:
                    _say("esc")


def main() -> None:
    with open_dbus_connection() as bus:
        try:
            _call(bus, "doRegister", "as", (_ID,))
            path = _call(bus, "getComponent", "s", (_NAME[0],))[0]
            rule = MatchRule(type="signal", interface="org.kde.kglobalaccel.Component", member="globalShortcutPressed", path=path)
            listening = threading.Event()
            threading.Thread(target=_signals, args=(rule, listening), daemon=True).start()
            listening.wait(2)
            for line in sys.stdin:
                keys = [_ESC] if line.strip() == "on" else []
                _call(bus, "setShortcut", "asaiu", (_ID, keys, _PRESENT | _NO_AUTOLOADING))
                _say("ok")
        finally:
            _call(bus, "unregister", "ss", _NAME)


if __name__ == "__main__":
    main()
