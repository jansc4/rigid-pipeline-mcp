"""
modules/_desk.py — pulpit dla klocków ekranowych: okna (KWin), zrzuty,
kotwice, mysz z klawiaturą i schowek.

Szukanie obrazu jest w _picture.py, a sterowanie w _portal.py. Tutaj jest to,
co trzyma się między krokami: wybrane okno siedzi w ctx.shared, a jedna
sesja sterowania służy wielu krokom.

Zrzut (shot): shots/<id>.png z opisem w <id>.json. Kotwica: anchors/<skrót>.png,
w makrze zapisana jako {"anchor": "<skrót>.png", "dx": 0, "dy": 0}
(near: wycinek pokazuje sąsiada pola, nie samo pole; outside: element jest poza oknem, np. w menu).
"""

import fcntl
import hashlib
import json
import re
import secrets
import subprocess
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np
from jeepney import DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

from engine.blocks import NeedsWindow
from modules import _picture as pic
from modules._escape import EscapeKey
from modules._kwin import layout
from modules._kwin import look as pointer
from modules._portal import PortalInput, state_dir

KEEP_SHOTS = 60
AROUND = 350            # menu i dymki wychodzą poza okno najwyżej o tyle
IDLE = 20               # po tylu sekundach bez ruchu oddajemy mysz
SHOT_ID = re.compile(r"[0-9a-f]{16}")
ANCHOR = re.compile(r"[0-9a-f]{16}\.png")
OWN_TITLE = "Makra (Rigid Pipeline)"        # <title> w engine/web/index.html


# --- okna -----------------------------------------------------------------

def _kwin(path: str, interface: str, method: str, signature: str, body: tuple):
    try:
        with open_dbus_connection(bus="SESSION") as bus:
            address = DBusAddress(path, "org.kde.KWin", interface)
            return unwrap_msg(bus.send_and_get_reply(new_method_call(address, method, signature, body), timeout=5))
    except Exception as e:
        raise ValueError(f"can't reach the KDE window manager: {e}") from None


def clean(title: str) -> str:
    """Tytuł bez niewidocznych znaków: nie widać ich na liście, a psują porównanie."""
    return " ".join("".join(c for c in title if c.isspace() or unicodedata.category(c) not in ("Cf", "Cc")).split())


def window_name(wanted: str | dict) -> str:
    return str(wanted["name"] if isinstance(wanted, dict) else wanted)


def window_info(uid: str) -> dict | None:
    info = {k: v[1] for k, v in _kwin("/KWin", "org.kde.KWin", "getWindowInfo", "s", (uid,))[0].items()}
    if not info:
        return None
    return {"id": uid, "title": clean(info["caption"]), "app": info["resourceClass"], "normal": info["type"] == 0 and not info["skipTaskbar"],
            "rect": [round(info[k]) for k in ("x", "y", "width", "height")]}


def windows() -> list[dict]:
    found = _kwin("/WindowsRunner", "org.kde.krunner1", "Match", "s", ("",))[0]
    ids = dict.fromkeys(match[0].split("_", 1)[1] for match in found)       # każde okno bywa na liście dwa razy
    return [w for uid in ids if (w := window_info(uid)) and w["normal"]]


_pages: dict[str, float] = {}               # tytuł karty z oknem makr -> kiedy ostatnio się odezwała


def own_page(title: str) -> None:
    """Okno makr bywa też kartą DeepSeek Harness i wtedy ma jej tytuł."""
    if len(title) > 2:
        _pages[title] = time.monotonic()


def is_own(window: dict) -> bool:
    return window["title"].startswith((OWN_TITLE, *(clean(t) for t, seen in list(_pages.items()) if time.monotonic() - seen < 45)))


def monitor(window: dict, screens: list[list[int]]) -> int:
    """Numer monitora od lewej, na którym leży środek okna; 0, gdy na żadnym."""
    x, y, w, h = window["rect"]
    x, y = x + w / 2, y + h / 2
    return next((n for n, (a, b, c, d) in enumerate(screens, 1) if a <= x < a + c and b <= y < b + d), 0)


