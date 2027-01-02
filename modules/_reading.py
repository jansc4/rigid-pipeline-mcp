"""
modules/_reading.py — odczytywanie tekstu z obrazu, bez lokalnego modelu.

Dwie małe sieci PP-OCRv6 (Apache-2.0) w cv2.dnn: jedna znajduje napisy,
druga czyta każdy z nich. Pliki sieci (31 MB) pobierają się raz, przy
pierwszym użyciu, z paczki rapidocr na PyPI i zostają w folderze silnika.
"""

import hashlib
import io
import re
import threading
import zipfile
from pathlib import Path

import cv2
import httpx
import numpy as np

PACKAGE = ("https://files.pythonhosted.org/packages/95/6b/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75/"
           "rapidocr-3.10.1-py3-none-any.whl")
SHA256 = "2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d"
FIND, READ = "PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx"
LONGEST = 2400              # większy obraz szuka się dłużej, a napisy i tak są już czytelne
SURE = 0.5                  # poniżej tej pewności to zwykle ikona albo kawałek zdjęcia

_lock = threading.Lock()    # sieci w cv2 nie są bezpieczne dla kilku wątków naraz
_nets: tuple | None = None


def _files(home: str, progress) -> tuple[Path, Path]:
    folder = Path(home) / "reading"
    find, read = folder / FIND, folder / READ
    if find.is_file() and read.is_file():
        return find, read
    data = io.BytesIO()
    try:
        with httpx.stream("GET", PACKAGE, timeout=30, follow_redirects=True) as reply:
            reply.raise_for_status()
            for chunk in reply.iter_bytes(1 << 18):
                data.write(chunk)
                progress(f"pobieram czytanie tekstu, tylko za pierwszym razem: {data.tell() // 1_000_000} MB")
    except httpx.HTTPError as e:
        raise ValueError(f"could not download the text reader (27 MB, needed once): {e}") from None
    if hashlib.sha256(data.getbuffer()).hexdigest() != SHA256:
        raise ValueError("the downloaded text reader is damaged; try again")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with zipfile.ZipFile(data) as package:
        for path in (find, read):
            part = path.with_suffix(".part")
            part.write_bytes(package.read(f"rapidocr/models/{path.name}"))
            part.replace(path)
    return find, read


def _alphabet(model: bytes) -> list[str]:
    """Lista znaków siedzi w opisie sieci (metadata_props „character”), a cv2 jej nie udostępnia."""
    mark = b"\n\x09character\x12"
    at = model.rfind(mark) + len(mark)
    if at < len(mark):
        raise ValueError("the text reader has no list of characters")
    size = shift = 0
    while True:
        byte, at = model[at], at + 1
        size |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            break
    return ["", *model[at:at + size].decode("utf-8").split("\n"), " "]


def _load(home: str, progress) -> tuple:
    global _nets
    if _nets is None:
        find, read = _files(home, progress)
        _nets = cv2.dnn.readNetFromONNX(str(find)), cv2.dnn.readNetFromONNX(str(read)), _alphabet(read.read_bytes())
    return _nets


def _blob(image: np.ndarray) -> np.ndarray:
    return ((image.astype(np.float32) / 255 - 0.5) / 0.5).transpose(2, 0, 1)[None]


def _lines(net, image: np.ndarray) -> list[list[int]]:
    """Prostokąty napisów. Na ekranie napisy są poziome, więc obrót nas nie obchodzi."""
    height, width = image.shape[:2]
    scale = min(2.0, LONGEST / max(height, width))
    big = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    h, w = big.shape[:2]
    big = cv2.copyMakeBorder(big, 0, -h % 32, 0, -w % 32, cv2.BORDER_REPLICATE)
    net.setInput(_blob(big))
    found = net.forward()[0, 0]
    boxes = []
    for contour in cv2.findContours((found > 0.3).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, bw, bh = cv2.boundingRect(contour)
        if min(bw, bh) < 3 or found[y:y + bh, x:x + bw].mean() < SURE:
            continue
        grow = 0.8 * bw * bh / (bw + bh)            # sieć zaznacza sam środek napisu
        x0, y0 = max(0, round((x - grow) / scale)), max(0, round((y - grow) / scale))
        boxes.append([x0, y0, min(width, round((x + bw + grow) / scale)) - x0, min(height, round((y + bh + grow) / scale)) - y0])
    return [b for b in boxes if min(b[2:]) >= 4]


def _word(net, alphabet: list[str], piece: np.ndarray) -> tuple[str, float]:
    width = max(8, round(48 * piece.shape[1] / piece.shape[0]))
    line = cv2.resize(piece, (width, 48), interpolation=cv2.INTER_CUBIC)
    net.setInput(_blob(cv2.copyMakeBorder(line, 0, 0, 0, max(0, 320 - width), cv2.BORDER_REPLICATE)))
    said = net.forward()[0]
    best, sure = said.argmax(axis=1), said.max(axis=1)
    kept = [i for i, c in enumerate(best) if c and (i == 0 or c != best[i - 1])]
    return "".join(alphabet[best[i]] for i in kept).strip(), float(np.mean(sure[kept])) if kept else 0.0


def boxes(home: str, image: np.ndarray, progress=lambda text: None) -> list[list[int]]:
    """Same ramki napisów, bez czytania."""
    with _lock:
        return _lines(_load(home, progress)[0], image)


def read(home: str, image: np.ndarray, progress=lambda text: None) -> str:
    """Tekst z obrazu, wiersz po wierszu; pusty, gdy nic tam nie ma."""
    with _lock:
        find, know, alphabet = _load(home, progress)
        around = cv2.copyMakeBorder(image, 12, 12, 12, 12, cv2.BORDER_REPLICATE)    # napis przy samej ramce też ma być widać
        words = []
        for x, y, w, h in _lines(find, around):
            text, sure = _word(know, alphabet, around[y:y + h, x:x + w])
            if text and sure >= SURE:
                words.append((x, y, w, h, text))
    rows: list[list[tuple]] = []
    for word in sorted(words, key=lambda b: b[1] + b[3] / 2):
        middle = word[1] + word[3] / 2
        if rows and abs(middle - np.mean([b[1] + b[3] / 2 for b in rows[-1]])) < 0.5 * min(word[3], rows[-1][0][3]):
            rows[-1].append(word)
        else:
            rows.append([word])
    return "\n".join(" ".join(b[4] for b in sorted(row)) for row in rows)


def first_number(text: str) -> float | int | None:
    """Pierwsza liczba: „1 234,50 zł” to 1234.5, „37%” to 37."""
    found = re.search(r"[-−]?\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|[-−]?\d+(?:[.,]\d+)?", text)
    if not found:
        return None
    value = float(re.sub(r"[ \u00a0\u202f]", "", found[0]).replace("−", "-").replace(",", "."))
    return int(value) if value.is_integer() else value
