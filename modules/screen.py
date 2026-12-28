"""
modules/screen.py — praca w aplikacjach okienkowych: okno, klik, wklej,
kopiuj, klawisz, przewiń, przeciągnij, czekaj, zapytaj o obraz.

Klocek „Okno” wybiera okno, a dalsze szukają tylko w nim. Element to wycinek
obrazu, nie współrzędne. Gdy go nie widać: poczekaj, wysuń okno, zapytaj
lokalny model, a gdy ten nie jest pewny, człowieka (NeedsSpot).
"""

import dataclasses
import json
import time
from pathlib import Path

import cv2

from engine import blocks
from engine.blocks import (Gives, Module, NeedsSpot, NeedsWindow, choice, flag, items, long_text, model, new_file, number, patch, pattern, spot, text,
                           window)
from engine.secret import has_mark
from modules import _desk as desk
from modules import _picture as pic
from modules._extension import MARK, matches
from modules._portal import parse_chord
from modules.llm import ANSWERS, connect, question

MODULE = Module("screen", "Ekran", uses="mouse")
WAIT = "Ile sekund czekać na element"
LOOSE_WAIT = 3          # tyle czekamy na okno o tym tytule, zanim weźmiemy inne tego samego programu
SETTLE_SEEN = 0.7       # tyle po kliknięciu wystarczy zamiast blocks.SETTLE, gdy element stoi w tym samym miejscu na dwóch zrzutach
REOPEN_WAIT = 15        # okienko otwarte na nowo bywa puste, dopóki program nie skończy tej samej pracy


# --- klocki ---------------------------------------------------------------

@MODULE.block("window", "Okno", "Finds a window by a part of its title or by its app's name and brings it to the front. "
              "The screen blocks after it work only inside this window. Start with it. several: what to do when a few windows fit "
              "(ask the user, take the most recently used one, or the one on a monitor counted from the left). Returns the title.",
              help="Znajduje okno programu i wysuwa je na wierzch. Następne klocki ekranu pracują tylko w nim.\n\n"
                   "Zacznij od niego każde makro, które klika w programie. Wybierz okno z listy, to makro pozna je także po "
                   "zmianie karty. "
                   "Dwa okna tego samego programu: makro zapyta na starcie, zanim ruszy myszą, i zapamięta wybór. Możesz też "
                   "ustawić, że bierze ostatnio używane albo to na wybranym monitorze.\n\n"
                   "Przykład: okno Obsidian, a potem „Wklej tekst”.",
              gives=Gives("okno", "text", "Kokoro TTS - Opera", auto=False),
              kind="screen",
              name=window("Nazwa okna"),
              several=choice("Gdy pasuje kilka okien", {"ask": "zapytaj na starcie i zapamiętaj wybór", "recent": "weź ostatnio używane",
                                                        "monitor": "weź to na wybranym monitorze"}, "ask"),
              monitor=number("Numer monitora od lewej (gdy jeden jest nad drugim: od góry)", 1, when={"several": ["monitor"]}),
              timeout=number("Ile sekund czekać na okno", 10, advanced=True))
def choose_window(ctx, name, several, monitor, timeout):
    wanted, name = name, desk.window_name(name)
    if not name.strip():
        raise ValueError("give a part of the window's title")
    _ask_for_hands(ctx, name)
    start = time.monotonic()
    while (found := desk.find_window(wanted, loose=time.monotonic() - start >= min(timeout, LOOSE_WAIT),
                                         several=several, screen=int(monitor))) is None:
        if time.monotonic() - start >= timeout:
            raise NeedsWindow(name, [w for w in desk.windows() if not desk.is_own(w)], none=True)
        ctx.sleep(0.4)
    ctx.shared.pop("menu", None)
    ctx.shared.pop("chain", None)
    ctx.shared["window"] = {"name": name, "id": found["id"], "title": found["title"], "app": found["app"]}
    if matches(found):
        ctx.shared.pop("tab", None)                 # klocki przeglądarki pracują teraz w tym oknie
    desk.activate(found["id"], always=True)         # zaczynamy bez okienek z poprzedniego razu
    ctx.sleep(0.4)
    ctx.acted()
    _finish(ctx)
    return found["title"]


