"""
blocks/screen.py — sub-serwer FastMCP: powtarzalna praca w aplikacjach
okienkowych, które nie mają API. Model raz ogląda ekran i zapisuje makro,
potem makro działa bez modelu, a wraca do niego tylko w punktach kontrolnych.

Kotwica to mały wycinek ekranu (PNG). Makro klika tam, gdzie ją znajdzie,
więc przesunięte okno niczego nie psuje. Szukanie: cv2.matchTemplate
(TM_CCOEFF_NORMED) z progiem podobieństwa; brak trafienia albo dwa równie
dobre zatrzymują makro, zamiast klikać na ślepo.

Wszystkie współrzędne to piksele całego pulpitu (wszystkie monitory razem).
Zrzuty robi Spectacle, sterowanie idzie przez blocks/portal.py.
"""

import fcntl
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastmcp import FastMCP
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image

from blocks import control
from blocks.portal import BUTTONS, PortalInput, parse_chord

mcp = FastMCP("screen")

CONFIRM_TOKEN = "EXECUTE"
DEFAULT_THRESHOLD = 0.9
AMBIGUITY_MARGIN = 0.03
VIEW_MAX_WIDTH = 1600


class MacroStop(Exception):
    """Ekran nie wygląda tak, jak zakłada makro."""


# --- obraz ---------------------------------------------------------------

def _grab() -> np.ndarray:
    """Cały pulpit jako obraz BGR."""
    with tempfile.TemporaryDirectory(prefix="rigid-screen-") as tmp:
        out = Path(tmp) / "shot.png"
        proc = subprocess.run(["spectacle", "-b", "-n", "-i", "-f", "-o", str(out)],
                              capture_output=True, text=True, timeout=20, cwd=tmp)
        image = cv2.imread(str(out)) if out.exists() else None
    if image is None:
        raise RuntimeError(f"screenshot failed: {proc.stderr.strip()[-300:] or 'no image produced'}")
    return image


def _load(path: str) -> np.ndarray:
    p = Path(path).expanduser()
    image = cv2.imread(str(p)) if p.is_file() else None
    if image is None:
        raise ValueError(f"cannot read image: {p}")
    return image


def _save(image: np.ndarray, path: str | Path) -> str:
    p = Path(path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(p), image):
        raise ValueError(f"cannot write image: {p}")
    return str(p)


def _crop(image: np.ndarray, region: list[int] | None) -> tuple[np.ndarray, int, int]:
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


def _locate(screen: np.ndarray, anchor: str | list[str], region=None,
            threshold: float = DEFAULT_THRESHOLD) -> dict:
    """Szuka kotwicy (albo najlepszego z jej wariantów)."""
    area, ox, oy = _crop(screen, region)
    best: dict = {"found": False, "score": 0.0, "reason": "not found"}
    for path in [anchor] if isinstance(anchor, str) else anchor:
        template = _load(path)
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


def _elements(image: np.ndarray) -> list[list[int]]:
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


def _draw_marks(image: np.ndarray, boxes: list[list[int]], scale: float) -> np.ndarray:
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


def _marks_file(path: str | Path) -> Path:
    return Path(f"{Path(path).expanduser()}.marks.json")


# --- klocki: zrzut i kontrola --------------------------------------------

def screenshot(path: str | None = None, region: list[int] | None = None,
               mark: bool = False) -> dict:
    """Saves the desktop, or one region of it, as a PNG. mark=True also
    finds numbered elements for make_anchor."""
    try:
        image, x, y = _crop(_grab(), region)
        target = path or Path(tempfile.mkdtemp(prefix="rigid-screen-")) / "screen.png"
        info = {"path": _save(image, target), "region": [x, y, image.shape[1], image.shape[0]]}
        elements = _elements(image) if mark else []
        _marks_file(info["path"]).write_text(json.dumps({"region": info["region"], "elements": elements}))
        return {**info, "elements": len(elements)} if mark else info
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(name="screenshot", annotations={
    "title": "Screenshot",
    "readOnlyHint": False,  # saves a PNG
    "destructiveHint": False,
    "openWorldHint": False,
})
def screenshot_tool(path: str | None = None, region: list[int] | None = None,
                    mark: bool = False) -> ToolResult:
    """Takes a screenshot of the whole desktop (all monitors) or of
    region=[x, y, width, height], saves it as a PNG and shows it to you.
    Coordinates are always desktop pixels. The preview may be scaled
    down: multiply preview coordinates by preview_scale, then add the
    region's x, y.

    Planning a macro: 1) take the whole desktop to find the windows,
    2) take the region of one window with mark=True: elements get red
    numbers, 3) pass a number to make_anchor. You never have to guess
    pixel coordinates of a button."""
    info = screenshot(path, region, mark)
    if "error" in info:
        return ToolResult(content=info["error"], structured_content=info)
    image = _load(info["path"])
    scale = max(1.0, image.shape[1] / VIEW_MAX_WIDTH)
    if mark:
        image = _draw_marks(image, json.loads(_marks_file(info["path"]).read_text())["elements"], scale)
    if scale > 1:
        image = cv2.resize(image, None, fx=1 / scale, fy=1 / scale, interpolation=cv2.INTER_AREA)
    info["preview_scale"] = round(scale, 4)
    png = cv2.imencode(".png", image)[1].tobytes()
    return ToolResult(
        content=[json.dumps(info), Image(data=png, format="png").to_image_content()],
        structured_content=info,
    )


