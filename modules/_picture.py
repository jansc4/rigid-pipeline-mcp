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


def grab() -> np.ndarray:
    """Cały pulpit jako obraz BGR."""
    with tempfile.TemporaryDirectory(prefix="rigid-screen-") as tmp:
        out = Path(tmp) / "shot.png"
        proc = subprocess.run(["spectacle", "-b", "-n", "-i", "-f", "-o", str(out)],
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
