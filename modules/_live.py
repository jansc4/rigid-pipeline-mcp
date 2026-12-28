"""
modules/_live.py — nagrywanie w samym programie, bez podglądu.

Klik na podglądzie zabiera programowi fokus, a okienka w rodzaju rozszerzeń
przeglądarki się wtedy zamykają. Tutaj człowiek najeżdża myszą na element
i naciska klawisz. Makro zapisuje krok i samo klika, a fokus zostaje na miejscu.

Ramka pokazuje, co zostanie zapisane, a pasek ostatni krok i klawisze
(modules/_overlay.py). Gdy nie da się ich pokazać, zostają powiadomienia KDE.
"""

import json
import queue
import re
import threading
import time

from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

from engine import macros as m
from modules import _desk as desk
from modules import _kwin
from modules import _picture as pic
from modules._escape import GlobalKeys
from modules._overlay import GAP, THICK, Overlay

ACTIONS = {                     # klawisz -> (klocek, ustawienia, co pokazać)
    "f5": ("click", {}, "Kliknij w tym miejscu"),
    "f6": ("click", {"button": "right"}, "Prawy przycisk w tym miejscu"),
    "f7": ("click", {"button": "right"}, "Prawy przycisk"),
    "f8": ("click", {}, "Kliknij"),
    "f9": ("copy", {}, "Kopiuj"),
    "f10": ("wait_for", {}, "Czekaj na element"),
}
UNDO = "f11"
HINTS = [("F8", "Kliknij"), ("F7", "Prawy"), ("F9", "Kopiuj"), ("F10", "Czekaj"), ("F5", "Klik w miejsce"), ("F6", "Prawy w miejsce"),
         ("F11", "Cofnij krok")]
FIXED = ("f5", "f6")            # miejsce w oknie zamiast obrazu elementu
SETTLING = 0.7                  # tyle po kliku trwa jeszcze animacja otwieranego okienka
FORGOTTEN = 600                 # po tylu sekundach bez klawisza oddajemy go programom
_NOTES = DBusAddress("/org/freedesktop/Notifications", "org.freedesktop.Notifications", "org.freedesktop.Notifications")