@mcp.tool(annotations={
    "title": "Make an anchor",
    "readOnlyHint": False,  # saves a PNG
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
})
def make_anchor(source: str, path: str, element: int | None = None,
                region: list[int] | None = None) -> dict:
    """Cuts an anchor for run_macro out of an earlier screenshot and
    saves it at path. source: the screenshot's path. Choose the target by
    element (its red number, from mark=True) or by region=[x, y, w, h]
    in desktop pixels. Checks that the anchor is unique in that
    screenshot; if it isn't, takes in more of the surroundings until it
    is. Returns 'at': put it into a macro step unchanged and it points
    to the middle of what you chose. Keep anchors on fixed parts of a
    window (icons, labels), not on content that scrolls or changes."""
    try:
        image = _load(source)
        marks_file = _marks_file(source)
        marks = json.loads(marks_file.read_text()) if marks_file.exists() else {"region": [0, 0], "elements": []}
        ox, oy = marks["region"][:2]
        if (element is None) == (region is None):
            raise ValueError("give either element or region")
        if element is not None:
            if not 1 <= element <= len(marks["elements"]):
                raise ValueError(f"no element {element}; this screenshot has {len(marks['elements'])} "
                                 "(numbers need mark=True)")
            x, y, w, h = marks["elements"][element - 1]
        else:
            x, y, w, h = region[0] - ox, region[1] - oy, region[2], region[3]
        height, width = image.shape[:2]
        for margin in (0, 10, 25, 50, 90):
            x0, y0 = max(0, x - margin), max(0, y - margin)
            box = [x0, y0, min(width, x + w + margin) - x0, min(height, y + h + margin) - y0]
            piece, _, _ = _crop(image, box if margin else [x, y, w, h])
            saved = _save(piece, path)
            try:
                hit = _locate(image, saved)
            except ValueError:  # jednolity kolor: weź więcej otoczenia
                continue
            if hit["found"]:
                at = {"anchor": saved}
                dx, dy = x + w // 2 - hit["x"], y + h // 2 - hit["y"]
                if dx or dy:
                    at |= {"dx": dx, "dy": dy}
                return {"at": at, "size": hit["box"][2:], "margin": margin}
        Path(saved).unlink()
        raise ValueError("this fragment repeats on the screen even with its surroundings; choose a more "
                         "distinctive element nearby and reach the target with dx, dy")
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(annotations={
    "title": "Check screen for an anchor",
    "readOnlyHint": True,
    "openWorldHint": False,
})
def check_screen(anchor: str | list[str], region: list[int] | None = None,
                 threshold: float = DEFAULT_THRESHOLD, timeout: float = 0) -> dict:
    """Looks for an anchor image on the screen without using a model.
    anchor: PNG path, or a list of variants (e.g. light and dark theme).
    timeout > 0 keeps looking for that many seconds. Returns found,
    score (0-1), the center x, y and the matched box. found=False with
    reason 'ambiguous' means two places match equally well: use a more
    distinctive anchor or narrow the region."""
    try:
        deadline = time.monotonic() + timeout
        while True:
            hit = _locate(_grab(), anchor, region, threshold)
            if hit["found"] or time.monotonic() >= deadline:
                return hit
            time.sleep(0.2)
    except Exception as e:
        return {"found": False, "error": str(e)}


# --- makro ---------------------------------------------------------------