@MODULE.block("click", "Kliknij", "Clicks an element. at: its red number in the last picture (or {\"x\", \"y\"} in that "
              "picture when it has no number), or {\"place\": [50, 50]}: a fixed place in percent of the window, for things that look different every time, such as a photo. right opens a context menu; click its item with the next click, or with "
              "copy when the item copies something.",
              help="Klika element, który rozpoznaje po wyglądzie, albo stałe miejsce w oknie.\n\n"
                   "Element wskazujesz na zrzucie. Jeśli makro go nie widzi, zapyta Cię, gdzie jest, a z wyjścia „błąd” "
                   "możesz poprowadzić własną drogę. Stałe miejsce wybierz dla rzeczy, które za każdym razem wyglądają "
                   "inaczej, na przykład zdjęć.\n\n"
                   "Przykład: przycisk „Zapisz” albo prawy przycisk na środku zdjęcia.",
              kind="screen",
              at=spot("Element"), button=choice("Jak", {"left": "raz", "double": "dwa razy", "right": "prawym przyciskiem"}, "left"),
              timeout=number(WAIT, 5, advanced=True))
def click(ctx, at, button, timeout):
    x, y = _find(ctx, "at", at, timeout)
    _click(ctx, x, y, button)
    if ctx.shared.get("chain"):
        ctx.shared["chain"][-1]["button"] = button
    _finish(ctx)


@MODULE.block("paste", "Wklej tekst", "Pastes the whole content at once and checks that all of it arrived. at: the field to "
              "click first; without it, pastes where the cursor is. what=image: content is the path of a picture.",
              help="Wkleja cały tekst albo obraz naraz i sprawdza, czy wszystko dotarło.\n\n"
                   "Wskaż pole, w które ma najpierw kliknąć. Bez wskazania wkleja tam, gdzie jest kursor.\n\n"
                   "Przykład: treść {rozdzial} do pola programu, który czyta na głos.",
              kind="screen",
              content=dataclasses.replace(long_text("Treść"), secret=True), at=spot("Pole, w które wkleić", optional=True),
              what=choice("Co to jest", {"text": "tekst", "image": "obraz z pliku"}, "text"),
              replace=flag("Zastąp to, co jest w polu", False),
              check=flag("Sprawdź, czy wkleiła się całość", True, advanced=True),
              keys=text("Skrót wklejania", "ctrl+v", advanced=True), timeout=number(WAIT, 5, advanced=True))
def paste(ctx, content, at, what, replace, check, keys, timeout):
    parse_chord(keys)
    if what == "image":
        source = Path(str(content)).expanduser()
        picture = cv2.imread(str(source)) if source.is_file() else None
        if picture is None:
            raise ValueError(f"cannot read image {content}")
        data, kind = cv2.imencode(".png", picture)[1].tobytes(), "image/png"
    else:
        body = content if isinstance(content, str) else "\n".join(map(str, content)) if isinstance(content, list) else \
            json.dumps(content, ensure_ascii=False)
        if not body:
            raise ValueError("there is nothing to paste: content is empty")
        if has_mark(body):
            return _type_password(ctx, ctx.reveal(body), at, replace, timeout)
        data, kind = body.encode(), "text/plain;charset=utf-8"
    if at:
        _click(ctx, *_find(ctx, "at", at, timeout), "left")
    else:
        _ask_for_hands(ctx)
        _to_front(ctx)
        ctx.settle()
    desk.set_clip(data, kind)
    ctx.sleep(0.15)
    if replace:
        _keys(ctx, "ctrl+a")
    _keys(ctx, keys)
    ctx.sleep(0.3)
    if check and what == "text" and keys == "ctrl+v":       # w terminalu ctrl+c coś by przerwało
        _check_pasted(ctx, body)
        desk.set_clip(data, kind)
    _finish(ctx)


def _type_password(ctx, password: str, at, replace: bool, timeout: float) -> None:
    """Hasło idzie klawiszami, więc nie trafia do schowka ani jego historii. Bez sprawdzania i bez zrzutu po kroku."""
    if at:
        _click(ctx, *_find(ctx, "at", at, timeout), "left")
    else:
        _ask_for_hands(ctx)
        _to_front(ctx)
        ctx.settle()
    if replace:
        _keys(ctx, "ctrl+a")
    ctx.check_stop()
    with _hands(ctx) as device:
        device.type(password)
    ctx.acted()
    ctx.show("Hasło wpisane klawiszami, bez schowka. Nie sprawdzam, czy doszło całe, bo program pokazuje tylko kropki.")


def _check_pasted(ctx, body: str) -> None:
    wanted, arrived = "".join(body.split()), ""
    for pause in (0.3, 1, 2, 4, 8):         # długi tekst wkleja się chwilę
        desk.clear_clip()
        _keys(ctx, "ctrl+a")
        _keys(ctx, "ctrl+c")
        ctx.sleep(pause)
        arrived = "".join(desk.clip_text().split())
        if wanted in arrived:
            _keys(ctx, "ctrl+end")          # samo zaznaczenie mógłby skasować następny klawisz
            return
    _keys(ctx, "ctrl+end")
    if arrived:
        raise ValueError(f"not everything was pasted: {len(arrived)} of {len(wanted)} characters arrived (spaces not counted)")
    ctx.show("Tekst wklejony, ale program nie pozwala go skopiować, więc nie sprawdziłem, czy jest cały.")
    ctx.tell("pasted, but the app doesn't let it be copied back, so it was not checked")