def _one_of(name: str, found: list[dict], several: str, screen: int) -> dict:
    """Jedno z kilku pasujących okien albo pytanie do człowieka."""
    try:
        now = layout()
    except Exception:                       # bez tego nadal da się zapytać
        raise NeedsWindow(name, found) from None
    order = [i.strip("{}") for i in now["order"]]
    found = sorted(found, key=lambda w: order.index(u) if (u := w["id"].strip("{}")) in order else len(order))
    placed = [{**w, "monitor": monitor(w, now["screens"])} for w in found]
    if several == "monitor":
        found = [w for w in placed if w["monitor"] == screen]
    if several == "ask" or not found or found[0]["id"].strip("{}") not in order:
        raise NeedsWindow(name, placed)
    return found[0]


def find_window(wanted: str | dict, loose: bool = False, several: str = "ask", screen: int = 1) -> dict | None:
    """several: co, gdy pasuje kilka: ask (NeedsWindow), recent (ostatnio używane) albo monitor (na tym o numerze
    screen). Przy recent i monitor liczy się każde okno tego programu, a nie tylko to wskazane.

    loose: gdy nic nie pasuje do tytułu, szukaj okna tego samego programu. Przeglądarka ma w tytule nazwę
    karty, więc „Kot – Opera” po zmianie karty nazywa się inaczej, a „Opera” zostaje.

    Kawałek tytułu, nazwa programu albo okno wskazane przez człowieka: {name, id, title}. Id okna zostaje
    po zmianie karty, a po ponownym uruchomieniu programu jest nowe; wtedy pomaga ostatni tytuł."""
    chosen = wanted if isinstance(wanted, dict) else {}
    name = window_name(wanted)
    wanted = clean(name).casefold()
    listed = windows()
    if several == "ask" and (same := [w for w in listed if w["id"].strip("{}") == str(chosen.get("id")).strip("{}")]):
        return same[0]
    found = not chosen and [w for w in listed if wanted == w["title"].casefold()] or \
        [w for w in listed if wanted in w["title"].casefold() or wanted == w["app"].casefold()]
    if several != "ask" and chosen.get("app"):
        found = [w for w in listed if w["app"] == chosen["app"]]
    if not found and loose:
        parts = re.split(r" [-–—] ", clean(chosen.get("title") or name))
        program = parts[-1].casefold() if len(parts) > 1 else ""
        found = [w for w in listed if chosen.get("app") and w["app"] == chosen["app"] or program and
                 (w["title"].casefold() == program or re.search(rf" [-–—] {re.escape(program)}$", w["title"].casefold()))]
    if len(found) > 1:              # okno makr otwarte w tej samej przeglądarce to prawie nigdy nie to
        found = [w for w in found if not is_own(w)] or found
    if len(found) > 1 and several == "ask":
        found = [w for w in found if w["title"] == chosen.get("title")] or found
    if len(found) > 1 or found and several == "monitor":
        return _one_of(name, found, several, screen)
    return found[0] if found else None


def activate(uid: str, always: bool = False) -> bool:
    """Wysuwa okno. Gdy już jest aktywne, nie rusza go, bo okienka w rodzaju rozszerzeń zamykają się
    po utracie fokusu. always: wysuń mimo to i zamknij takie okienka. Zwraca, czy trzeba było coś zrobić."""
    try:
        if not always and pointer()["active"] == uid:
            return False
    except Exception:               # nie wiemy, więc wysuwamy
        pass
    _kwin("/WindowsRunner", "org.kde.krunner1", "Run", "ss", (f"0_{uid}", ""))
    return True


