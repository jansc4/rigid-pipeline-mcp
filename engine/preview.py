"""
engine/preview.py — klocek „Podgląd”: część silnika z engine/core.py.

Podgląd nie leży na drodze makra. Dostaje wartość w chwili, gdy oddał ją klocek na początku
linii albo zmieniła się zmienna, także przez klocki, które tylko liczą. Wszystko, co pokazał,
jest wyłącznie w pamięci silnika: może tam być wartość, której nie wolno zapisać na dysku.
"""

import io
import itertools
import json
from collections import deque
from pathlib import Path
from typing import Any

from engine import macros as m
from engine.macros import MacroError
from engine.secret import plain

KEPT, PICTURES = 100, 30            # ile ostatnich wartości i obrazów pamięta jeden klocek
LONGEST, SHORT = 4000, 200
SIZE = 1280                         # dłuższy bok obrazu w pikselach
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif")
_numbers = itertools.count(1)


def rounds_at(x: dict, run: dict, sid: str) -> str:
    """W którym obrocie pętli jest teraz ten klocek: „2 / 5” to piąty obrót wewnętrznej w drugim zewnętrznej."""
    frames = [run["frames"].get(s, {}) for s in reversed([sid, *m.ancestors(x, sid)])]
    return " / ".join(str(f["i"]) for f in frames if "i" in f)


class Previews:
    seen: dict[str, dict]           # makro -> {"of": które uruchomienie, "steps": {klocek: deque wpisów}}

    def _preview(self, x: dict, run: dict, sid: str, outs: dict | None = None, names: set[str] = frozenset(), first: bool = False) -> None:
        """Klocek sid oddał outs albo zmieniły się zmienne names: odświeża podglądy, które z tego biorą. Nigdy nie zatrzymuje makra."""
        for step, _ in m.walk(x["steps"]):
            if step["block"] != "preview":
                continue
            dots, used = self._sources(x, step)
            fixed = first and not dots and not used         # sama wpisana wartość, np. przez „Obróbkę tekstu”
            if not (fixed or used & names or any(at == sid and dot in (outs or {}) for at, dot in dots)):
                continue
            try:
                value = self._inputs(x, run, step)["value"]
            except (MacroError, ValueError, KeyError, TypeError):       # druga wartość do obliczenia jeszcze nie przyszła
                continue
            if fixed and value == "":
                continue
            self._remember(x, run, step["id"], rounds_at(x, run, sid), value)

    def _sources(self, x: dict, step: dict) -> tuple[set[tuple[str, str]], set[str]]:
        dots, names, todo, done = set(), set(), [step], set()
        while todo:
            now = todo.pop()
            if now["id"] in done:
                continue
            done.add(now["id"])
            used = {r.split(".")[0] for v in now["args"].values() for r in m.refs(v)}
            names |= used
            if loop := next(iter(m.ancestors(x, now["id"])), None):
                dots |= {(loop, name) for name in used & {"i", "item"}}
            for w in x["wires"]:
                if w["to"][0] != now["id"] or not w.get("type"):
                    continue
                source = m.find(x, w["from"][0])
                if source["block"] == "memory":
                    names.add(w["from"][1].removeprefix("var."))
                elif self.blocks[source["block"]].pure:
                    todo.append(source)
                else:
                    dots.add((source["id"], w["from"][1]))
        return dots, names

    def _remember(self, x: dict, run: dict, sid: str, rounds: str, value: Any) -> None:
        root = self.runs.get(run["root"], run) if "root" in run else run
        of = (root["macro"], root.get("started"))
        here = self.seen.get(x["id"])
        if not here or here["of"] != of:
            here = self.seen[x["id"]] = {"of": of, "steps": {}}
        entries = here["steps"].setdefault(sid, deque(maxlen=KEPT))
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str, indent=None if isinstance(value, (int, float)) else 1)
        entry = {"n": next(_numbers), "round": rounds, "text": plain(text)}
        if len(entry["text"]) > LONGEST:
            entry["text"] = f"{entry['text'][:LONGEST]}… ({len(entry['text'])} znaków)"
        if isinstance(value, dict) and isinstance(value.get("pattern"), str):
            entry["anchor"] = value["pattern"]
        elif picture := _picture(value.get("path") if isinstance(value, dict) else value):
            entry["picture"] = picture
        if entries and all(entries[-1].get(k) == entry.get(k) for k in ("round", "text", "picture")):
            return
        entries.append(entry)
        for old in [e for e in entries if "picture" in e][:-PICTURES]:
            del old["picture"]
        self._touch()

    def _seen_view(self, x: dict) -> dict:
        return {sid: [{**{k: v for k, v in e.items() if k != "picture"}, "text": e["text"] if e is entries[-1] else e["text"][:SHORT], "image": "picture" in e} for e in entries]
                for sid, entries in self.seen.get(x["id"], {}).get("steps", {}).items() if entries}

    def seen_picture(self, macro: str, sid: str, n: str) -> bytes | None:
        with self.lock:
            entries = self.seen.get(macro, {}).get("steps", {}).get(sid, ())
            return next((e.get("picture") for e in entries if str(e["n"]) == n), None)


def _picture(path: Any) -> bytes | None:
    """Zmniejszona kopia, bo w następnym obrocie plik może już być inny albo go nie być."""
    if not isinstance(path, str) or not path.lower().endswith(IMAGES) or len(path) > 4096:
        return None
    try:
        source = Path(path).expanduser()
        if not source.is_absolute() or not source.is_file():
            return None
        from PIL import Image, ImageOps
        with Image.open(source) as image:
            image.draft("RGB", (SIZE, SIZE))
            image.thumbnail((SIZE, SIZE))
            small = ImageOps.exif_transpose(image).convert("RGBA")
            page = Image.new("RGB", small.size, "white")
            page.paste(small, mask=small.getchannel("A"))
            out = io.BytesIO()
            page.save(out, "JPEG", quality=85)
        return out.getvalue()
    except Exception:           # uszkodzony obraz: zostaje sama ścieżka
        return None