# krok -> (pola wymagane, pola opcjonalne)
STEPS: dict[str, tuple[set, set]] = {
    "click": ({"at"}, {"button", "count"}),
    "move": ({"at"}, set()),
    "drag": ({"from", "to"}, set()),
    "scroll": ({"clicks"}, {"at"}),
    "key": ({"keys"}, set()),
    "type": ({"text"}, set()),
    "wait": ({"seconds"}, set()),
    "wait_for": ({"anchor"}, {"region", "threshold", "timeout", "gone"}),
    "wait_stable": (set(), {"region", "timeout"}),
    "wait_clipboard": (set(), {"timeout"}),
    "capture": ({"name", "at", "size"}, set()),
    "checkpoint": ({"ask"}, {"region", "every"}),
}


def _fill(value: Any, params: dict) -> Any:
    """'{nazwa}' -> wartość parametru; samo '{nazwa}' zachowuje typ."""
    if isinstance(value, str):
        for name, given in params.items():
            if value == f"{{{name}}}":
                return given
            value = value.replace(f"{{{name}}}", str(given))
        return value
    if isinstance(value, dict):
        return {k: _fill(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, params) for v in value]
    return value


def _check_anchor(anchor: Any, captured: set[str]) -> None:
    for item in anchor if isinstance(anchor, list) else [anchor]:
        if not isinstance(item, str):
            raise ValueError("anchor must be a PNG path or a list of them")
        if item.startswith("$"):
            if item[1:] not in captured:
                raise ValueError(f"{item} is used, but no capture step creates it")
        else:
            _load(item)


def _validate(steps: list[dict]) -> None:
    """Sprawdza całe makro przed pierwszym ruchem myszy."""
    if not steps:
        raise ValueError("the macro has no steps")
    captured = {s.get("name") for s in steps if s.get("do") == "capture"}
    for i, step in enumerate(steps):
        try:
            kind = step.get("do")
            if kind not in STEPS:
                raise ValueError(f"unknown step {kind!r}; known: {', '.join(STEPS)}")
            required, optional = STEPS[kind]
            fields = set(step) - {"do", "note", "once"}
            if missing := required - fields:
                raise ValueError(f"missing {sorted(missing)}")
            if extra := fields - required - optional:
                raise ValueError(f"unknown fields {sorted(extra)}")
            for field in ("at", "from", "to"):
                if field not in step:
                    continue
                point = step[field]
                if not isinstance(point, dict) or not ("anchor" in point or {"x", "y"} <= set(point)):
                    raise ValueError(f"'{field}' needs an anchor, or x and y")
                if extra := set(point) - {"anchor", "dx", "dy", "region", "threshold", "timeout", "x", "y"}:
                    raise ValueError(f"unknown fields in '{field}': {sorted(extra)}")
                if "anchor" in point:
                    _check_anchor(point["anchor"], captured)
            if kind == "wait_for":
                _check_anchor(step["anchor"], captured)
            if kind == "key":
                parse_chord(step["keys"])
            if kind == "click" and step.get("button", "left") not in BUTTONS:
                raise ValueError(f"unknown button {step['button']!r}")
            if kind == "checkpoint" and step.get("every", 1) < 1:
                raise ValueError("'every' must be at least 1")
        except ValueError as e:
            raise ValueError(f"step {i}: {e}") from None


def _clipboard() -> str:
    """Skrót zawartości schowka — treść nie trafia do wyniku ani logu."""
    proc = subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=5)
    return hashlib.sha1(proc.stdout).hexdigest()


@contextmanager
def _exclusive():
    """Jedno makro naraz na całym komputerze: mysz jest jedna."""
    with (control.state_dir() / "macro.lock").open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another macro is using the mouse and keyboard right now") from None
        yield


