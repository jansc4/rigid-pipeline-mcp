"""
modules/_picture.py — zrzut całego pulpitu i szukanie na nim wycinków.

Wycinek (kotwica) to mały PNG. Klikamy tam, gdzie go znajdziemy, więc
przesunięte okno niczego nie psuje. Szukanie: cv2.matchTemplate
(TM_CCOEFF_NORMED) z progiem podobieństwa; brak trafienia albo dwa równie
dobre to „nie znaleziono”, żeby nie klikać na ślepo.

Wszystkie współrzędne to piksele całego pulpitu (wszystkie monitory razem).
"""

import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

DEFAULT_THRESHOLD = 0.9
AMBIGUITY_MARGIN = 0.03
VIEW_MAX_WIDTH = 1600


def grab(one: bool = False) -> np.ndarray:
    """Cały pulpit jako obraz BGR. one: tylko monitor, na którym jest mysz."""
    with tempfile.TemporaryDirectory(prefix="rigid-screen-") as tmp:
        out = Path(tmp) / "shot.bmp"           # bez kompresji: pakowanie do PNG trwało dłużej niż sam zrzut
        proc = subprocess.run(["spectacle", "-b", "-n", "-i", "-m" if one else "-f", "-o", str(out)],
                              capture_output=True, text=True, timeout=20, cwd=tmp)
        image = cv2.imread(str(out)) if out.exists() else None
    if image is None:
        raise RuntimeError(f"screenshot failed: {proc.stderr.strip()[-300:] or 'no image produced'}")
    return image


def load(path: str) -> np.ndarray:
    p = Path(path).expanduser()
    image = cv2.imread(str(p)) if p.is_file() else None
    if image is None:
        raise ValueError(f"cannot read image: {p}")
    return image


def save(image: np.ndarray, path: str | Path) -> str:
    p = Path(path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(p), image):
        raise ValueError(f"cannot write image: {p}")
    return str(p)


def crop(image: np.ndarray, region: list[int] | None) -> tuple[np.ndarray, int, int]:
    if region is None:
        return image, 0, 0
    x, y, w, h = (int(round(v)) for v in region)
    height, width = image.shape[:2]
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError(f"region {[x, y, w, h]} is outside the {width}x{height} screen")
    return image[y:y + h, x:x + w], x, y


def _same_shade(patch: np.ndarray, template: np.ndarray) -> bool:
    """TM_CCOEFF_NORMED nie widzi jasności ani kontrastu, więc wyszarzony
    przycisk pasuje do aktywnego w 100%. Tu porównujemy same kolory."""
    contrast = (patch.std() + 1) / (template.std() + 1)
    return 0.75 < contrast < 1.33 and np.abs(patch.mean(axis=(0, 1)) - template.mean(axis=(0, 1))).max() < 25