@MODULE.block("copy", "Kopiuj z okna", "Copies and returns the text, or the path of a PNG when an image was copied. at: what to "
              "click to copy, such as a Copy button or a context menu item; without it, presses ctrl+c on the selection. "
              "Waits until the clipboard has the new content.",
              help="Kopiuje z okna i daje skopiowany tekst albo ścieżkę obrazu.\n\n"
                   "Wskaż przycisk „Kopiuj” lub pozycję menu. Bez wskazania naciska ctrl+c na zaznaczeniu. Czeka, aż w "
                   "schowku pojawi się coś nowego.\n\n"
                   "Przykład: kliknij „Kopiuj” w dodatku przeglądarki i zapisz tekst do pliku.",
              gives=Gives("schowek", "text", "Rozdział 1. …"),
              kind="screen",
              at=spot("Co kliknąć (puste = Ctrl+C na zaznaczeniu)", optional=True),
              image_file=new_file("Obraz zapisz jako (puste = folder silnika)", optional=True),
              keys=text("Skrót kopiowania", "ctrl+c", advanced=True),
              wait=number("Ile sekund czekać na schowek", 10, advanced=True), timeout=number(WAIT, 5, advanced=True))
def copy(ctx, at, image_file, keys, wait, timeout):
    parse_chord(keys)
    target = Path(image_file).expanduser() if image_file else None
    if target and not target.is_absolute():
        raise ValueError(f"path must be a full path, got {image_file}")
    if target and target.exists():
        ctx.need_consent("overwrite", str(target))
    place = _find(ctx, "at", at, timeout) if at else _ask_for_hands(ctx)
    if not at:
        _to_front(ctx)
        ctx.settle()
    before = None if desk.is_image(desk.clip_types()) else desk.clip_text()
    desk.clear_clip()           # dzięki temu ta sama treść drugi raz też jest nowa
    if place:
        _click(ctx, *place, "left")
    else:
        _keys(ctx, keys)
    end = time.monotonic() + wait
    while not any(types := desk.clip_types()):
        if time.monotonic() >= end:
            if before:
                desk.set_clip(before.encode())
            raise ValueError(f"nothing was copied within {wait:g} s" + ("" if at else "; is anything selected?"))
        ctx.sleep(0.2)
    if desk.is_image(types):
        data = desk.clip_image()
        out = desk.new_picture(ctx.settings["home"], data) if target is None else str(target)
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            ctx.journal("copied image", out)
    else:
        out = desk.clip_text()
    _finish(ctx)
    return out


@MODULE.block("key", "Klawisz", "Presses a key or a shortcut, such as enter, ctrl+a or alt+f4.",
              help="Naciska klawisz albo skrót, jeden lub kilka razy.\n\n"
                   "Skróty często są pewniejsze niż klikanie, bo nie zależą od wyglądu okna.\n\n"
                   "Przykład: ctrl+pagedown przechodzi do następnej karty.",
              kind="screen",
              keys=text("Klawisz albo skrót, np. ctrl+a"), times=number("Ile razy", 1))
def key(ctx, keys, times):
    parse_chord(keys)
    _ask_for_hands(ctx)
    _to_front(ctx)
    ctx.settle()
    for _ in range(max(1, int(times))):
        ctx.check_stop()
        _keys(ctx, keys)
        ctx.sleep(0.05)
    _finish(ctx)


@MODULE.block("scroll", "Przewiń", "Scrolls down or up. at: the element to scroll over; without it, the middle of the window.",
              help="Przewija okno w dół albo w górę.\n\n"
                   "Gdy w oknie jest kilka przewijanych części, wskaż element w tej właściwej. „Rozpoznaj” potrafi przewijać "
                   "samo, gdy czegoś szuka.\n\n"
                   "Przykład: w dół o 5, żeby odsłonić podpis pod zdjęciem.",
              kind="screen", direction=choice("Kierunek", {"down": "w dół", "up": "w górę"}, "down"),
              amount=number("Ile obrotów kółka", 5), at=spot("Nad czym (puste = środek okna)", optional=True),
              timeout=number(WAIT, 5, advanced=True))
def scroll(ctx, direction, amount, at, timeout):
    if at:
        x, y = _find(ctx, "at", at, timeout)
    else:
        _ask_for_hands(ctx)
        _to_front(ctx)
        ctx.settle()
        rx, ry, rw, rh = _window(ctx)
        x, y = rx + rw // 2, ry + rh // 2
    with _hands(ctx) as device:
        device.move(x, y)
        ctx.sleep(0.05)
        device.scroll(int(abs(amount)) * (1 if direction == "down" else -1))
    ctx.acted()
    _finish(ctx, park=False)