class _Run:
    def __init__(self, device, run_dir: Path, clipboard: str | None, deadline: float):
        self.device = device
        self.run_dir = run_dir
        self.clipboard = clipboard
        self.deadline = deadline

    def sleep(self, seconds: float):
        control.check_stop()
        if time.monotonic() + seconds > self.deadline:
            raise MacroStop("max_seconds exceeded")
        time.sleep(seconds)

    def anchor(self, anchor):
        if isinstance(anchor, list):
            return [self.anchor(a) for a in anchor]
        return str(self.run_dir / f"{anchor[1:]}.png") if anchor.startswith("$") else anchor

    def find(self, spec: dict, timeout: float = 3.0, gone: bool = False, shot=None) -> dict:
        anchor = self.anchor(spec["anchor"])
        limit = time.monotonic() + spec.get("timeout", timeout)
        while True:
            hit = _locate(_grab() if shot is None else shot, anchor, spec.get("region"),
                          spec.get("threshold", DEFAULT_THRESHOLD))
            shot = None
            seen = hit["found"] or hit.get("reason", "").startswith("ambiguous")
            if (gone and not seen) or (not gone and hit["found"]):
                return hit
            if time.monotonic() >= limit:
                reason = "still visible" if gone else hit["reason"]
                closest = f", closest match at {hit['x']}, {hit['y']}" if "x" in hit else ""
                raise MacroStop(f"anchor {spec['anchor']}: {reason} (score {hit['score']}{closest})")
            self.sleep(0.2)

    def point(self, spec: dict, shot=None) -> tuple[float, float]:
        if "anchor" in spec:
            hit = self.find(spec, shot=shot)
            return hit["x"] + spec.get("dx", 0), hit["y"] + spec.get("dy", 0)
        return spec["x"] + spec.get("dx", 0), spec["y"] + spec.get("dy", 0)

    def do(self, step: dict):
        kind = step["do"]
        device = self.device
        if kind == "click":
            device.move(*self.point(step["at"]))
            self.sleep(0.05)
            device.click(step.get("button", "left"), step.get("count", 1))
        elif kind == "move":
            device.move(*self.point(step["at"]))
        elif kind == "drag":
            shot = _grab() if "anchor" in step["from"] or "anchor" in step["to"] else None
            start, end = self.point(step["from"], shot), self.point(step["to"], shot)
            device.drag(*start, *end)
        elif kind == "scroll":
            if "at" in step:
                device.move(*self.point(step["at"]))
                self.sleep(0.05)
            device.scroll(step["clicks"])
        elif kind == "key":
            device.key(step["keys"])
        elif kind == "type":
            device.type(step["text"])
        elif kind == "wait":
            self.sleep(step["seconds"])
        elif kind == "wait_for":
            self.find(step, timeout=10.0, gone=step.get("gone", False))
        elif kind == "wait_stable":
            limit = time.monotonic() + step.get("timeout", 10.0)
            before = _crop(_grab(), step.get("region"))[0]
            while True:
                self.sleep(0.2)
                now = _crop(_grab(), step.get("region"))[0]
                # 0,2% pikseli: migający kursor tekstowy to jeszcze nie ruch
                if (cv2.absdiff(before, now).max(axis=2) > 12).mean() < 0.002:
                    break
                if time.monotonic() >= limit:
                    raise MacroStop("the screen did not stop changing")
                before = now
        elif kind == "wait_clipboard":
            limit = time.monotonic() + step.get("timeout", 3.0)
            while (now := _clipboard()) == self.clipboard:
                if time.monotonic() >= limit:
                    raise MacroStop("clipboard did not change")
                self.sleep(0.1)
            self.clipboard = now
        elif kind == "capture":
            x, y = self.point(step["at"])
            w, h = step["size"]
            piece, _, _ = _crop(_grab(), [x - w // 2, y - h // 2, w, h])
            _save(piece, self.run_dir / f"{step['name']}.png")


@mcp.tool(annotations={
    "title": "Run screen macro",
    "readOnlyHint": False,
    "destructiveHint": True,   # klika w prawdziwych aplikacjach
    "idempotentHint": False,
    "openWorldHint": True,
})
def run_macro(macro: str | list[dict], confirm: str, params: dict | None = None,
              repeat: int = 1, pause: float = 0.15, max_seconds: float = 300,
              resume: dict | None = None, record: str | None = None) -> dict:
    """Replays a sequence of mouse/keyboard steps in desktop apps,
    without a model in the loop. Takes over the user's mouse and
    keyboard while it runs, so requires confirm='EXECUTE'; without it
    the macro is only validated. The first run shows a system dialog
    the user must accept.

    macro: path to a JSON file holding a list of steps, or the list
    itself. '{name}' in any text is replaced from params. Steps:
    - {"do":"click","at":POINT,"button":"left","count":1}
    - {"do":"move","at":POINT}
    - {"do":"drag","from":POINT,"to":POINT} (e.g. selecting text)
    - {"do":"scroll","clicks":5,"at":POINT} (positive = down)
    - {"do":"key","keys":"ctrl+c"}, {"do":"type","text":"..."}
    - {"do":"wait","seconds":1}; prefer the conditions below
    - {"do":"wait_for","anchor":PNG,"timeout":10,"gone":false}
    - {"do":"wait_stable","timeout":10}: until scrolling, loading or an
      animation ends (optional region)
    - {"do":"wait_clipboard","timeout":3}: until the content differs
      from the previous wait_clipboard (or from the start)
    - {"do":"capture","name":"n","at":POINT,"size":[w,h]}: cuts an
      anchor out of the screen right now; later steps use it as "$n".
      Follows content that moves, e.g. a line of text across a scroll
    - {"do":"checkpoint","ask":"...","region":[x,y,w,h],"every":5}:
      pauses and hands control back to you, every N-th repetition
    POINT is {"anchor":PNG or [variants],"dx":0,"dy":0} (offset from the
    anchor's center; optional region, threshold, timeout) or {"x","y"}.
    Any step may carry a "note", and "once":true to run it only in the
    first repetition.

    Plan it one step at a time: call this with a single step and
    record=<macro.json>. A step that worked is appended to that file; if
    it fails, only that step needs fixing. Then replay the file with
    repeat.

    Put a checkpoint before anything irreversible (send, delete, pay)
    and ask the user there. Returns status 'done', 'paused' (look at
    screenshot, answer 'ask' yourself, then call again with the same
    arguments plus resume=<the returned resume>) or 'stopped' (the
    screen didn't match; nothing more was clicked; resume continues at
    the failed step). For repeats, use it as a run_pipeline step instead:
    that can be watched, stopped and corrected while it works."""
    try:
        steps = macro if isinstance(macro, list) else json.loads(Path(macro).expanduser().read_text("utf-8"))
        steps = _fill(steps, params or {})
        _validate(steps)
        if repeat < 1:
            raise ValueError("repeat must be at least 1")
    except Exception as e:
        return {"status": "invalid", "error": str(e)}
    if confirm != CONFIRM_TOKEN:
        return {"status": "invalid", "error": f"the macro is valid, but confirm='{CONFIRM_TOKEN}' "
                                              "is required — nothing was clicked."}

    resume = resume or {}
    iteration, index = resume.get("iteration", 0), resume.get("step", 0)
    run_dir = Path(resume.get("run_dir") or tempfile.mkdtemp(prefix="rigid-macro-"))
    started = time.monotonic()
    clipboard = resume.get("clipboard")
    run = None

    def report(status: str, **extra) -> dict:
        return {"status": status, "iteration": iteration, "step": index,
                "seconds": round(time.monotonic() - started, 1), **extra}

    def picture(region=None) -> str | None:
        try:
            return _save(_crop(_grab(), region)[0], run_dir / f"{iteration}-{index}.png")
        except Exception:
            return None

    try:
        uses_clipboard = any(s["do"] == "wait_clipboard" for s in steps)
        clipboard = clipboard or (_clipboard() if uses_clipboard else None)
        with _exclusive(), PortalInput() as device:
            run = _Run(device, run_dir, clipboard, time.monotonic() + max_seconds)
            while iteration < repeat:
                while index < len(steps):
                    step = steps[index]
                    control.check_stop()
                    control.progress(f"repetition {iteration + 1}/{repeat}, macro step {index}: {step['do']}")
                    if step.get("once") and iteration > 0:
                        pass
                    elif step["do"] == "checkpoint":
                        if (iteration + 1) % step.get("every", 1) == 0:
                            following = {"iteration": iteration, "step": index + 1,
                                         "run_dir": str(run_dir), "clipboard": run.clipboard}
                            return report("paused", ask=step["ask"],
                                          screenshot=picture(step.get("region")), resume=following)
                    else:
                        run.do(step)
                        run.sleep(pause)
                    index += 1
                iteration, index = iteration + 1, 0
    except Exception as e:
        here = {"iteration": iteration, "step": index, "run_dir": str(run_dir),
                "clipboard": run.clipboard if run else clipboard}
        if isinstance(e, control.Stopped):
            raise control.Stopped(str(e), here) from None
        return report("stopped", error=str(e) or type(e).__name__, resume=here,
                      failed_step=steps[index] if index < len(steps) else None, screenshot=picture())
    shutil.rmtree(run_dir, ignore_errors=True)  # kotwice z capture i zrzuty już niepotrzebne
    if record:
        target = Path(record).expanduser()
        known = json.loads(target.read_text("utf-8")) if target.exists() else []
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(known + steps, ensure_ascii=False, indent=1), "utf-8")
        return report("done", recorded_steps=len(known) + len(steps))
    return report("done")