def area(shared: dict, wide: bool = False) -> list[int] | None:
    """Prostokąt wybranego okna w pikselach pulpitu; None = cały pulpit."""
    chosen = shared.get("window")
    if not chosen:
        return None
    info = window_info(chosen["id"])
    if info is None:
        try:
            info = find_window(chosen)      # program uruchomiony od nowa ma nowe okno
        except NeedsWindow:
            pass                            # wskazuje się je w kroku „Okno”, nie w środku pracy
        if info is None:
            raise ValueError(f"the window {chosen['name']!r} is gone")
        chosen["id"] = info["id"]
    x, y, w, h = info["rect"]
    return [x - AROUND, y - AROUND, w + 2 * AROUND, h + 2 * AROUND] if wide else [x, y, w, h]


def clip(region: list[int] | None, image) -> list[int]:
    """Część prostokąta, która jest na pulpicie. image: obraz pulpitu albo jego (wysokość, szerokość)."""
    height, width = getattr(image, "shape", image)[:2]
    if region is None:
        return [0, 0, width, height]
    x0, y0 = max(0, region[0]), max(0, region[1])
    x1, y1 = min(width, region[0] + region[2]), min(height, region[1] + region[3])
    if x1 - x0 < 20 or y1 - y0 < 20:
        raise ValueError("the window is outside the screen")
    return [x0, y0, x1 - x0, y1 - y0]


# --- zrzuty ---------------------------------------------------------------

def view(shared: dict, near: bool = False) -> np.ndarray:
    """Obraz pulpitu do pracy w wybranym oknie. Gdy okno mieści się na monitorze z myszą, robi zrzut tylko tego
    monitora, a reszta obrazu jest czarna. Przy otwartym menu bierze cały pulpit, chyba że near."""
    region = area(shared)
    if region and (near or not shared.get("menu")):
        try:
            seen = pointer()
            screen = next((s for s in seen["screens"] if _within(region, s) and _holds(s, seen)), None)
            if screen:
                x, y, w, h = screen
                piece = pic.grab(True)
                # człowiek mógł w tej chwili przesunąć mysz na inny monitor, a wtedy to zrzut nie tego monitora
                if piece.shape[:2] == (h, w) and _holds(screen, pointer()):
                    image = np.zeros((max(s[1] + s[3] for s in seen["screens"]), max(s[0] + s[2] for s in seen["screens"]), 3), np.uint8)
                    image[y:y + h, x:x + w] = piece
                    return image
        except Exception:           # bez odpowiedzi KWin zostaje cały pulpit
            pass
    return pic.grab()


def _within(region: list[int], screen: list[int]) -> bool:
    x, y, w, h = region
    sx, sy, sw, sh = screen
    return sx <= x and sy <= y and x + w <= sx + sw and y + h <= sy + sh


def _holds(screen: list[int], mouse: dict) -> bool:
    x, y, w, h = screen
    return x <= mouse["x"] < x + w and y <= mouse["y"] < y + h


def take(home: str, shared: dict, image=None, found: list[int] | None = None) -> str:
    """Zapisuje obraz wybranego okna i zwraca id zrzutu. found: miejsce na pulpicie do obwiedzenia przy pokazywaniu."""
    folder = Path(home) / "shots"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    image = view(shared) if image is None else image
    window = clip(area(shared), image)
    region = clip(area(shared, wide=True), image) if shared.get("menu") else window
    piece = pic.crop(image, region)[0]
    shot = f"{time.time_ns():016x}"[-16:]
    pic.save(piece, folder / f"{shot}.png")
    (folder / f"{shot}.json").write_text(json.dumps({"region": region, "window": window, **elements(piece),
                                                      "found": found and [found[0] - region[0], found[1] - region[1], *found[2:]]}))
    for stale in sorted(folder.glob("*.json"))[:-KEEP_SHOTS]:
        for name in (stale, stale.with_suffix(".png"), folder / f"{stale.stem}-marks.png", folder / f"{stale.stem}-found.png"):
            name.unlink(missing_ok=True)
    return shot


def shot_file(home: str, shot: str) -> Path:
    path = Path(home) / "shots" / f"{shot}.png"
    if not SHOT_ID.fullmatch(str(shot)) or not path.is_file():
        raise ValueError("this picture is too old; take a new one")
    return path


