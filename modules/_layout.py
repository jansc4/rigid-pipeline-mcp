"""
modules/_layout.py — układ ekranu: gdzie jest tekst, gdzie obrazy i kolorowe pola, bez czytania treści.

Dwie osobne rzeczy. signature() robi z obrazu okna listę liczb, a dwa ekrany o podobnym układzie
mają podobne listy, więc wystarczy po kilka przykładów i nie ma czego uczyć. pictures() znajduje
zdjęcia i rysunki. Przykłady układów leżą w folderze silnika (layouts/), po jednym podfolderze na nazwę.

Progi pochodzą z prób na zrzutach stron z 8 serwisów: z 3 przykładami na układ 90% trafień, 10% „nie wiem”
i żadnej pomyłki, a obcy układ był dalej niż FAR / 2.
"""

import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from engine.macros import write_json
from modules import _picture as pic

FAR = 0.6               # odległość, przy której podobieństwo spada do zera
LEAD = 0.8              # drugi w kolejności układ musi być przynajmniej o tyle dalej
MOST = 10               # tyle przykładów jednego układu; starsze odpadają
VERSION = 1             # zmień razem z signature(), a zapisane wyniki policzą się od nowa
lock = threading.RLock()


# --- co jest na obrazie -----------------------------------------------------

def _half(image: np.ndarray) -> np.ndarray:
    return cv2.resize(image, (max(1, image.shape[1] // 2), max(1, image.shape[0] // 2)), interpolation=cv2.INTER_AREA)


def _most(image: np.ndarray) -> np.ndarray:
    """Największa z trzech barw każdego piksela."""
    return cv2.max(cv2.max(image[..., 0], image[..., 1]), image[..., 2])


def _photo(image: np.ndarray) -> np.ndarray:
    """Zdjęcie, w połowie skali. Tło strony to równe plamy jednego koloru, a na zdjęciu prawie każdy piksel
    różni się od sąsiada. Drugi próg odrzuca płynne przejścia kolorów, gdzie różnica to najwyżej 1."""
    change = np.zeros(image.shape[:2], np.uint8)
    change[:, 1:] = _most(cv2.absdiff(image[:, 1:], image[:, :-1]))
    change[1:] = cv2.max(change[1:], _most(cv2.absdiff(image[1:], image[:-1])))
    share = lambda least: cv2.blur(_half((change > least).astype(np.float32)), (17, 17))     # noqa: E731
    return (share(0) > 0.72) & (share(1) > 0.6)


def signature(image: np.ndarray) -> np.ndarray:
    """Układ jako liczby: gęstość tekstu, kolorowe pola i zdjęcia na rozmytej siatce oraz w kolumnach."""
    small = _half(image)
    plain = cv2.medianBlur(small, 15)           # bez liter zostają same pola
    photo = _photo(image)
    text = (_most(cv2.morphologyEx(small, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))) > 40) & ~photo
    shade = (plain // 12).astype(np.int32) @ np.array([1, 32, 1024])
    back = int(np.bincount(shade.ravel()).argmax())
    back = np.array([back % 32, back // 32 % 32, back // 1024]) * 12 + 6
    fields = np.minimum(np.abs(plain.astype(np.float32) - back).max(axis=2) / 60, 1) * ~photo     # bez koloru: ciemny motyw to ten sam układ
    out = []
    for part, weight in ((text, 1.5), (fields, 1), (photo, 1)):
        part = weight * cv2.resize(part.astype(np.float32), (96, 64), interpolation=cv2.INTER_AREA)
        for blur in (1.5, 4):                   # rozmycie, bo treść przesuwa wszystko o kilka wierszy
            out.append(cv2.resize(cv2.GaussianBlur(part, (0, 0), blur), (24, 16), interpolation=cv2.INTER_AREA).ravel() / np.sqrt(24 * 16))
        out.append(cv2.GaussianBlur(part.mean(axis=0, keepdims=True), (0, 0), 0.8).ravel() / np.sqrt(96))
    return np.concatenate(out).astype(np.float32)


def pictures(image: np.ndarray, least: float, letters=None) -> list[list[int]]:
    """Ramki zdjęć i rysunków [x, y, w, h], których krótszy bok ma co najmniej least pikseli. letters(wycinek): ramki
    napisów. Bez letters znajduje same zdjęcia, bo duży nagłówek ma kształty takie jak rysunek z równych plam."""
    photo = _photo(image)
    height, width = photo.shape
    found = [[x - 4, y - 4, w + 8, h + 8] for x, y, w, h in _pieces(photo, photo, least / 2 - 8)]      # okno 17 pikseli zjada brzeg
    if letters:
        plain = cv2.GaussianBlur(cv2.medianBlur(_half(image), 15), (3, 3), 0).astype(np.float32)
        across, down = (np.abs(cv2.Sobel(plain, cv2.CV_32F, *d, ksize=3) / 8).max(axis=2) for d in ((1, 0), (0, 1)))
        steep = np.maximum(across, down)
        edges = steep > 3
        drawn = edges & (np.minimum(across, down) > 0.4 * steep)        # krawędzie pól i tabel są proste, a w rysunku duża część jest skośna

        def drawings():
            near = cv2.blur(drawn.astype(np.float32), (25, 25)) > 0.06
            _, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(edges.astype(np.uint8), np.ones((5, 5), np.uint8)))
            slanted, every = (np.bincount(labels[what], minlength=len(stats)) for what in (drawn, edges))
            one = (slanted > 0.25 * every) & (slanted > 0.03 * stats[:, 2] * stats[:, 3])       # cały kontur to jeden rysunek, także z prostymi kawałkami
            one[0] = False
            return [b for b in _pieces(near | one[labels], drawn, least * 0.4) if drawn[b[1]:b[1] + b[3], b[0]:b[0] + b[2]].mean() > 0.03]
        for x, y, w, h in drawings():
            x0, y0, x1, y1 = max(0, x - 40), max(0, y - 40), min(width, x + w + 40), min(height, y + h + 40)
            for a, b, c, d in letters(image[2 * y0:2 * y1, 2 * x0:2 * x1]):
                rows, columns = slice(max(0, y0 + b // 2 - 4), y0 + (b + d) // 2 + 4), slice(max(0, x0 + a // 2 - 4), x0 + (a + c) // 2 + 4)
                edges[rows, columns] = drawn[rows, columns] = False
        found += [list(b) for b in drawings()]
    found = [[max(0, 2 * x), max(0, 2 * y), 2 * w, 2 * h] for x, y, w, h in _joined(found)]
    return sorted(([x, y, min(w, image.shape[1] - x), min(h, image.shape[0] - y)] for x, y, w, h in found), key=lambda b: (b[1], b[0]))


def _pieces(mask: np.ndarray, source: np.ndarray, least: float):
    """Ramki kawałków maski, dociągnięte do tego, co jest w source."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    for n, (x, y, w, h, _) in enumerate(stats[1:], 1):
        here = source[y:y + h, x:x + w] & (labels[y:y + h, x:x + w] == n)
        rows, columns = np.flatnonzero(here.any(axis=1)), np.flatnonzero(here.any(axis=0))
        if len(rows) and min(columns[-1] - columns[0], rows[-1] - rows[0]) + 1 >= least:
            yield int(x + columns[0]), int(y + rows[0]), int(columns[-1] - columns[0] + 1), int(rows[-1] - rows[0] + 1)


def _joined(boxes: list[list[int]]) -> list[list[int]]:
    """Nachodzące na siebie ramki to jeden obraz."""
    done: list[list[int]] = []
    for box in boxes:
        while (other := next((b for b in done if b[0] < box[0] + box[2] and box[0] < b[0] + b[2] and b[1] < box[1] + box[3] and box[1] < b[1] + b[3]), None)):
            done.remove(other)
            x, y = min(box[0], other[0]), min(box[1], other[1])
            box = [x, y, max(box[0] + box[2], other[0] + other[2]) - x, max(box[1] + box[3], other[1] + other[3]) - y]
        done.append(box)
    return done


# --- przykłady ----------------------------------------------------------------

def folder(home: str, name: str) -> Path:
    name = str(name).strip()
    if not name:
        raise ValueError("the set of layouts needs a name")
    plain = re.sub(r"[^\w-]+", "-", name.casefold())[:40]
    return Path(home) / "layouts" / f"{plain}-{hashlib.sha1(name.casefold().encode()).hexdigest()[:8]}"


def read(home: str, name: str) -> list[dict]:
    """Przykłady {id, layout, t}, od najstarszego."""
    path = folder(home, name) / "index.json"
    if not path.is_file():
        return []
    try:
        return json.loads(path.read_text("utf-8"))["examples"]
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"the file of the layouts {name!r} is damaged: {path}") from None


def names(home: str) -> list[str]:
    found = []
    for path in sorted((Path(home) / "layouts").glob("*/index.json")):
        try:
            found.append(json.loads(path.read_text("utf-8"))["name"])
        except (OSError, ValueError, KeyError):
            continue
    return found


def example_file(home: str, name: str, example: str) -> Path:
    path = folder(home, name) / f"{example}.png"
    if not re.fullmatch(r"[0-9a-f]{16}", str(example)) or not path.is_file():
        raise ValueError("this example is gone")
    return path


def add(home: str, name: str, layout: str, image: np.ndarray) -> int:
    """Zapisuje obraz całego okna jako przykład układu. Zwraca, ile ten układ ma ich teraz."""
    layout = str(layout).strip()
    if not layout:
        raise ValueError("the layout needs a name")
    with lock:
        home_of, examples = folder(home, name), read(home, name)
        home_of.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = {"id": f"{time.time_ns():016x}"[-16:], "layout": layout, "t": time.time()}
        pic.save(image, home_of / f"{new['id']}.png")
        same = [e for e in (*examples, new) if e["layout"].casefold() == layout.casefold()]
        gone = [e["id"] for e in same[:-MOST]]
        _write(home, name, [e for e in (*examples, new) if e["id"] not in gone])
        return len(same) - len(gone)


def _write(home: str, name: str, examples: list[dict]) -> None:
    here = folder(home, name)
    write_json(here / "index.json", {"name": str(name).strip(), "examples": examples})
    kept = {e["id"] for e in examples}
    for path in here.glob("*.*"):
        if path.name != "index.json" and path.name[:16] not in kept:
            path.unlink(missing_ok=True)


def manage(home: str, name: str, do: str = "", layout: str = "", example: str = "", image: np.ndarray | None = None) -> dict:
    """Przykłady dla okna. do: add (z obrazem), remove (jeden przykład) albo clear (wszystkie)."""
    with lock:
        if not str(name).strip():
            return {"names": names(home), "examples": []}
        if do == "add":
            add(home, name, layout, image)
        elif do == "remove":
            _write(home, name, [e for e in read(home, name) if e["id"] != example])
        elif do == "clear":
            shutil.rmtree(folder(home, name), ignore_errors=True)
        elif do:
            raise ValueError(f"unknown action {do!r}")
        return {"names": names(home), "examples": read(home, name)}


def _known(home: str, name: str, example: str, box: list[int] | None) -> np.ndarray | None:
    """Liczby przykładu, policzone raz. None: okno na przykładzie było mniejsze niż ramka."""
    path = example_file(home, name, example)
    kept = path.with_name(f"{example}-{VERSION}-{'-'.join(map(str, box or ['all']))}.npy")
    try:
        return np.load(kept)
    except (OSError, ValueError):
        pass
    image = pic.load(str(path))
    if box and (box[0] + box[2] > image.shape[1] or box[1] + box[3] > image.shape[0]):
        return None
    numbers = signature(pic.crop(image, box)[0])
    np.save(kept, numbers)
    return numbers


def compare(home: str, name: str, layouts: list[str], image: np.ndarray, box: list[int] | None) -> dict[str, float]:
    """Odległość od najbliższego przykładu każdego układu; bez układów, które nie mają przykładów."""
    now = signature(pic.crop(image, box)[0])
    out: dict[str, float] = {}
    with lock:
        for e in read(home, name):
            layout = next((o for o in layouts if o.casefold() == e["layout"].casefold()), None)
            if layout and (known := _known(home, name, e["id"], box)) is not None:
                out[layout] = min(out.get(layout, np.inf), float(np.linalg.norm(now - known)))
    return out


def alike(distance: float) -> int:
    return max(0, round(100 * (1 - distance / FAR)))