def locate(screen: np.ndarray, anchor: str | list[str], region=None,
            threshold: float = DEFAULT_THRESHOLD) -> dict:
    """Szuka kotwicy (albo najlepszego z jej wariantów)."""
    area, ox, oy = crop(screen, region)
    best: dict = {"found": False, "score": 0.0, "reason": "not found"}
    for path in [anchor] if isinstance(anchor, str) else anchor:
        template = load(path)
        h, w = template.shape[:2]
        if h > area.shape[0] or w > area.shape[1]:
            raise ValueError(f"anchor {path} ({w}x{h}) is larger than the searched area")
        if template.std(axis=(0, 1)).max() < 3:
            raise ValueError(f"anchor {path} is a flat color — pick a fragment with visible detail")
        scores = np.nan_to_num(cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED))
        _, score, _, (px, py) = cv2.minMaxLoc(scores)
        if score <= best["score"]:
            continue
        rest = scores.copy()
        rest[max(0, py - h // 2):py + h // 2 + 1, max(0, px - w // 2):px + w // 2 + 1] = 0
        second = float(rest.max())
        # trafienie co do piksela wygrywa już z niewielką przewagą
        margin = 0.01 if score > 0.995 else AMBIGUITY_MARGIN
        ambiguous = second >= max(threshold, score - margin)
        same = _same_shade(area[py:py + h, px:px + w], template)
        best = {
            "found": bool(score >= threshold and not ambiguous and same),
            "score": round(float(score), 4),
            "x": ox + px + w // 2, "y": oy + py + h // 2,
            "box": [ox + px, oy + py, w, h], "anchor": str(path),
        }
        if score < threshold:
            best["reason"] = "not found"
        elif not same:
            best["reason"] = "same shape but different shade (disabled, highlighted or another theme?)"
        elif ambiguous:
            best["reason"] = f"ambiguous: another place matches almost as well ({second:.3f})"
    return best


# --- porównywanie krótkich napisów ----------------------------------------
# Dwa nicki tą samą czcionką pasują do siebie w ponad 90%, więc liczy się najgorsze
# miejsce, a nie średnia, a obok napisu nie może być dalszego ciągu słowa.

SAME_LOOK = 84          # od tylu procent wygląd jest ten sam; litery różniące się kreską mają do 81

LONGER_WORD = 0.6       # tyle najwyżej dostaje słowo, które ciągnie się dalej


def _ink(image: np.ndarray, around: np.ndarray | None = None) -> np.ndarray:
    """Jak bardzo piksel różni się od tła (najczęstszego koloru w around albo w całym obrazie)."""
    back = np.median((image if around is None else around)[::2, ::2].reshape(-1, 3), axis=0)
    return np.abs(image.astype(np.float32) - back.astype(np.float32)).max(axis=2)


def _level(image: np.ndarray) -> np.ndarray:
    """Tusz od 0 do 1, więc odwiedzony link w innym kolorze to nadal ten sam napis."""
    ink = _ink(image)
    return ink / max(float(np.percentile(ink, 99.5)), 30)


def _soft(image: np.ndarray) -> np.ndarray:
    """Zaciera ułamki piksela w poziomie, od których zależy wygładzanie liter."""
    return cv2.filter2D(image, -1, np.float32([[1, 2, 1]]) / 4, borderType=cv2.BORDER_REPLICATE)


def whole_word(image: np.ndarray, box: list[int]) -> tuple[list[int], int] | None:
    """Ramka dociągnięta do całego napisu i szerokość pustego marginesu wokół niego.
    Zdjęcie albo ikona zostaje w swojej ramce (margines 0). None: nic tu nie ma."""
    height, width = image.shape[:2]
    x, y, w, h = box
    # tło z samej ramki, bo obok może być kolorowy awatar i przyciski
    ink = _ink(image[y:y + h, max(0, x - 12 * h):x + w + 12 * h], image[y:y + h, x:x + w])
    left = x - max(0, x - 12 * h)
    inside = ink[:, left:left + w]
    if inside.max() < 30:
        return None
    dark = ink > inside.max() * 0.25
    if dark[:, left:left + w].mean() > 0.5:
        return list(box), 0
    rows = np.flatnonzero(dark[:, left:left + w].any(axis=1))
    tall = int(rows[-1] - rows[0] + 1)
    gap = max(3, round(tall * 0.3))         # mniej niż spacja, więcej niż odstęp między literami
    columns = dark.any(axis=0)
    hit = np.flatnonzero(columns[left:left + w]) + left
    first, last = int(hit[0]), int(hit[-1])
    while len(more := np.flatnonzero(columns[max(0, first - gap):first])):
        first = max(0, first - gap) + int(more[0])
    while len(more := np.flatnonzero(columns[last + 1:last + 1 + gap])):
        last += 1 + int(more[-1])
    if first == 0 or last == len(columns) - 1:
        return list(box), 0                 # nie ma końca, więc to nie napis na gładkim tle
    first, last, around = first + x - left, last + x - left, max(4, round(tall * 0.4))
    x0, y0 = max(0, first - gap), max(0, y + int(rows[0]) - around)
    return [x0, y0, min(width, last + 1 + gap) - x0, min(height, y + int(rows[-1]) + 1 + around) - y0], gap


def cut_off(image: np.ndarray, box: list[int]) -> bool:
    """Czy napis wystaje z ramki górą albo dołem."""
    x, y, w, h = box
    ink = _ink(image[y:y + h, x:x + w])
    return bool(max(ink[0].max(), ink[-1].max()) > max(30, ink.max() * 0.25))


def same_look(area: np.ndarray, wanted: np.ndarray, margin: int = 0) -> tuple[int, list[int] | None]:
    """Na ile procent najlepsze miejsce w area wygląda jak wanted i gdzie ono jest (x, y, w, h)."""
    h, w = wanted.shape[:2]
    area = cv2.copyMakeBorder(area, 3, 3, 3, 3, cv2.BORDER_REPLICATE)
    if area.shape[0] < h or area.shape[1] < w:
        return 0, None
    level = _level(wanted)
    scores = np.nan_to_num(cv2.matchTemplate(_ink(area), level, cv2.TM_CCOEFF_NORMED))
    level, best, place = _soft(level), 0.0, None
    for _ in range(4):
        _, near, _, (px, py) = cv2.minMaxLoc(scores)
        if near < 0.5:
            break
        scores[max(0, py - 3):py + 4, max(0, px - 3):px + 4] = -1
        now = _level(area[py:py + h, px:px + w])
        longer = margin and max(now[:, :margin - 1].max(), now[:, w - margin + 1:].max()) > 0.3      # „anna” w „anna_k”
        place = place or [px - 3, py - 3, w, h]
        now = _soft(now)
        for shift in np.arange(-0.8, 0.81, 0.2):
            move = np.float32([[1, 0, shift], [0, 1, 0]])
            for a, b in ((now, level), (level, now)):
                moved = cv2.warpAffine(a, move, (w, h), borderMode=cv2.BORDER_REPLICATE)
                alike = 1 - float(cv2.blur(np.abs(moved - b), (3, 3)).max())
                alike = min(alike, LONGER_WORD) if longer else alike
                if alike > best:
                    best, place = alike, [px - 3, py - 3, w, h]
    return round(100 * best), place


def elements(image: np.ndarray) -> list[list[int]]:
    """Kandydaci na kotwice (ikony, napisy, przyciski) jako [x, y, w, h],
    od góry do dołu. Sama geometria: krawędzie sklejone w plamy."""
    edges = cv2.Canny(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), 60, 160)
    blobs = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((5, 13), np.uint8))
    contours, _ = cv2.findContours(blobs, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    height, width = image.shape[:2]
    boxes = set()
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 10 <= w <= 500 and 8 <= h <= 120:
            x0, y0 = max(0, x - 3), max(0, y - 3)
            boxes.add((x0, y0, min(width, x + w + 3) - x0, min(height, y + h + 3) - y0))
    unique: list[list[int]] = []
    for box in sorted(boxes, key=lambda b: (b[1] // 12, b[0])):
        if all(max(abs(a - b) for a, b in zip(box, other)) > 6 for other in unique):
            unique.append(list(box))
    return unique


def draw_marks(image: np.ndarray, boxes: list[list[int]], scale: float) -> np.ndarray:
    drawn = image.copy()
    size = 0.4 * max(1.0, scale)
    for number, (x, y, w, h) in enumerate(boxes, 1):
        cv2.rectangle(drawn, (x, y), (x + w, y + h), (0, 0, 255), 1)
        (tw, th), _ = cv2.getTextSize(str(number), cv2.FONT_HERSHEY_SIMPLEX, size, 1)
        left, top = max(0, x - tw - 3), max(0, y)
        cv2.rectangle(drawn, (left, top), (left + tw + 2, top + th + 4), (0, 0, 255), -1)
        cv2.putText(drawn, str(number), (left + 1, top + th + 2), cv2.FONT_HERSHEY_SIMPLEX,
                    size, (255, 255, 255), 1, cv2.LINE_AA)
    return drawn