def _scale(width: int) -> float:
    return max(1.0, width / pic.VIEW_MAX_WIDTH)


def marked(home: str, shot: str) -> Path:
    """Ten sam zrzut z czerwonymi numerami elementów, zmniejszony dla modelu."""
    source = shot_file(home, shot)
    path = source.with_name(f"{shot}-marks.png")
    if not path.is_file():
        image = pic.load(str(source))
        scale = _scale(image.shape[1])
        info = json.loads(source.with_suffix(".json").read_text())
        image = _circled(pic.draw_marks(image, info["elements"], scale), info.get("found"))
        if scale > 1:
            image = cv2.resize(image, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_AREA)
        pic.save(image, path)
    return path


def _circled(image, found: list[int] | None):
    if found:
        x, y, w, h = found
        cv2.rectangle(image, (x - 3, y - 3), (x + w + 2, y + h + 2), (60, 200, 60), 2)
    return image


def with_found(home: str, shot: str) -> Path:
    """Zrzut z obwiedzionym miejscem, które znalazł krok. Sam zrzut zostaje czysty, bo wycina się z niego kotwice."""
    source = shot_file(home, shot)
    path, found = source.with_name(f"{shot}-found.png"), json.loads(source.with_suffix(".json").read_text()).get("found")
    if not found:
        return source
    if not path.is_file():
        pic.save(_circled(pic.load(str(source)), found), path)
    return path


