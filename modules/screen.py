"""
modules/screen.py — praca w aplikacjach okienkowych: okno, klik, wklej,
kopiuj, klawisz, przewiń, przeciągnij, czekaj, zapytaj o obraz.

Klocek „Okno” wybiera okno, a dalsze szukają tylko w nim. Element to wycinek
obrazu, nie współrzędne. Gdy go nie widać: poczekaj, wysuń okno, zapytaj
lokalny model, a gdy ten nie jest pewny, człowieka (NeedsSpot).
"""

import json
import time
from pathlib import Path

import cv2

from engine.blocks import (Gives, Module, NeedsSpot, NeedsWindow, choice, flag, items, long_text, model, new_file, number, spot, text,
                           window)
from modules import _desk as desk
from modules import _picture as pic
from modules._portal import parse_chord
from modules.llm import ANSWERS, connect, question

MODULE = Module("screen", "Ekran")
WAIT = "Ile sekund czekać na element"
LOOSE_WAIT = 3          # tyle czekamy na okno o tym tytule, zanim weźmiemy inne tego samego programu
REOPEN_WAIT = 15        # okienko otwarte na nowo bywa puste, dopóki program nie skończy tej samej pracy


# --- klocki ---------------------------------------------------------------

@MODULE.block("window", "Okno", "Finds a window by a part of its title or by its app's name and brings it to the front. "
              "The screen blocks after it work only inside this window. Start with it. Returns the title.",
              gives=Gives("okno", "text", "Kokoro TTS - Opera", auto=False),
              kind="screen",
              name=window("Nazwa okna"), timeout=number("Ile sekund czekać na okno", 10, advanced=True))
def choose_window(ctx, name, timeout):
    wanted, name = name, desk.window_name(name)
    if not name.strip():
        raise ValueError("give a part of the window's title")
    _ask_for_hands(ctx, name)
    start = time.monotonic()
    while (found := desk.find_window(wanted, loose=time.monotonic() - start >= min(timeout, LOOSE_WAIT))) is None:
        if time.monotonic() - start >= timeout:
            raise NeedsWindow(name, [w for w in desk.windows() if not w["title"].startswith(desk.OWN_TITLE)], none=True)
        ctx.sleep(0.4)
    ctx.shared.pop("menu", None)
    ctx.shared.pop("chain", None)
    ctx.shared["window"] = {"name": name, "id": found["id"], "title": found["title"]}
    desk.activate(found["id"], always=True)         # zaczynamy bez okienek z poprzedniego razu
    ctx.sleep(0.4)
    _finish(ctx)
    return found["title"]


@MODULE.block("click", "Kliknij", "Clicks an element. at: its red number in the last picture (or {\"x\", \"y\"} in that "
              "picture when it has no number), or {\"place\": [50, 50]}: a fixed place in percent of the window, for things that look different every time, such as a photo. right opens a context menu; click its item with the next click, or with "
              "copy when the item copies something.", kind="screen",
              at=spot("Element"), button=choice("Jak", {"left": "raz", "double": "dwa razy", "right": "prawym przyciskiem"}, "left"),
              timeout=number(WAIT, 5, advanced=True))
def click(ctx, at, button, timeout):
    x, y = _find(ctx, "at", at, timeout)
    _click(ctx, x, y, button)
    if ctx.shared.get("chain"):
        ctx.shared["chain"][-1]["button"] = button
    _finish(ctx)