@MODULE.block("drag", "Przeciągnij", "Drags from one element to another with the left button, e.g. to select text or move "
              "something. start and end work like at in click.",
              help="Przeciąga lewym przyciskiem od jednego elementu do drugiego.\n\n"
                   "Nadaje się do zaznaczania tekstu, przesuwania suwaków i przenoszenia rzeczy.\n\n"
                   "Przykład: przeciągnij plik z listy do pola wysyłania.",
              kind="screen",
              start=spot("Skąd"), end=spot("Dokąd"), timeout=number(WAIT, 5, advanced=True))
def drag(ctx, start, end, timeout):
    first = _find(ctx, "start", start, timeout)
    second = _find(ctx, "end", end, timeout)
    with _hands(ctx) as device:
        device.drag(*first, *second)
    ctx.acted()
    _finish(ctx)


@MODULE.block("wait_for", "Czekaj na element", "Waits for something on the screen, without using a model. until: appears; "
              "gone; enabled (a greyed-out button, pointed at while it is grey, becomes active); still (nothing in the "
              "window moves any more, at is not needed).",
              help="Czeka, aż element na ekranie się pojawi, zniknie albo uaktywni, lub aż obraz przestanie się zmieniać.\n\n"
                   "Nie używa modelu, więc sprawdza często i prawie nic nie kosztuje. Gdy czas minie, klocek kończy się "
                   "błędem.\n\n"
                   "Przykład: czekaj, aż przycisk „Generuj” znowu będzie aktywny.",
              kind="wait",
              until=choice("Aż", {"appears": "element się pojawi", "gone": "element zniknie", "enabled": "wyszarzony element się uaktywni",
                                  "still": "obraz się uspokoi"}, "appears"),
              at=spot("Element", optional=True, when={"until": ["appears", "gone", "enabled"]}),
              timeout=number("Najdłużej ile sekund", 60))
def wait_for(ctx, until, at, timeout):
    if until != "still" and not at:
        raise ValueError(f"until={until} needs at: the element to watch")
    if until != "still" and "place" in at:
        raise ValueError("wait_for needs an element it can recognise, not a fixed place")
    _ask_for_hands(ctx)
    if ctx.single:
        _to_front(ctx)
    ctx.settle()                            # przycisk szarzeje chwilę po kliknięciu
    started, parked, before, calm, late = time.monotonic(), False, None, 0, False
    while True:
        image = desk.view(ctx.shared)
        if until == "still":
            now = pic.crop(image, desk.clip(desk.area(ctx.shared), image))[0]
            same = before is not None and before.shape == now.shape and (cv2.absdiff(before, now).max(axis=2) > 12).mean() < 0.002
            calm, before = calm + 1 if same else 0, now
            done = calm >= 2
        else:
            hit = desk.look(ctx.settings["home"], ctx.shared, at, image)
            seen = hit["found"] or "ambiguous" in hit.get("reason", "")
            shade = "shade" in hit.get("reason", "")
            done = {"appears": hit["found"], "gone": not seen and not shade, "enabled": shade}[until]
        if done:
            break
        waited = time.monotonic() - started
        if waited > timeout:
            raise ValueError(f"waited {timeout:g} s, but " + {"appears": "the element did not appear", "gone": "the element is still there",
                             "enabled": "the element did not become active", "still": "the picture kept changing"}[until])
        if not parked and waited > 1:       # podświetlenie pod myszą zmienia wygląd elementu
            parked = True
            _park(ctx)
        ctx.progress(f"czeka {waited:.0f} s")
        late = until != "still"
        ctx.sleep(0.3 if waited < 20 else 1 if waited < 120 else 3)
    if late:
        ctx.acted()                         # coś się właśnie zmieniło i może jeszcze jechać
    _finish(ctx, settle=False)


@MODULE.block("pattern", "Wzorzec", "Remembers how a place looks, e.g. the author's name, for recognize blocks later. at: a frame "
              "{x, y, w, h} on the last picture (or a red number) tightly around the text. source=now: takes what is there when "
              "the macro gets here, so it works for any author; marked: always the text you framed. beside: an element that looks "
              "the same on every page, such as a button near the name; the place is then found by it. Before a loop the "
              "pattern stays the same, inside it is new every round.",
              help="Zapamiętuje, jak wygląda miejsce w oknie, żeby „Rozpoznaj” mogło je potem porównać.\n\n"
                   "Zaznacz ramką ciasno sam napis. Jeśli po przewinięciu lub zmianie strony napis się przesuwa, wskaż też "
                   "„Stały element obok”.\n\n"
                   "Przykład: nazwisko autora pierwszego zdjęcia, z ikoną profilu jako stałym elementem.",
              gives=Gives("wzorzec", "pattern", "wygląd nazwy autora"), kind="screen",
              at=patch("Co zapamiętać"),
              source=choice("Skąd", {"now": "z ekranu, w trakcie makra", "marked": "z ramki, zawsze to samo"}, "now"),
              beside=spot("Stały element obok (zalecany: po nim znajdzie miejsce po przewinięciu)", optional=True),
              timeout=number(WAIT, 5, advanced=True))
