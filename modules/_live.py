"""
modules/_live.py — nagrywanie w samym programie, bez podglądu.

Klik na podglądzie zabiera programowi fokus, a okienka w rodzaju rozszerzeń
przeglądarki się wtedy zamykają. Tutaj człowiek najeżdża myszą na element
i naciska klawisz. Makro zapisuje krok i samo klika, a fokus zostaje na miejscu.
"""

import json
import queue
import re
import threading

from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

from modules import _desk as desk
from modules import _kwin
from modules._escape import GlobalKeys

ACTIONS = {                     # klawisz -> (klocek, ustawienia, co pokazać)
    "f5": ("click", {}, "Kliknij w tym miejscu"),
    "f6": ("click", {"button": "right"}, "Prawy przycisk w tym miejscu"),
    "f7": ("click", {"button": "right"}, "Prawy przycisk"),
    "f8": ("click", {}, "Kliknij"),
    "f9": ("copy", {}, "Kopiuj"),
    "f10": ("wait_for", {}, "Czekaj na element"),
}
FIXED = ("f5", "f6")            # miejsce w oknie zamiast obrazu elementu
FORGOTTEN = 600                 # po tylu sekundach bez klawisza oddajemy go programom
_NOTES = DBusAddress("/org/freedesktop/Notifications", "org.freedesktop.Notifications", "org.freedesktop.Notifications")


class Live:
    def __init__(self, engine, macro: str, back: str = "", place: dict | None = None):
        self.engine, self.macro, self.back = engine, macro, back
        self.place = place or {}        # gdzie trafi następny krok; puste: na koniec
        self.error, self.busy, self.note = "", False, 0
        self.jobs: queue.Queue = queue.Queue()
        self.keys = GlobalKeys(tuple(ACTIONS), self._pressed)
        self.keys.on()
        if not self.keys.works:
            self.keys.close()
            raise ValueError("recording in the app needs KDE global shortcuts, and they are not available")
        threading.Thread(target=self._work, daemon=True).start()

    def view(self) -> dict:
        return {"taken": self.keys.taken, "busy": self.busy, "error": self.error, "place": self.place}

    def stop(self) -> None:
        self.jobs.put(None)
        self.keys.close()
        if self.engine.live is self:
            self.engine.live = None
            self.engine._touch()

    # Wątek klawiszy: pozycję myszy trzeba odczytać od razu, zanim człowiek ją ruszy.
    def _pressed(self, key: str) -> None:
        try:
            self.jobs.put((key, _kwin.look()))
        except Exception as problem:
            self.error = str(problem)
            self.engine._touch()

    def _work(self) -> None:
        while True:
            try:
                job = self.jobs.get(timeout=FORGOTTEN)
            except queue.Empty:
                job = None
            if job is None:
                return self.stop() if self.engine.live is self else None
            self._show(busy=True, error="")
            label = ACTIONS[job[0]][2]
            try:
                problem = self._record(*job)
            except Exception as e:
                problem = str(e) or type(e).__name__
            self._show(busy=False, error=problem or "")
            self._notify("Nie zapisałem kroku. Szczegóły są w oknie makr." if problem else f"Zapisane: {label}")

    def _show(self, busy: bool, error: str) -> None:
        self.busy, self.error = busy, error
        self.engine._touch()

    def _record(self, key: str, seen: dict) -> str | None:
        """Zwraca opis błędu albo None."""
        self._notify("")                            # powiadomienie nie może wejść na zrzut
        window = desk.window_info(seen["under"]) if seen["under"] else None
        if window is None:
            return "there is no app window under the mouse"
        if window["title"].startswith(desk.OWN_TITLE) or self.back and self.back in window["title"]:
            return "this is the macro window; point at an element of another app"
        if problem := self._choose(window):
            return problem
        home, shared = str(self.engine.folder), self._shared()
        x, y, w, h = window["rect"]
        inside = x <= seen["x"] < x + w and y <= seen["y"] < y + h
        with desk.hands.use(self.macro, lambda: None) as device:
            device.move(x + w - 4, y + h - 4)       # podświetlony element wyglądałby inaczej
        threading.Event().wait(0.3)
        shot = desk.take(home, {**shared, "menu": shared.get("menu") or not inside})
        region = json.loads(desk.shot_file(home, shot).with_suffix(".json").read_text())["region"]
        block, args, _ = ACTIONS[key]
        at = {"shot": shot, "x": seen["x"] - region[0], "y": seen["y"] - region[1], "fixed": key in FIXED}
        problem = self._do(block, {**args, "at": at})
        desk.hands.rest(self.macro)
        return problem

    def _do(self, block: str, args: dict) -> str | None:
        done = self.engine.do("user", self.macro, {"block": block, "args": args}, quick=True, **self.place)
        if not done["ok"]:
            return done["error"]
        if self.place:
            self.place = {"after": done["step"]}
        return None

    def _shared(self) -> dict:
        return dict((self.engine.runs.get(self.macro) or {}).get("shared", {}))

    def _choose(self, window: dict) -> str | None:
        """Klik w innym oknie niż to, w którym makro w tym miejscu pracuje, dopisuje przed sobą krok „Okno”."""
        try:
            now = self.engine.window_at(self.macro, **self.place)
        except ValueError:                          # tamtego okna już nie ma albo pasuje kilka
            now = None
        if now and now["id"] == window["id"]:
            self.engine.use_window(self.macro, now)
            return None
        title = re.sub(r"[{}]", r"\g<0>\g<0>", window["title"])
        name = {"name": re.split(r" [-–—] ", title)[-1], "id": window["id"].strip("{}"), "title": title, "app": window["app"]}
        return self._do("window", {"name": name})

    def _notify(self, text: str) -> None:
        """Powiadomienie KDE nie zabiera fokusu. Pusty tekst zamyka poprzednie."""
        try:
            with open_dbus_connection(bus="SESSION") as bus:
                if text:
                    message = new_method_call(_NOTES, "Notify", "susssasa{sv}i", ("Makra", self.note, "", text, "", [], {"transient": ("b", True)}, 2500))
                    self.note = unwrap_msg(bus.send_and_get_reply(message, timeout=2))[0]
                elif self.note:
                    unwrap_msg(bus.send_and_get_reply(new_method_call(_NOTES, "CloseNotification", "u", (self.note,)), timeout=2))
        except Exception:
            pass                                    # bez powiadomień też da się nagrywać
