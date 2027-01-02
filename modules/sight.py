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

from engine.blocks import Field, Gives, Module, choice, items, number, patch, text
from modules import _desk as desk
from modules import _layout as look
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


# --- układ ------------------------------------------------------------------

def _window_now(ctx):
    """Obraz pulpitu i samo okno, już po reakcji na ostatni ruch makra."""
    _ask_for_hands(ctx)
    if _to_front(ctx):
        ctx.sleep(0.3)
    ctx.settle()
    image = desk.view(ctx.shared)
    place = desk.clip(desk.area(ctx.shared), image)
    return image, place, pic.crop(image, place)[0]


@MODULE.block("has_picture", "Czy jest obraz", "Tells, without a model and without examples, whether there is a photo or a drawing in the window, for "
              "example inside a text. at: only in this frame {x, y, w, h} on the last picture (or a red number); empty = the whole window. "
              "smallest: the shorter side in pixels, so icons and avatars don't count. what=number counts them.",
              kind="screen", gives=Gives("obraz", "yes_no", "yes"), exits={"yes": "jest obraz", "no": "bez obrazu"},
              at=patch("Ramka, w której szukać", blank=True, optional=True),
              what=choice("Co oddać", {"yes_no": "czy jest (tak/nie)", "number": "ile ich jest"}, "yes_no"),
              smallest=number("Najmniejszy obraz: krótszy bok w pikselach", 80),
              help="Sprawdza, czy w oknie albo w zaznaczonej ramce jest zdjęcie lub rysunek. Nie trzeba mu pokazywać przykładów, bo odróżnia obraz od tekstu, "
                   "przycisków i kolorowych pól po samym wyglądzie.\n\n"
                   "Widzi tylko to, co jest teraz na ekranie, więc przy długim tekście wstaw go w pętlę z „Przewiń”. Żeby nie liczył reklam i logo, zaznacz ramką samą "
                   "kolumnę z tekstem. Ikony i małe awatary pomija, a granicę ustawiasz w pikselach. Może przeoczyć prosty rysunek z kilku równych plam koloru. "
                   "Za pierwszym razem może pobrać z internetu 27 MB, to samo co „Odczytaj tekst”.\n\n"
                   "Przykład: zaznacz ramką tekst rozdziału i za „jest obraz” zapisz stronę do osobnego folderu.")
def has_picture(ctx, at, what, smallest):
    if smallest < 40:
        raise ValueError("smallest must be at least 40 pixels")
    image, place, window = _window_now(ctx)
    frame = _frame(ctx, at, image) if at else place
    piece = pic.crop(image, frame)[0]
    found = look.pictures(piece, smallest)
    if what == "number" or not found:           # samo „czy jest” po znalezieniu zdjęcia nie musi już szukać rysunków
        found = look.pictures(piece, smallest, lambda part: reading.boxes(ctx.settings["home"], part, ctx.progress))
    sizes = ", ".join(f"{w}×{h}" for _, _, w, h in found[:8])
    ctx.show(f"Obrazy: {len(found)} ({sizes})." if found else "Nie ma tu obrazu.")
    ctx.tell(f"pictures: {sizes}" if found else "no picture here")
    ctx.way = "yes" if found else "no"
    big = max(found, key=lambda b: b[2] * b[3], default=None)
    _seen(ctx, image, [frame[0] + big[0], frame[1] + big[1], *big[2:]] if big else frame if at else None, None)
    return len(found) if what == "number" else ctx.way