class Live:
    def __init__(self, engine, macro: str, back: str = "", place: dict | None = None):
        self.engine, self.macro, self.back = engine, macro, back
        self.place = place or {}        # gdzie trafi następny krok; puste: na koniec
        self.error, self.busy, self.note = "", False, 0
        self.jobs: queue.Queue = queue.Queue()
        self.fresh: list[str] = []      # kroki dopisane przez trwający klawisz
        self.past: list[tuple[list[str], dict, str]] = []   # (kroki, poprzednie miejsce, opis) do cofnięcia
        self.where: dict | None = None  # gdzie stoi mysz
        self.seen: dict | None = None   # ostatni obraz do szukania ramki
        self.done = 0.0                 # kiedy skończył się ostatni krok
        self.eyes, self.moved, self.open = threading.Lock(), threading.Event(), True
        self.keys = GlobalKeys((*ACTIONS, UNDO), self._pressed)
        self.keys.on()
        if not self.keys.works:
            self.keys.close()
            raise ValueError("recording in the app needs KDE global shortcuts, and they are not available")
        self.overlay = Overlay(self._rested)
        self._bar("Najedź na element i naciśnij klawisz")
        threading.Thread(target=self._work, daemon=True).start()
        threading.Thread(target=self._follow, daemon=True).start()

    def view(self) -> dict:
        return {"taken": self.keys.taken, "busy": self.busy, "error": self.error, "place": self.place}

    def stop(self) -> None:
        self.open = False
        self.jobs.put(None)
        self.moved.set()
        self.keys.close()
        self.overlay.close()
        if self.engine.live is self:
            self.engine.live = None
            self.engine._touch()

    # Wątek klawiszy: pozycję myszy trzeba odczytać od razu, zanim człowiek ją ruszy.
    def _pressed(self, key: str) -> None:
        try:
            self.jobs.put((key, None if key == UNDO else _kwin.look()))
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
            try:
                problem, text = self._undo() if job[0] == UNDO else self._press(*job)
            except Exception as e:
                problem, text = str(e) or type(e).__name__, ""
            self._show(busy=False, error=problem or "")
            self._bar("Nie zapisałem kroku. Szczegóły są w oknie makr." if problem else text, alert=bool(problem))
            self.seen, self.done = None, time.monotonic()       # po kliku okno wygląda inaczej
            self.moved.set()

    def _show(self, busy: bool, error: str) -> None:
        self.busy, self.error = busy, error
        self.engine._touch()

    def _press(self, key: str, seen: dict) -> tuple[str | None, str]:
        """(opis błędu, co pokazać na pasku)"""
        before, self.fresh = self.place, []
        try:
            problem = self._record(key, seen)
        finally:
            if self.fresh:
                self.past.append((self.fresh, before, ACTIONS[key][2]))
        return problem, "" if problem else f"Krok {self._number(self.fresh[-1])}: {ACTIONS[key][2]}"

    def _undo(self) -> tuple[str | None, str]:
        """Zdejmuje z makra to, co dopisał ostatni klawisz. Kliknięcia w programie już nie cofnie."""
        if not self.past:
            return None, "Nie ma już czego cofnąć"
        steps, before, label = self.past.pop()
        left = [s for s in steps if self._number(s)]
        if left:
            self.engine.op_remove("user", self.macro, left)
        self.place = before
        return None, f"Cofnięte: {label}. W programie nic się nie zmieniło"

    def _number(self, step: str) -> int | None:
        return next((n for n, (s, _) in enumerate(m.walk(self.engine.macros[self.macro]["steps"]), 1) if s["id"] == step), None)

    # --- ramka i pasek ------------------------------------------------

    def _bar(self, text: str, alert: bool = False) -> None:
        if not self.overlay.works:
            return self._notify(text)
        x, picture = self.engine.macros[self.macro], None
        if self.fresh and not alert and self._number(self.fresh[-1]):
            at = m.find(x, self.fresh[-1])["args"].get("at") or {}
            picture = at.get("anchor") and str(desk.anchor_file(str(self.engine.folder), at["anchor"]))
        self.overlay.bar(f"Nagrywam: {x['name']}", text, HINTS, picture, alert)

    def _rested(self, where: dict | None) -> None:
        self.where = where
        self.moved.set()

    def _follow(self) -> None:
        """Gdy mysz stanie, od razu ramka z ostatniego obrazu, a po chwili poprawiona z nowego."""
        while True:
            self.moved.wait()
            self.moved.clear()
            if not self.open:
                return
            where = self.where
            if not where or self.busy or not self.overlay.works:
                continue
            try:
                before, drawn = self.seen, None
                if before and before["under"] == where["under"] and not _within(before["bar"], where):
                    drawn = self._outline(where, before["image"])
                if (settling := self.done + SETTLING - time.monotonic()) > 0:
                    time.sleep(settling)
                with self.eyes:
                    image = None if self.busy else pic.grab()
                if image is not None and not self.busy:
                    if drawn:
                        _erase(image, before["image"], drawn)
                    self.seen = {"under": where["under"], "image": image, "bar": where.get("bar")}
                    if where is self.where:
                        self._outline(where, image)
            except (ValueError, RuntimeError, OSError):
                self.seen = None                        # okno właśnie zniknęło; ramka jest tylko podpowiedzią

    def _outline(self, where: dict, image) -> list[int] | None:
        """Ramka wokół tego, co wybrałby klawisz (desk.pin). Zwraca obwiedzione miejsce na pulpicie."""
        window = desk.window_info(where["under"]) if where["under"] else None
        if window is None or self._ours(window):
            return None
        x, y, w, h = window["rect"]
        around = 0 if x <= where["x"] < x + w and y <= where["y"] < y + h else desk.AROUND
        rx, ry, rw, rh = desk.clip([x - around, y - around, w + 2 * around, h + 2 * around], image)
        px, py = where["x"] - rx, where["y"] - ry
        box = desk.element_at(desk.elements(pic.crop(image, [rx, ry, rw, rh])[0])["elements"], px, py)
        bx, by, bw, bh = box or desk.nothing_at(px, py)
        place = [bx + rx, by + ry, bw, bh]
        self.overlay.frame(place, bool(box), where, (image.shape[1], image.shape[0]))
        return place

    def _ours(self, window: dict) -> bool:
        return window["title"].startswith(desk.OWN_TITLE) or bool(self.back and self.back in window["title"])

    # --- krok ---------------------------------------------------------

    def _record(self, key: str, seen: dict) -> str | None:
        """Zwraca opis błędu albo None."""
        self._notify("")                            # nic naszego nie może wejść na zrzut
        self.overlay.hide()
        window = desk.window_info(seen["under"]) if seen["under"] else None
        if window is None:
            return "there is no app window under the mouse"
        if self._ours(window):
            return "this is the macro window; point at an element of another app"
        if problem := self._choose(window):
            return problem
        home, shared = str(self.engine.folder), self._shared()
        x, y, w, h = window["rect"]
        inside = x <= seen["x"] < x + w and y <= seen["y"] < y + h
        with desk.hands.use(self.macro, lambda: None) as device:
            device.move(x + w - 4, y + h - 4)       # podświetlony element wyglądałby inaczej
        threading.Event().wait(0.3)
        with self.eyes:                             # dwa zrzuty naraz by się pogryzły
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
        self.fresh.append(done["step"])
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


def _within(box: list[int] | None, where: dict, around: int = 60) -> bool:
    """Czy mysz jest w miejscu, które na tamtym obrazie zasłaniał nasz pasek."""
    return bool(box) and all(a - around <= p < a + size + around for a, size, p in ((box[0], box[2], where["x"]), (box[1], box[3], where["y"])))


def _erase(image, clean, box: list[int]) -> None:
    """Na nowym obrazie jest już nasza ramka, więc pod nią wstawia to, co było tam wcześniej."""
    x, y, w, h = box
    if image.shape != clean.shape:
        return
    wide, inner = GAP + THICK + 1, max(0, GAP - 1)
    top, left = max(0, y - wide), max(0, x - wide)
    area = (slice(top, y + h + wide), slice(left, x + w + wide))
    kept = image[y - min(y, inner):y + h + inner, x - min(x, inner):x + w + inner].copy()
    image[area] = clean[area]
    image[y - min(y, inner):y + h + inner, x - min(x, inner):x + w + inner] = kept