def make_pattern(ctx, at, source, beside, timeout):
    home = ctx.settings["home"]
    page, box = pic.load(str(desk.anchor_file(home, at["page"]))), at["box"]
    framed = pic.whole_word(page, box)
    text = framed is not None and framed[1] > 0     # w ramce był napis, a nie zdjęcie albo ikona
    whole = text and not pic.cut_off(page, box)
    if beside and "place" in beside:
        raise ValueError("beside needs an element it can recognise, not a fixed place")
    away = None
    if beside:
        there = pic.locate(page, str(desk.anchor_file(home, beside["anchor"])))
        if not there["found"]:
            raise ValueError("the element beside is not on the picture with the frame; mark both on the same view")
        away = [box[0] - there["box"][0], box[1] - there["box"][1]]
    if source == "now":
        _ask_for_hands(ctx)
        _to_front(ctx)
        _calm(ctx)
        if beside:
            _find(ctx, "beside", beside, timeout)
        image = desk.view(ctx.shared)
        wx, wy, ww, wh = desk.clip(desk.area(ctx.shared), image)
        page = pic.crop(image, [wx, wy, ww, wh])[0]
        if beside:
            hit = desk.look(home, ctx.shared, beside, image)
            if not hit["found"]:
                raise ValueError("the element beside is no longer visible")
            box = [hit["box"][0] - wx + away[0], hit["box"][1] - wy + away[1], *box[2:]]
        if box[0] < 0 or box[1] < 0 or box[0] + box[2] > ww or box[1] + box[3] > wh:
            raise ValueError("the place to remember is outside the window; scroll first")
    word = pic.whole_word(page, box)
    if word is None:
        raise ValueError("there is nothing to remember in this place")
    if source == "now" and (text and not word[1] or whole and pic.cut_off(page, box)):
        ctx.shot = desk.take(home, ctx.shared, image, [wx + box[0], wy + box[1], *box[2:]])
        raise ValueError("the framed text is not in this place now, the page is probably scrolled differently. "
                         "Set beside to something that looks the same on every page and moves with the text")
    (x, y, w, h), margin = word
    name = desk.keep(home, page[y:y + h, x:x + w])
    _finish(ctx, park=False)
    return {"pattern": name, "margin": margin, "beside": beside or None,
            "away": [away[0] + x - box[0], away[1] + y - box[1]] if beside else None}


@MODULE.block("recognize", "Rozpoznaj", "Checks whether the window shows the same thing as a pattern, without a model. Returns yes, "
              "no, or not_visible when the pattern has beside and that element is not on the screen. Without beside it looks in "
              "the whole window and can't tell another author from a name that is not visible. Never stops the macro: use "
              "if with it, e.g. not_equals yes and break inside.",
              help="Porównuje okno z wzorcem i wychodzi przez „to samo”, „inne” albo „nie widać”.\n\n"
                   "Zgodność mówi, jak bardzo musi pasować: gdy łapie za dużo, podnieś ją. Bez stałego elementu przy wzorcu "
                   "szuka w całym oknie, więc podobny napis gdzie indziej może go zmylić. „Wypróbuj na oknie” pokaże procent.\n\n"
                   "Przykład: wyjście „inne” poprowadź do „przerwij”, a pętla skończy się na innym autorze.",
              exits={"yes": "to samo", "no": "inne", "not_visible": "nie widać"}, gives=Gives("rozpoznane", "text", "yes"), kind="screen",
              pattern=pattern("Wzorzec, np. {wzorzec}"),
              scroll=number("Ile razy najwyżej przewinąć w dół, gdy nie widać (potem wraca)", 0),
              timeout=number("Ile sekund czekać, aż się pojawi", 3, advanced=True),
              similarity=number("Od ilu procent zgodności to jest to samo", pic.SAME_LOOK))
