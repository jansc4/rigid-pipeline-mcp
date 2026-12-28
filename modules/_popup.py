"""
modules/_popup.py — powiadomienia na pulpicie (org.freedesktop.Notifications).

show() pokazuje zwykłe powiadomienie. Question to pytanie z przyciskami albo
z polem na odpowiedź (KDE: „inline-reply”). Gdy jedno pole nie wystarcza (kilka
pytań, ścieżka, hasło), przycisk „Odpowiedz” otwiera okienko z _form.py.
Pytanie czeka w osobnym wątku i samo
znika, gdy ktoś odpowie w oknie makr. Zamknięcie powiadomienia nic nie zmienia:
makro dalej czeka.
"""

import html
import threading
from collections import deque
from typing import Callable

from jeepney import DBusAddress, HeaderFields, MatchRule, message_bus, new_method_call
from jeepney.io.blocking import DBusConnection, open_dbus_connection
from jeepney.wrappers import unwrap_msg

_BUS = "org.freedesktop.Notifications"
_SERVER = DBusAddress("/org/freedesktop/Notifications", _BUS, _BUS)
APP = "Makra"
NORMAL, URGENT = 1, 2
REPLY, FORM = "inline-reply", "form"


def _call(bus: DBusConnection, method: str, signature: str | None = None, body: tuple = ()):
    return unwrap_msg(bus.send_and_get_reply(new_method_call(_SERVER, method, signature, body), timeout=5))


def _notify(bus: DBusConnection, title: str, text: str, actions: list[str], hints: dict, expires: int, can: list[str]) -> int:
    body = html.escape(text, quote=False) if "body-markup" in can else text     # inaczej „a < b” zniknie jako znacznik
    return _call(bus, "Notify", "susssasa{sv}i", (APP, 0, "dialog-information", title, body, actions, hints, expires))[0]


def show(title: str, text: str, stay: bool = False) -> None:
    """stay: nie znika samo, dopóki człowiek go nie zamknie."""
    with open_dbus_connection(bus="SESSION") as bus:
        _notify(bus, title, text, [], {"urgency": ("y", URGENT if stay else NORMAL)}, 0 if stay else -1, _call(bus, "GetCapabilities")[0])


class Question:
    """reply dostaje odpowiedź i zwraca błąd do pokazania albo None; still mówi, czy pytanie jest jeszcze aktualne."""

    def __init__(self, title: str, text: str, buttons: list[str], reply: Callable[[str], str | None], still: Callable[[], bool],
                 form: Callable[[str], None] | None = None, typed: bool = True):
        self.form = form            # otwiera okienko z polami i wraca, gdy się zamknie; dostaje przepustkę do klawiatury od KDE
        self.typed = typed          # False: bez pola na odpowiedź, np. przy haśle
        self.token = ""
        self.title, self.text, self.buttons, self.reply, self.still = title, text, buttons, reply, still

    def start(self) -> None:
        threading.Thread(target=self._quietly, name="popup", daemon=True).start()

    def _quietly(self) -> None:
        try:
            self.work()
        except Exception:       # bez powiadomień pytanie i tak czeka w oknie makr
            pass

    def work(self) -> None:
        with open_dbus_connection(bus="SESSION") as bus:
            can = _call(bus, "GetCapabilities")[0]
            rule = MatchRule(type="signal", interface=_BUS, path="/org/freedesktop/Notifications")
            unwrap_msg(bus.send_and_get_reply(message_bus.AddMatch(rule), timeout=5))
            actions = [v for i, label in enumerate(self.buttons) for v in (f"b{i}", label)] if "actions" in can else []
            if self.form and "actions" in can:
                actions = [FORM, "Odpowiedz"]
            elif not self.buttons and self.typed and REPLY in can:
                actions = [REPLY, "Odpowiedz"]
            problem = ""
            with bus.filter(rule, queue=deque()) as signals:
                while self.still():
                    text = "\n".join(t for t in (problem, self.text) if t)
                    uid = _notify(bus, self.title, text, actions, {"urgency": ("y", NORMAL)}, 0, can)
                    said = self._wait(bus, signals, uid)
                    if said is None:
                        return
                    if said == FORM and self.form:
                        self.form(self.token)
                        continue            # zamknięte bez odpowiedzi: powiadomienie wraca
                    if not (problem := self.reply(said) or ""):
                        return

    def _wait(self, bus: DBusConnection, signals: deque, uid: int) -> str | None:
        """Odpowiedź albo None, gdy powiadomienie zamknięto lub pytanie jest już nieaktualne."""
        while True:
            try:
                signal = bus.recv_until_filtered(signals, timeout=0.5)
            except TimeoutError:
                if self.still():
                    continue
                _call(bus, "CloseNotification", "u", (uid,))
                return None
            name = signal.header.fields.get(HeaderFields.member)
            if not signal.body or signal.body[0] != uid:
                continue
            if name == "NotificationReplied":
                return signal.body[1]
            if name == "ActivationToken":
                self.token = signal.body[1]
            if name == "ActionInvoked" and signal.body[1] == FORM:
                return FORM
            if name == "ActionInvoked" and signal.body[1].startswith("b") and signal.body[1][1:].isdigit():
                return self.buttons[int(signal.body[1][1:])]
            if name == "NotificationClosed":
                return None
