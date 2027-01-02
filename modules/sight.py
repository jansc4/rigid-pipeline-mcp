"""
modules/sight.py — patrzenie na wybraną ramkę ekranu: czy coś się w niej zmieniło i co jest w niej napisane.

Te klocki nie ruszają myszą, więc nie stoją w kolejce do niej: w klocku „Naraz”
jedna droga może patrzeć, gdy druga pracuje. Okno musi być tylko widoczne.
"""

import hashlib
import json
import time
from pathlib import Path

import cv2

from engine.blocks import Gives, Module, choice, number, patch
from modules import _desk as desk
from modules import _picture as pic
from modules import _reading as reading
from modules.screen import _ask_for_hands, _to_front

MODULE = Module("sight", "Patrzenie na ekran")


def _frame(ctx, at: dict, image) -> list[int]:
    """Ramka na pulpicie: jej miejsce liczy się od rogu okna, więc okno można przesunąć."""
    wx, wy, ww, wh = desk.clip(desk.area(ctx.shared), image)
    x, y, w, h = at["box"]
    if x + w > ww or y + h > wh:
        raise ValueError("the frame is outside the window, which is smaller now; draw the frame again")
    return [wx + x, wy + y, w, h]


@MODULE.block("watch", "Zmiana w ramce", "Watches a frame of the window, without a model, and answers yes when its picture changes or no when "
              "the time is up. at: a frame {x, y, w, h} on the last picture (or a red number). since: start = compared with the moment the "
              "macro gets here; last = with the previous look of this block, for loops (the first look gives no); marked = with the picture "
              "you framed. timeout=0 looks once. Never stops the macro: use if with it.",
              kind="wait", gives=Gives("zmiana", "yes_no", "yes"), exits={"yes": "zmieniło się", "no": "bez zmian"},
              at=patch("Ramka, na którą patrzeć", blank=True),
              since=choice("Zmiana względem", {"start": "chwili, gdy makro tu doszło", "last": "poprzedniego sprawdzenia (w pętli)",
                                               "marked": "obrazu z zaznaczania ramki"}, "start"),
              timeout=number("Najdłużej ile sekund czekać (0 = sprawdź raz)", 60),
              change=number("Od ilu procent ramki to już zmiana", 0.5),
              help="Patrzy na zaznaczoną ramkę i mówi, czy obraz w niej się zmienił. Wychodzi przez „zmieniło się” od razu po zmianie albo przez „bez zmian”, "
                   "gdy minie czas.\n\n"
                   "Użyj go, gdy nie wiesz, jak będzie wyglądać to, na co czekasz. Jeśli wiesz, lepszy jest „Czekaj na element”, a gdy liczy się treść napisu, "
                   "„Odczytaj tekst”. Okno musi być widoczne, bo zasłonięcie ramki to też zmiana. Gdy klocek reaguje na drobiazgi, na przykład migający kursor, "
                   "podnieś procent.\n\n"
                   "Przykład: zaznacz miejsce, w którym program pisze „Trwa eksport”, a makro pójdzie dalej, gdy napis się zmieni.")
def watch(ctx, at, since, timeout, change):
    if not 0 < change <= 100:
        raise ValueError("change must be more than 0 and at most 100 percent")
    if since == "start" and timeout <= 0:
        raise ValueError("since=start needs a timeout, because nothing changes in no time; use last or marked to look once")
    home = ctx.settings["home"]
    _ask_for_hands(ctx)
    _to_front(ctx)
    key = hashlib.sha256(json.dumps([ctx.macro, at["anchor"], at["box"], since]).encode()).hexdigest()[:16]
    file, looked = Path(home) / "watch" / f"{key}.png", ctx.shared.setdefault("watched", [])
    if since == "marked":
        before = pic.crop(pic.load(str(desk.anchor_file(home, at["page"]))), at["box"])[0]
    elif (ctx.memory.get("seen") if since == "start" else key in looked) and file.is_file():
        before = pic.load(str(file))        # „start” też po wstrzymaniu makra: zmiana w przerwie nie umknie
    else:
        image = desk.view(ctx.shared)
        frame = _frame(ctx, at, image)
        before = pic.crop(image, frame)[0]
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        pic.save(before, file)
        if since == "last":
            looked.append(key)
            ctx.show("Pierwsze sprawdzenie: zapamiętałem, jak wygląda ramka.")
            ctx.tell("the first look, so there was nothing to compare with")
            return _seen(ctx, image, frame, "no")
        ctx.memory["seen"] = True
    started, most = time.monotonic(), 0.0
    while True:
        image = desk.view(ctx.shared)
        frame = _frame(ctx, at, image)
        now = pic.crop(image, frame)[0]
        share = 100 * float((cv2.absdiff(before, now).max(axis=2) > 25).mean())
        most, waited = max(most, share), time.monotonic() - started
        if share >= change or waited >= timeout:
            break
        ctx.progress(f"patrzy {waited:.0f} s")
        ctx.sleep(min(0.3 if waited < 20 else 1, max(0.05, timeout - waited)))
    if since == "last":
        pic.save(now, file)
    changed = share >= change
    ctx.show(f"{'Zmieniło się' if changed else 'Bez zmian'}: największa zmiana to {most:.2g}% ramki, a próg to {change:g}%.")
    ctx.tell(f"the biggest change was {most:.2g}% of the frame, needed {change:g}%")
    return _seen(ctx, image, frame, "yes" if changed else "no")


@MODULE.block("read_text", "Odczytaj tekst", "Reads the text in a frame of the window, without a model, and returns it line by line; empty when there is none. "
              "at: a frame {x, y, w, h} on the last picture (or a red number). what=number returns only the first number. l, 1 and I may get mixed up, so "
              "prefer copy when the text can be copied.",
              kind="screen", gives=Gives("odczytane", "text", "Rozdział 12 z 40"),
              at=patch("Ramka z tekstem", blank=True),
              what=choice("Co odczytać", {"text": "cały tekst", "number": "tylko pierwszą liczbę"}, "text"),
              help="Odczytuje napisy z zaznaczonej ramki, także polskie litery, i oddaje je jako tekst albo jako pierwszą liczbę.\n\n"
                   "Użyj go, gdy tekstu nie da się skopiować. Jeśli się da, pewniejszy jest „Kopiuj z okna”, bo ten klocek myli czasem l, 1 i I. "
                   "Ramka stoi w stałym miejscu okna, więc po przewinięciu odczyta to, co jest tam teraz. Za pierwszym razem pobiera z internetu 27 MB.\n\n"
                   "Przykład: odczytaj „Pozostało: 12” jako liczbę i w klocku „Jeśli” sprawdź, czy jest większa niż 0.")
def read_text(ctx, at, what):
    _ask_for_hands(ctx)
    if _to_front(ctx):
        ctx.sleep(0.3)
    image = desk.view(ctx.shared)
    frame = _frame(ctx, at, image)
    said = reading.read(ctx.settings["home"], pic.crop(image, frame)[0], ctx.progress)
    ctx.show(said or "W ramce nie ma tekstu.")
    _seen(ctx, image, frame, said)
    if what == "text":
        return said
    if (found := reading.first_number(said)) is None:
        raise ValueError(f"there is no number in the frame, only: {said[:200] or 'nothing'}")
    return found


def _seen(ctx, image, frame: list[int], answer):
    if not ctx.quick:
        ctx.shot = desk.take(ctx.settings["home"], ctx.shared, image, frame)
    return answer