@MODULE.block("layout", "Rozpoznaj układ", "Tells which of the named layouts (options) the window looks like now: where the text, pictures and panels are, not what they say. "
              "Compares with examples the user saved in the window, without a model. Goes out by the layout, or by unsure when nothing is alike enough. "
              "For one element use recognize, for a page address the browser blocks.",
              kind="screen", graph_only=True, ways="options", exits={"unsure": "nie wiem"},
              gives=Gives("uklad", "record", "answer, best, similarity"),
              outputs={"answer": ("odpowiedź", "text"), "best": ("najbardziej podobny", "text"), "similarity": ("podobieństwo w %", "number")},
              options=items("Układy, każdy w osobnym wierszu"),
              layouts=Field("Nazwa zestawu przykładów", "layouts"),
              at=patch("Ramka, na którą patrzeć", blank=True, optional=True),
              similarity=number("Od ilu procent podobieństwa to ten układ", 50),
              help="Mówi, który z Twoich układów widać teraz w oknie, na przykład stronę główną, listę albo artykuł. Patrzy, gdzie leży tekst, obrazy i kolorowe pola, "
                   "a nie co jest w nich napisane. Każdy układ ma własne wyjście, a gdy nic nie pasuje, makro idzie przez „nie wiem”.\n\n"
                   "Nazwij układy, otwórz w oknie stronę z jednym z nich i kliknij przy nim „Dodaj to, co widać”. Najlepiej dodaj po 3 różne strony na układ, "
                   "przewinięte na samą górę, bo przewinięta strona to już inny układ. Ten sam zestaw działa we wszystkich makrach, które użyją jego nazwy. "
                   "Jeśli dwa układy różnią się tylko napisem, użyj „Odczytaj tekst”.\n\n"
                   "Przykład: układy „strona główna” i „podstrona”. Za „podstrona” makro zbiera tekst, a za „strona główna” klika najpierw pierwszy link.")
def layout(ctx, options, layouts, at, similarity):
    options = _named(options)
    if not 0 <= similarity <= 100:
        raise ValueError("similarity must be from 0 to 100 percent")
    home = ctx.settings["home"]
    image, place, window = _window_now(ctx)
    frame = _frame(ctx, at, image) if at else place
    far = look.compare(home, layouts, options, window, at["box"] if at else None)
    ctx.shared.setdefault("layouts", {})[str(layouts).strip().casefold()] = window
    _seen(ctx, image, frame if at else None, None)
    if not far:
        raise ValueError(f"the layouts {str(layouts).strip()!r} have no examples yet; add them in the block's panel")
    order = sorted(far, key=far.get)
    best, percent = order[0], look.alike(far[order[0]])
    close = len(order) > 1 and far[best] > look.LEAD * far[order[1]]
    sure = percent >= similarity and not close
    lines = [f"{'Układ' if sure else 'Nie wiem. Najbliżej'}: {best}, podobieństwo {percent}%"]
    if percent < similarity:
        lines.append(f"To za mało, próg to {similarity:g}%.")
    elif close:
        lines.append(f"Prawie tak samo podobny jest układ {order[1]}. Pomoże więcej przykładów obu.")
    if order[1:]:
        lines.append("Pozostałe: " + ", ".join(f"{o} {look.alike(far[o])}%" for o in order[1:6]))
    if missing := [o for o in options if o not in far]:
        lines.append("Bez przykładów: " + ", ".join(missing))
    ctx.show("\n".join(lines))
    return {"answer": best if sure else "unsure", "best": best, "similarity": percent}


@MODULE.block("teach_layout", "Zapamiętaj układ", "Saves the window that the layout block last saw in this run as one more example of the given layout.",
              kind="logic", graph_only=True, layouts=Field("Nazwa zestawu przykładów", "layouts", blank=True), answer=text("Który to układ"),
              help="Dodaje ekran, na który ostatnio patrzył klocek „Rozpoznaj układ”, jako kolejny przykład podanego układu. Następnym razem podobny ekran zostanie rozpoznany.\n\n"
                   "Wstaw go za wyjściem „nie wiem”, po pytaniu do Ciebie. Nazwa zestawu musi być taka sama w obu klockach. Każdy układ pamięta 10 ostatnich przykładów, "
                   "a zły przykład usuniesz w panelu.\n\n"
                   "Przykład: „nie wiem”, potem „Zapytaj” z listą układów i linia od odpowiedzi do tego klocka.")
def teach_layout(ctx, layouts, answer):
    window = ctx.shared.get("layouts", {}).pop(str(layouts).strip().casefold(), None)
    if window is None:
        raise ValueError(f"no block has looked at the layouts {str(layouts).strip()!r} since the last example in this run")
    count = look.add(ctx.settings["home"], layouts, answer, window)
    ctx.show(f"Zapamiętane. Przykłady układu {str(answer).strip()}: {count}.")


def _named(options) -> list[str]:
    options = list({str(o).strip().casefold(): str(o).strip() for o in options if str(o).strip()}.values())
    if not options:
        raise ValueError("name at least one layout")
    if "unsure" in (o.casefold() for o in options):
        raise ValueError("a layout can't be named unsure")
    return options


def _seen(ctx, image, frame: list[int], answer):
    if not ctx.quick:
        ctx.shot = desk.take(ctx.settings["home"], ctx.shared, image, frame)
    return answer