def recognize(ctx, pattern, scroll, timeout, similarity):
    if not 1 <= similarity <= 100:
        raise ValueError("similarity must be from 1 to 100")
    home, beside = ctx.settings["home"], pattern.get("beside")
    wanted = pic.load(str(desk.anchor_file(home, pattern["pattern"])))
    _ask_for_hands(ctx)
    _to_front(ctx)
    _park(ctx)
    scrolled, best, seen = 0, 0, None
    while True:
        image = _calm(ctx)                  # zaraz po zmianie karty widać jeszcze poprzednią
        started, answer = time.monotonic(), None
        while True:
            image = desk.view(ctx.shared) if image is None else image
            region = desk.clip(desk.area(ctx.shared), image)
            if beside:
                region = _near(home, ctx.shared, pattern, wanted, region, image)
            alike, place = pic.same_look(pic.crop(image, region)[0], wanted, pattern["margin"]) if region else (0, None)
            if seen is None or alike > best:
                best, seen = alike, (image, place and [region[0] + place[0], region[1] + place[1], *place[2:]])
            answer = "yes" if alike >= similarity else "no" if region else "not_visible"
            if answer == "yes" or time.monotonic() - started >= (min(timeout, 1) if beside and region else timeout):
                break
            image = None
            ctx.sleep(0.3)
        if answer == "yes" or beside and region or scrolled >= scroll or not _wheel(ctx, 1):
            break
        scrolled += 1
    if scrolled:
        _wheel(ctx, -scrolled)
    ctx.show({"yes": "To samo", "no": "Co innego", "not_visible": "Nie widać elementu obok"}[answer] +
             ("." if answer == "not_visible" else f": zgodność {best}%, a próg to {similarity:g}%."))
    ctx.tell(f"similarity {best}%, needed {similarity:g}%" + (", the best place is in a green frame" if seen[1] else ""))
    if not ctx.quick:                       # w oknie widać, co wzięliśmy za wzorzec
        ctx.shot = desk.take(home, ctx.shared, *seen)
    return answer


@MODULE.block("ask_image", "Zapytaj o obraz", "The local model looks at the window and answers a question about it. Good for "
              "checking a result inside a macro. answer works like in local_model.",
              help="Lokalny model patrzy na okno i odpowiada na pytanie o to, co widać.\n\n"
                   "Wolniejsze niż porównanie obrazów, ale rozumie treść. Przy odpowiedzi tak/nie klocek ma dwa wyjścia. "
                   "Potrzebuje modelu, który przyjmuje obrazy.\n\n"
                   "Przykład: „Czy na zdjęciu jest pies?”.",
              gives=Gives("odpowiedz", "text", "yes"),
              kind="model",
              prompt=long_text("Pytanie"), answer=choice("Rodzaj odpowiedzi", ANSWERS, "yes_no"),
              options=items("Możliwe odpowiedzi albo nazwy pól", optional=True, when={"answer": ["one_of", "fields"]}),
              model=model("Model (puste = załadowany)"),
              thinking=flag("Pozwól modelowi najpierw pomyśleć (wolniej)", False),
              timeout=number("Limit czasu w sekundach", 120, advanced=True), url=text("Adres serwera (puste = znajdź sam)", "", advanced=True))
def ask_image(ctx, prompt, answer, options, model, thinking, timeout, url):
    _ask_for_hands(ctx)
    if ctx.single:
        _to_front(ctx)
    ctx.settle()
    ctx.shot = desk.take(ctx.settings["home"], ctx.shared)
    picture = _small(pic.load(str(desk.shot_file(ctx.settings["home"], ctx.shot))))
    return question(ctx, prompt, answer, options, model, thinking, timeout, url, [picture])


# --- wzorce ---------------------------------------------------------------

def _near(home: str, shared: dict, pattern: dict, wanted, window: list[int], image) -> list[int] | None:
    """Miejsce obok stałego elementu, w którym ma być wzorzec. None: nie widać go w całości."""
    hit = desk.look(home, shared, pattern["beside"], image)
    if not hit["found"]:
        return None
    x, y = hit["box"][0] + pattern["away"][0], hit["box"][1] + pattern["away"][1]
    h, w = wanted.shape[:2]
    wx, wy, ww, wh = window
    if y < wy or y + h > wy + wh or x < wx or x + w > wx + ww:
        return None
    x0, y0 = max(wx, x - 40), max(wy, y - 6)
    return [x0, y0, min(wx + ww, x + w + 40) - x0, min(wy + wh, y + h + 6) - y0]


def _calm(ctx, longest: float = 3):
    """Czeka, aż obraz okna się uspokoi, najwyżej kilka sekund. Zwraca ostatni zrzut."""
    before, end = None, time.monotonic() + longest
    ctx.sleep(0.3)
    while time.monotonic() < end:
        image = desk.view(ctx.shared)
        now = pic.crop(image, desk.clip(desk.area(ctx.shared), image))[0]
        if before is not None and before.shape == now.shape and (cv2.absdiff(before, now).max(axis=2) > 12).mean() < 0.002:
            break
        before = now
        ctx.sleep(0.2)
    return image