def elements(image) -> dict:
    """Ikony, napisy i przyciski, a za nimi pola: duże albo puste prostokąty, często ledwo odcięte od tła."""
    small = pic.elements(image)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.dilate(cv2.Canny(gray, 6, 14), np.ones((3, 3), np.uint8))
    height, width = gray.shape
    fields: list[list[int]] = []
    for contour in cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 80 or h < 20 or w * h > 0.8 * width * height or cv2.contourArea(contour) < 0.93 * w * h:
            continue
        if all(max(abs(a - b) for a, b in zip((x, y, w, h), other)) > 12 for other in small + fields):
            fields.append([x, y, w, h])
    fields.sort(key=lambda b: (b[1] // 12, b[0]))
    return {"elements": small + fields, "fields": len(fields)}


# --- kotwice --------------------------------------------------------------

def anchor_file(home: str, name: str) -> Path:
    path = Path(home) / "anchors" / str(name)
    if not ANCHOR.fullmatch(str(name)) or not path.is_file():
        raise ValueError("the picture of this element is missing; point at the element again")
    return path


def element_at(boxes: list[list[int]], x: float, y: float) -> list[int] | None:
    """Najmniejszy element pod tym punktem."""
    hit = [b for b in reversed(boxes) if b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]]
    return min(hit, key=lambda b: b[2] * b[3]) if hit else None


def nothing_at(x: int, y: int) -> list[int]:
    """Kawałek obrazu wokół punktu, w którym nie widać osobnego elementu."""
    return [max(0, x - 20), max(0, y - 14), 40, 28]


def pin(home: str, given, last: str | None) -> dict:
    """Wskazanie -> kotwica. Numer elementu albo {x, y} z obrazu dla modelu, {shot, x, y} z okna."""
    if isinstance(given, dict) and "place" in given:
        try:
            x, y = (round(float(v), 1) for v in given["place"])
        except (TypeError, ValueError):
            raise ValueError("place must be [x, y] in percent of the window, e.g. [50, 50] for its middle") from None
        if not (0 <= x <= 100 and 0 <= y <= 100):
            raise ValueError("place must be between 0 and 100 percent of the window")
        return {"place": [x, y]}
    if isinstance(given, dict) and "anchor" in given:
        anchor_file(home, given["anchor"])
        return {k: given[k] for k in ("anchor", "dx", "dy", "outside", "near", "was") if given.get(k)}
    number = int(given) if str(given).strip().isdigit() else None
    point = isinstance(given, dict) and {"x", "y"} <= set(given)
    if number is None and not point:
        raise ValueError(f"point at an element with its red number from the last picture, got {str(given)[:60]!r}")
    shot = given.get("shot", last) if point else last
    if not shot:
        raise ValueError("there is no picture yet; macro_do the window block first, it returns one with numbers")
    source = shot_file(home, shot)
    image, info = pic.load(str(source)), json.loads(source.with_suffix(".json").read_text())
    if point:
        scale = 1 if given.get("shot") else _scale(image.shape[1])
        px, py = round(float(given["x"]) * scale), round(float(given["y"]) * scale)
        if not (0 <= px < image.shape[1] and 0 <= py < image.shape[0]):
            raise ValueError("this point is outside the picture")
        box = element_at(info["elements"], px, py) or nothing_at(px, py)
    else:
        if not 1 <= number <= len(info["elements"]):
            raise ValueError(f"no element {number}; the last picture has {len(info['elements'])}")
        box = info["elements"][number - 1]
        px, py = box[0] + box[2] // 2, box[1] + box[3] // 2
    x, y = info["region"][0] + px, info["region"][1] + py
    wx, wy, ww, wh = info["window"]
    outside = not (wx <= x < wx + ww and wy <= y < wy + wh)
    was = None if outside else [round(100 * (x - wx) / ww, 1), round(100 * (y - wy) / wh, 1)]
    if point and given.get("fixed"):        # stałe miejsce zamiast tego, co na nim widać
        if outside:
            raise ValueError("a fixed place must be inside the window")
        return {"place": was}
    small = info["elements"][:len(info["elements"]) - info.get("fields", 0)]
    beside = _beside(home, image, box, small) if box not in small and box in info["elements"] else None
    name, hit = beside or _cut(home, image, box)
    out = {"anchor": name, "near": bool(beside), "dx": px - hit["x"], "dy": py - hit["y"]}
    out["outside"] = outside
    out["was"] = was                        # gdyby człowiek zamienił obraz na stałe miejsce
    return {k: v for k, v in out.items() if v}


def pin_patch(home: str, given, last: str | None, blank: bool = False) -> dict:
    """Ramka na zrzucie -> wycinek do wzorca razem z całym oknem, żeby było wiadomo, gdzie leżał."""
    if isinstance(given, dict) and "anchor" in given:
        for name in (given["anchor"], given["page"]):
            anchor_file(home, name)
        return {k: given[k] for k in ("anchor", "page", "box")}
    framed = isinstance(given, dict) and {"x", "y", "w", "h"} <= set(given)
    number = int(given) if str(given).strip().isdigit() else None
    if number is None and not framed:
        raise ValueError(f"give a red number from the last picture or a frame {{x, y, w, h}} in it, got {str(given)[:60]!r}")
    shot = given.get("shot", last) if framed else last
    if not shot:
        raise ValueError("there is no picture yet; macro_do the window block first, it returns one with numbers")
    source = shot_file(home, shot)
    image, info = pic.load(str(source)), json.loads(source.with_suffix(".json").read_text())
    if framed:
        scale = 1 if given.get("shot") else _scale(image.shape[1])
        x, y, w, h = (round(float(given[k]) * scale) for k in "xywh")
        x0, y0 = max(0, x), max(0, y)
        box = [x0, y0, min(image.shape[1], x + w) - x0, min(image.shape[0], y + h) - y0]
    elif 1 <= number <= len(info["elements"]):
        box = info["elements"][number - 1]
    else:
        raise ValueError(f"no element {number}; the last picture has {len(info['elements'])}")
    if min(box[2:]) < 6:
        raise ValueError("this frame is too small; draw it around the whole text")
    wx, wy, ww, wh = info["window"]         # przy otwartym menu zrzut jest szerszy niż okno
    left, top = wx - info["region"][0], wy - info["region"][1]
    page, box = pic.crop(image, [left, top, ww, wh])[0], [box[0] - left, box[1] - top, box[2], box[3]]
    if box[0] < 0 or box[1] < 0 or box[0] + box[2] > ww or box[1] + box[3] > wh:
        raise ValueError("the frame must be inside the window")
    word = None if blank else pic.whole_word(page, box)
    if word is None and not blank:
        raise ValueError("there is nothing in this frame")
    return {"anchor": keep(home, pic.crop(page, word[0] if word else box)[0]), "page": keep(home, page), "box": box}


def keep(home: str, piece) -> str:
    """Zapisuje obraz obok kotwic i zwraca jego nazwę."""
    folder = Path(home) / "anchors"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = f"{hashlib.sha256(piece.tobytes() + str(piece.shape).encode()).hexdigest()[:16]}.png"
    pic.save(piece, folder / name)
    return name


def _beside(home: str, image, field: list[int], small: list[list[int]]) -> tuple[str, dict] | None:
    """Treść pola się zmienia, więc kotwicą jest najbliższy element obok, a pole wyznacza odległość od niego."""
    x, y, w, h = field

    def distance(b: list[int]) -> int:
        return max(x - b[0] - b[2], b[0] - x - w, 0) + max(y - b[1] - b[3], b[1] - y - h, 0)

    outside = [b for b in small if b[0] + b[2] <= x + 6 or b[0] >= x + w - 6 or b[1] + b[3] <= y + 6 or b[1] >= y + h - 6]
    for box in sorted(outside, key=distance)[:8]:
        try:
            return _cut(home, image, box, margins=(0, 10))
        except ValueError:
            continue
    return None


def _cut(home: str, image, box: list[int], margins=(0, 10, 25, 50, 90, 150, 240)) -> tuple[str, dict]:
    """Wycinek, który na tym obrazie jest tylko raz: gdy się powtarza, bierze więcej otoczenia."""
    x, y, w, h = box
    height, width = image.shape[:2]
    folder = Path(home) / "anchors"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for margin in margins:
        x0, y0 = max(0, x - margin), max(0, y - margin)
        x1, y1 = min(width, x + w + margin), min(height, y + h + margin)
        piece = image[y0:y1, x0:x1]
        name = f"{hashlib.sha256(piece.tobytes() + str(piece.shape).encode()).hexdigest()[:16]}.png"
        path = folder / name
        existed = path.is_file()
        pic.save(piece, path)
        try:
            hit = pic.locate(image, str(path))
            if hit["found"]:
                return name, hit
        except ValueError:          # jednolity kolor
            pass
        if not existed:
            path.unlink()
    raise ValueError("this place looks the same as others even with its surroundings; point at something more distinctive")


def look(home: str, shared: dict, spot: dict, image=None) -> dict:
    """Szuka elementu na pulpicie; współrzędne w wyniku to punkt do kliknięcia."""
    if "place" in spot:                     # stałe miejsce w oknie, bez szukania obrazu
        x, y, w, h = area(shared) or clip(None, pic.grab() if image is None else image)
        return {"found": True, "x": x + min(w - 1, round(w * spot["place"][0] / 100)), "y": y + min(h - 1, round(h * spot["place"][1] / 100))}
    image = view(shared) if image is None else image
    region = clip(area(shared, wide=bool(spot.get("outside"))), image)
    names = [spot["anchor"], *shared.get("variants", {}).get(spot["anchor"], [])]
    hit = pic.locate(image, [str(anchor_file(home, n)) for n in names], region)
    if "x" in hit:
        hit["x"] += spot.get("dx", 0)
        hit["y"] += spot.get("dy", 0)
    return hit


# --- mysz i klawiatura ----------------------------------------------------

class _Hands:
    """Jedna sesja sterowania na cały silnik. Oddaje mysz po IDLE sekundach bez użycia.
    Dopóki makro ma mysz, Esc je zatrzymuje."""

    def __init__(self):
        self.lock = threading.RLock()
        self.device = self.handle = self.timer = None
        self.owner, self.used = None, 0.0
        self.stop = lambda: None
        self.escape = EscapeKey(lambda: self.stop())

    @contextmanager
    def use(self, owner: str, stop):
        with self.lock:
            if self.device and self.owner not in (None, owner) and time.monotonic() - self.used < 5:
                raise ValueError("another macro is using the mouse and keyboard right now")
            if self.timer:
                self.timer.cancel()
            if self.device is None:
                self._open()
            self.owner, self.stop = owner, stop
            self.escape.on()
            try:
                yield self.device
            except BaseException:
                self.close()        # po błędzie portalu sesja bywa martwa, następny krok otworzy nową
                raise
            self.used = time.monotonic()
            self.timer = threading.Timer(IDLE, self.close)
            self.timer.daemon = True
            self.timer.start()

    def key(self, chord: str) -> None:
        """Własny Esc makra ma trafić do aplikacji, a nie zatrzymać makro."""
        own = "esc" in chord.lower().split("+")
        if own:
            self.escape.off()
        self.device.key(chord)
        if own:
            time.sleep(0.05)
            self.escape.on()

    def rest(self, owner: str) -> None:
        """Makro skończyło: Esc od razu wraca do aplikacji, a sesja sterowania jeszcze chwilę czeka."""
        with self.lock:
            if self.owner != owner:
                return                  # mysz ma już ktoś inny
            self.owner, self.stop = None, lambda: None
            self.escape.off()

    def _open(self) -> None:
        handle = (state_dir() / "macro.lock").open("w")     # mysz jest jedna na całym komputerze
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.device = PortalInput().__enter__()
        except BlockingIOError:
            handle.close()
            raise ValueError("another macro is using the mouse and keyboard right now") from None
        except BaseException:
            handle.close()
            raise
        self.handle = handle

    def close(self) -> None:
        with self.lock:
            device, handle = self.device, self.handle
            self.device = self.handle = None
            self.escape.close()
            if device:
                device.close()
            if handle:
                handle.close()


hands = _Hands()


# --- schowek --------------------------------------------------------------

def _paste(*args: str) -> bytes:
    return subprocess.run(["wl-paste", *args], capture_output=True, timeout=20).stdout


def clip_types() -> list[str]:
    return _paste("--list-types").decode("utf-8", "replace").split("\n")


def is_image(types: list[str]) -> bool:
    return any(t.startswith("image/") for t in types) and not any(t.startswith("text/plain") or t in ("UTF8_STRING", "STRING") for t in types)


def clip_text() -> str:
    return _paste("-n", "--type", "text").decode("utf-8", "replace")


def clip_image() -> bytes:
    types = clip_types()
    return _paste("--type", "image/png" if "image/png" in types else next(t for t in types if t.startswith("image/")))


def for_clip(content, what: str) -> tuple[bytes, str]:
    """(treść, typ) do schowka z pola klocka; what: text albo image, wtedy content to ścieżka obrazu."""
    if what == "image":
        source = Path(str(content)).expanduser()
        picture = cv2.imread(str(source)) if source.is_file() else None
        if picture is None:
            raise ValueError(f"cannot read image {content}")
        return cv2.imencode(".png", picture)[1].tobytes(), "image/png"
    body = content if isinstance(content, str) else "\n".join(map(str, content)) if isinstance(content, list) else json.dumps(content, ensure_ascii=False)
    if not body:
        raise ValueError("there is nothing to paste: content is empty")
    return body.encode(), "text/plain;charset=utf-8"


_own_clip = ""


def own_clip() -> str:
    """Skrót tego, co ostatnio włożyły tu same makra: dla czekających na coś nowego to nie jest nowe."""
    return _own_clip


def set_clip(data: bytes, kind: str = "text/plain;charset=utf-8") -> None:
    global _own_clip
    _own_clip = hashlib.sha256(data).hexdigest()
    # wl-copy zostaje w tle i podaje treść, więc nie może trzymać naszych potoków
    subprocess.run(["wl-copy", "--type", kind], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=20, check=True)


def clear_clip() -> None:
    subprocess.run(["wl-copy", "--clear"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)


def new_picture(home: str, data: bytes) -> str:
    folder = Path(home) / "pictures"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}.png"
    path.write_bytes(data)
    return str(path)