@MODULE.block("paste", "Wklej tekst", "Pastes the whole content at once and checks that all of it arrived. at: the field to "
              "click first; without it, pastes where the cursor is. what=image: content is the path of a picture.", kind="screen",
              content=long_text("Treść"), at=spot("Pole, w które wkleić", optional=True),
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
        data, kind = body.encode(), "text/plain;charset=utf-8"
    if at:
        _click(ctx, *_find(ctx, "at", at, timeout), "left")
    else:
        _ask_for_hands(ctx)
        _to_front(ctx)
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


@MODULE.block("key", "Klawisz", "Presses a key or a shortcut, such as enter, ctrl+a or alt+f4.", kind="screen",
              keys=text("Klawisz albo skrót, np. ctrl+a"), times=number("Ile razy", 1))
def key(ctx, keys, times):
    parse_chord(keys)
    _ask_for_hands(ctx)
    _to_front(ctx)
    for _ in range(max(1, int(times))):
        ctx.check_stop()
        _keys(ctx, keys)
        ctx.sleep(0.05)
    _finish(ctx)


@MODULE.block("scroll", "Przewiń", "Scrolls down or up. at: the element to scroll over; without it, the middle of the window.",
              kind="screen", direction=choice("Kierunek", {"down": "w dół", "up": "w górę"}, "down"),
              amount=number("Ile obrotów kółka", 5), at=spot("Nad czym (puste = środek okna)", optional=True),
              timeout=number(WAIT, 5, advanced=True))
def scroll(ctx, direction, amount, at, timeout):
    if at:
        x, y = _find(ctx, "at", at, timeout)
    else:
        _ask_for_hands(ctx)
        _to_front(ctx)
        rx, ry, rw, rh = desk.clip(desk.area(ctx.shared), pic.grab())
        x, y = rx + rw // 2, ry + rh // 2
    with _hands(ctx) as device:
        device.move(x, y)
        ctx.sleep(0.05)
        device.scroll(int(abs(amount)) * (1 if direction == "down" else -1))
    _finish(ctx, park=False)


@MODULE.block("drag", "Przeciągnij", "Drags from one element to another with the left button, e.g. to select text or move "
              "something. start and end work like at in click.", kind="screen",
              start=spot("Skąd"), end=spot("Dokąd"), timeout=number(WAIT, 5, advanced=True))
def drag(ctx, start, end, timeout):
    first = _find(ctx, "start", start, timeout)
    second = _find(ctx, "end", end, timeout)
    with _hands(ctx) as device:
        device.drag(*first, *second)
    _finish(ctx)


@MODULE.block("wait_for", "Czekaj na element", "Waits for something on the screen, without using a model. until: appears; "
              "gone; enabled (a greyed-out button, pointed at while it is grey, becomes active); still (nothing in the "
              "window moves any more, at is not needed).", kind="wait",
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
    started, parked, before, calm, hit = time.monotonic(), False, None, 0, {}
    while True:
        image = pic.grab()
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
        ctx.sleep(0.3 if waited < 20 else 1 if waited < 120 else 3)
    _finish(ctx, settle=False)


@MODULE.block("ask_image", "Zapytaj o obraz", "The local model looks at the window and answers a question about it. Good for "
              "checking a result inside a macro. answer works like in local_model.",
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
    ctx.shot = desk.take(ctx.settings["home"], ctx.shared)
    picture = _small(pic.load(str(desk.shot_file(ctx.settings["home"], ctx.shot))))
    return question(ctx, prompt, answer, options, model, thinking, timeout, url, [picture])


# --- wspólne --------------------------------------------------------------

def _ask_for_hands(ctx, name: str = "") -> None:
    """Jedna zgoda na uruchomienie: mysz, klawiatura i zrzuty okna."""
    ctx.need_consent("screen", name or ctx.shared.get("window", {}).get("name", ""))


def _hands(ctx):
    return desk.hands.use(ctx.macro, ctx.stop)


def _keys(ctx, chord: str) -> None:
    ctx.check_stop()
    with _hands(ctx):
        desk.hands.key(chord)


def _click(ctx, x: float, y: float, button: str) -> None:
    ctx.check_stop()
    with _hands(ctx) as device:
        device.move(x, y)
        time.sleep(0.08)
        device.click("right" if button == "right" else "left", 2 if button == "double" else 1)
    ctx.sleep(0.15)
    if button == "right":
        ctx.shared["menu"] = True           # menu wychodzi poza okno, więc następny zrzut jest szerszy
    else:
        ctx.shared.pop("menu", None)


def _park(ctx) -> None:
    """Odsuwa mysz w róg okna: podświetlony przycisk wygląda inaczej niż na wycinku."""
    if ctx.shared.get("menu") or not ctx.allowed("screen"):
        return
    try:
        x, y, w, h = desk.clip(desk.area(ctx.shared), pic.grab())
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
    image = pic.grab()
    end = time.monotonic() + (2.5 if settle else 0)
    while time.monotonic() < end:           # obraz po kroku ma pokazywać skutek, nie środek animacji
        ctx.sleep(0.2)
        now = pic.grab()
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
    while True:
        image = pic.grab()
        hit = desk.look(home, ctx.shared, at, image)
        if hit["found"]:
            break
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
            hit = desk.look(ctx.settings["home"], ctx.shared, step["at"])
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
        return desk.take(home, shared) if shared.get("window") else None
    except Exception:
        return None