def _wheel(ctx, turns: int) -> bool:
    """Kółko nad środkiem okna. Zwraca, czy coś się przesunęło."""
    image = desk.view(ctx.shared)
    x, y, w, h = region = desk.clip(desk.area(ctx.shared), image)
    with _hands(ctx) as device:
        device.move(x + w // 2, y + h // 2)
        ctx.sleep(0.05)
        device.scroll(turns)
    _calm(ctx)
    _park(ctx)
    now = desk.view(ctx.shared)
    return bool((cv2.absdiff(pic.crop(image, region)[0], pic.crop(now, region)[0]).max(axis=2) > 12).mean() > 0.002)


# --- wspólne --------------------------------------------------------------

def _ask_for_hands(ctx, name: str = "") -> None:
    """Jedna zgoda na uruchomienie: mysz, klawiatura i zrzuty okna."""
    if str(ctx.shared.get("tab", "")).startswith(MARK):
        ctx.shared.pop("tab")                       # mysz i skróty zmieniają kartę, więc potem liczy się ta, którą widać
    ctx.need_consent("screen", name or ctx.shared.get("window", {}).get("name", ""))


def _hands(ctx):
    return desk.hands.use(ctx.macro, ctx.stop)


def _keys(ctx, chord: str) -> None:
    ctx.check_stop()
    with _hands(ctx):
        desk.hands.key(chord)
    ctx.acted()


def _click(ctx, x: float, y: float, button: str) -> None:
    ctx.check_stop()
    with _hands(ctx) as device:
        device.move(x, y)
        time.sleep(0.08)
        device.click("right" if button == "right" else "left", 2 if button == "double" else 1)
    ctx.acted()
    ctx.sleep(0.15)
    if button == "right":
        ctx.shared["menu"] = True           # menu wychodzi poza okno, więc następny zrzut jest szerszy
    else:
        ctx.shared.pop("menu", None)


def _window(ctx) -> list[int]:
    """Gdzie jest okno, bez robienia zrzutu."""
    with _hands(ctx) as device:
        size = device.size
    return desk.clip(desk.area(ctx.shared), size)


def _park(ctx) -> None:
    """Odsuwa mysz w róg okna: podświetlony przycisk wygląda inaczej niż na wycinku."""
    if ctx.shared.get("menu") or not ctx.allowed("screen"):
        return
    try:
        x, y, w, h = _window(ctx)
        with _hands(ctx) as device:
            device.move(x + w - 4, y + h - 4)
    except ValueError:
        pass


def _to_front(ctx) -> bool:
    """Przy pracy krok po kroku okno makr bywa na wierzchu. Zwraca, czy okno programu straciło przez to fokus."""
    if ctx.single and ctx.by == "user" and ctx.shared.get("window"):
        desk.area(ctx.shared)
        if desk.activate(ctx.shared["window"]["id"]):
            ctx.sleep(0.35)
            return True
    return False


def _finish(ctx, park: bool = True, settle: bool = True) -> None:
    if ctx.quick:
        return
    if park:
        _park(ctx)
    if not ctx.single:
        return
    image = desk.view(ctx.shared)
    end = time.monotonic() + (2.5 if settle else 0)
    while time.monotonic() < end:           # obraz po kroku ma pokazywać skutek, nie środek animacji
        ctx.sleep(0.2)
        now = desk.view(ctx.shared)
        region = desk.clip(desk.area(ctx.shared), now)
        moved = (cv2.absdiff(pic.crop(image, region)[0], pic.crop(now, region)[0]).max(axis=2) > 12).mean()
        image = now
        if moved < 0.002:
            break
    ctx.shot = desk.take(ctx.settings["home"], ctx.shared, image)


def _find(ctx, field: str, at: dict, timeout: float) -> tuple[float, float]:
    """Punkt do kliknięcia albo NeedsSpot."""
    _ask_for_hands(ctx)
    covered = _to_front(ctx)
    home, chain = ctx.settings["home"], ctx.shared.setdefault("chain", [])
    recording = ctx.single and ctx.by == "user"
    started, parked, raised, replayed = time.monotonic(), False, False, False
    if "place" in at:
        ctx.settle()
    changed, before, missed = ctx.shared.get("acted", 0), None, False
    while True:
        taken = time.time()
        # menu zwykle mieści się na monitorze okna; gdy go tam nie widać, bierzemy cały pulpit
        image = None if "place" in at and ctx.shared.get("window") else desk.view(ctx.shared, near=not missed)
        hit = desk.look(home, ctx.shared, at, image)
        if hit["found"]:
            here, age = (hit["x"], hit["y"]), taken - changed
            still = before is not None and max(abs(a - b) for a, b in zip(here, before)) <= 2
            if "place" in at or age >= blocks.SETTLE or still and age >= SETTLE_SEEN or time.monotonic() - started > timeout:
                break
            before = here                   # program może jeszcze rysować: sprawdzamy, czy element już stoi
            ctx.sleep(min(0.1, blocks.SETTLE))
            continue
        changed, before, missed = time.time(), None, True
        waited = time.monotonic() - started
        if covered and chain and not replayed and waited > 0.8:
            # klik w okno makr zamknął menu albo dymek: otwórz je tak samo jak przed chwilą
            replayed = True
            _replay(ctx, chain)
            started, timeout = time.monotonic(), max(timeout, REOPEN_WAIT)
            continue
        if waited > timeout:
            if (guess := None if ctx.single else _guess(ctx, at, image)) is not None:
                return guess
            shot = desk.take(home, ctx.shared, image)
            ctx.shot = shot
            raise NeedsSpot(field, f"can't find the element: {hit['reason']}", shot)
        if not parked and waited > 0.6:
            parked = True
            _park(ctx)
        elif not raised and waited > 1.5 and ctx.shared.get("window") and not ctx.shared.get("menu"):
            raised = True
            desk.activate(ctx.shared["window"]["id"])
        ctx.sleep(0.3)
    if recording:
        ctx.shared["chain"] = [*(chain if replayed else []), {"at": at}][-6:]
    return hit["x"], hit["y"]


def _replay(ctx, chain: list[dict]) -> None:
    for step in chain:
        end = time.monotonic() + REOPEN_WAIT
        while time.monotonic() < end:
            hit = desk.look(ctx.settings["home"], ctx.shared, step["at"], desk.view(ctx.shared))
            if hit["found"]:
                _click(ctx, hit["x"], hit["y"], step.get("button", "left"))
                ctx.sleep(0.4)
                break
            ctx.sleep(0.2)


# --- pomoc lokalnego modelu -----------------------------------------------

def _small(image) -> bytes:
    scale = desk._scale(image.shape[1])
    if scale > 1:
        image = cv2.resize(image, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".png", image)[1].tobytes()


def _guess(ctx, at: dict, image) -> tuple[float, float] | None:
    """Lokalny model wskazuje numer elementu, a drugie pytanie sprawdza, czy to na pewno ten."""
    home = ctx.settings["home"]
    ctx.progress("element wygląda inaczej, pytam lokalny model")
    try:
        server = connect(ctx, "", 60)
        name = server.pick("")
        if server.sees(name) is False:
            return None
        shot = desk.take(home, ctx.shared, image)
        wanted = pic.load(str(desk.anchor_file(home, at["anchor"])))
        said = server.ask(name, "The first picture is a small part of an app window from an earlier day. The second picture is the "
                          "window now, with red numbers on its elements. Which number marks the same button, field or text? "
                          "Answer with the number only, or 0 if it is not there or you are not sure.", False,
                          [_small(wanted), desk.marked(home, shot).read_bytes()])
        number = int(said) if said.isdigit() else 0
        info = json.loads(desk.shot_file(home, shot).with_suffix(".json").read_text())
        if not 1 <= number <= len(info["elements"]):
            return None
        x, y, w, h = info["elements"][number - 1]
        piece = pic.load(str(desk.shot_file(home, shot)))[max(0, y - 10):y + h + 10, max(0, x - 10):x + w + 10]
        if question(ctx, "Do both pictures show the same control of an app: the same text or icon, with the same purpose? A different "
                    "color or size is fine. If you are not sure, answer no.", "yes_no", [], name, False, 60, server.url,
                    [_small(wanted), _small(piece)]) != "yes":
            return None
        found = desk.pin(home, number, shot)
    except ValueError:              # brak serwera albo niepewna odpowiedź: zapytamy człowieka
        return None
    ctx.shared.setdefault("variants", {}).setdefault(at["anchor"], []).append(found["anchor"])
    ctx.show("Element wyglądał inaczej niż na wycinku. Wskazał go lokalny model.")
    ctx.journal("element chosen by the local model", found["anchor"])
    return info["region"][0] + x + w // 2, info["region"][1] + y + h // 2


def picture(home: str, shared: dict) -> str | None:
    """Obraz okna na koniec uruchomienia albo do pytania; bez niego też da się żyć."""
    try:
        if not shared.get("window"):
            return None
        time.sleep(min(blocks.SETTLE, max(0, blocks.SETTLE - (time.time() - shared.get("acted", 0)))))     # skutek ostatniego kroku
        return desk.take(home, shared)
    except Exception:
        return None

