"""
modules/_overlay.py — ramka i pasek nad innymi oknami w czasie nagrywania
w programie (modules/_live.py).

Ramka to cztery cienkie okienka wokół elementu, a pasek jest zwykłym obrazkiem.
Oba są oknami X11 z override-redirect: przez XWayland KWin trzyma je na wierzchu
i nigdy nie daje im fokusu, więc okienka rozszerzeń się nie zamykają.

Rysuje je osobny mały proces, tak jak klawisze w _escape.py: gdy silnik zniknie,
ramka, pasek i skrypt w KWin znikają razem z nim. Silnik pisze polecenia (JSON
w wierszu), a proces odpowiada „ready”, a potem tym, co mówi _kwin.watch.
"""

import json
import subprocess
import sys
import threading
from pathlib import Path

# element na obrazie | samo miejsce, bo niczego tu nie rozróżniam | element strony, przez wtyczkę
FOUND, PLACE, PAGE = "#3cc83c", "#f0a020", "#4c9dff"
BACK, TEXT, SOFT, CHIP, ALERT = "#1c1d21", "#f2f2f3", "#a5a7ad", "#34363d", "#ff8a80"
THICK, GAP = 3, 2


class Overlay:
    """rested(gdzie) woła, gdy mysz stanie. Bez X11 albo KWin nic nie robi i works jest False."""

    def __init__(self, rested):
        self.works, self.rested = False, rested
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.process = subprocess.Popen([sys.executable, "-m", "modules._overlay"], cwd=Path(__file__).parent.parent, text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._listen, daemon=True).start()
        self.ready.wait(5)

    def _listen(self) -> None:
        for line in self.process.stdout:
            if line == "ready\n":
                self.works = True
                self.ready.set()
            else:
                self.rested(json.loads(line))
        self.works = False
        self.ready.set()

    def _tell(self, **what) -> None:
        try:
            with self.lock:
                self.process.stdin.write(json.dumps(what) + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            self.works = False

    def bar(self, title: str, last: str, keys: list[tuple[str, str]], picture: str | None = None, alert: bool = False) -> None:
        self._tell(bar={"title": title, "last": last, "keys": keys, "picture": picture, "alert": alert})

    def frame(self, box: list[int], color: str, at: dict, size: tuple[int, int] | None = None) -> None:
        """box i size w pikselach pulpitu; at: gdzie mysz stała, gdy powstał obraz."""
        self._tell(frame=box, color=color, at=[at["x"], at["y"]], size=size)

    def hide(self) -> None:
        """Znika do następnego bar(), żeby nie wejść na zrzut."""
        self._tell(hide=True)

    def close(self) -> None:
        try:
            self.process.stdin.close()
            self.process.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()


# --- osobny proces --------------------------------------------------------

def _font(size: int):
    from PIL import ImageFont
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", "sans-serif:lang=pl"], capture_output=True, text=True, timeout=3).stdout
        return ImageFont.truetype(path, size)
    except (OSError, subprocess.SubprocessError):
        return ImageFont.load_default(size)


def draw_bar(title: str, last: str, keys: list, picture: str | None, alert: bool):
    """Dwa wiersze: co i ostatni krok, a pod nimi klawisze."""
    from PIL import Image, ImageDraw
    font, pad = _font(14), 12
    chips = [(k, what, font.getlength(k) + 14, font.getlength(what) + 18) for k, what in keys]
    width = int(max(sum(a + b + 6 for *_, a, b in chips) + 2 * pad - 18, 560))
    image = Image.new("RGB", (width, 74), BACK)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, width - 1, 73), outline=CHIP)
    pen.ellipse((pad, 17, pad + 10, 27), fill="#ff4d4d")

    def cut(text: str, room: float) -> str:
        if font.getlength(text) <= room:
            return text
        while text and font.getlength(text + "…") > room:
            text = text[:-1]
        return text + "…"
    title = cut(title, width * 0.4)
    pen.text((pad + 18, 22), title, fill=TEXT, font=font, anchor="lm")
    x, right = pad + 18 + font.getlength(title) + 20, width - pad
    if picture and Path(picture).is_file():
        small = Image.open(picture).convert("RGB")
        small.thumbnail((130, 28))
        right -= small.width
        image.paste(small, (int(right), 22 - small.height // 2))
        right -= 8
    pen.text((right, 22), cut(last, right - x), fill=ALERT if alert else SOFT, font=font, anchor="rm")
    x = pad
    for key, what, a, b in chips:
        pen.rounded_rectangle((x, 43, x + a, 63), 5, fill=CHIP)
        pen.text((x + a / 2, 53), key, fill=TEXT, font=font, anchor="mm")
        pen.text((x + a + 6, 53), what, fill=SOFT, font=font, anchor="lm")
        x += a + b + 6
    return image


class _Screen:
    def __init__(self):
        from Xlib import X, display
        from Xlib.ext import randr
        self.X, self.display = X, display.Display()
        self.root = self.display.screen().root
        self.size = self.root.get_geometry()
        self.monitors = [(m.x, m.y, m.width_in_pixels, m.height_in_pixels) for m in randr.get_monitors(self.root).monitors] \
            or [(0, 0, self.size.width, self.size.height)]
        self.edges = [self._window() for _ in range(4)]
        self.bar, self.shown, self.mouse, self.at = self._window(), False, None, None
        self.lock = threading.RLock()

    def _window(self):
        window = self.root.create_window(0, 0, 1, 1, 0, self.display.screen().root_depth, override_redirect=True)
        window.set_wm_class("rigid-overlay", "rigid-overlay")       # po tym _kwin.py wie, że to nie okno programu
        return window

    def frame(self, box: list[int], color: str, at: list[float], size: list[int] | None) -> None:
        with self.lock:
            if self.mouse is None or [self.mouse["x"], self.mouse["y"]] != at or not self.shown:
                return                          # mysz jest już gdzie indziej
            scale = self.size.width / size[0] if size else 1   # XWayland może liczyć piksele inaczej niż pulpit
            x, y, w, h = (round(v * scale) for v in box)
            x, y, w, h = x - GAP - THICK, y - GAP - THICK, w + 2 * (GAP + THICK), h + 2 * (GAP + THICK)
            for edge, (a, b, c, d) in zip(self.edges, ((x, y, w, THICK), (x, y + h - THICK, w, THICK), (x, y, THICK, h), (x + w - THICK, y, THICK, h))):
                edge.change_attributes(background_pixel=int(color[1:], 16))
                edge.configure(x=a, y=b, width=c, height=d, stack_mode=self.X.Above)
                edge.map()
                edge.clear_area()
            self.display.sync()

    def unframe(self) -> None:
        for edge in self.edges:
            edge.unmap()
        self.display.sync()

    def draw(self, **bar) -> None:
        image = draw_bar(**bar)
        with self.lock:
            pixmap = self.root.create_pixmap(image.width, image.height, self.display.screen().root_depth)
            pixmap.put_pil_image(pixmap.create_gc(), 0, 0, image)
            self.bar.change_attributes(background_pixmap=pixmap)
            self.bar.configure(width=image.width, height=image.height, stack_mode=self.X.Above)
            pixmap.free()
            self.shown, self.wide = True, image.size
            self._put()
            self.bar.map()
            self.bar.clear_area()
            self.display.sync()

    def _put(self) -> None:
        """Na dole monitora z myszą, a gdy mysz jest w tym miejscu, na górze."""
        x, y = (self.mouse["x"], self.mouse["y"]) if self.mouse else (0, 0)
        mx, my, mw, mh = next((m for m in self.monitors if m[0] <= x < m[0] + m[2] and m[1] <= y < m[1] + m[3]), self.monitors[0])
        w, h = self.wide
        left, low, high = mx + (mw - w) // 2, my + mh - h - 64, my + 12
        top = low - 40 <= y and left - 40 <= x < left + w + 40
        self.at = [left, high if top else low, w, h]
        self.bar.configure(x=self.at[0], y=self.at[1])

    def rested(self, where: dict | None) -> None:
        with self.lock:
            self.mouse = where
            if where is None:
                self.unframe()
            elif self.shown:
                self._put()
                self.display.sync()

    def hide(self) -> None:
        with self.lock:
            self.shown = False
            self.bar.unmap()
            self.unframe()


def main() -> None:
    from modules import _kwin
    screen, going = _Screen(), True

    def tell(where: dict | None) -> None:
        screen.rested(where)
        if where:
            print(json.dumps({**where, "bar": screen.at}), flush=True)     # będzie w tym miejscu na zrzucie
    eyes = threading.Thread(target=_kwin.watch, args=(tell, lambda: going))
    eyes.start()
    print("ready", flush=True)
    for line in sys.stdin:
        what = json.loads(line)
        if "bar" in what:
            screen.draw(**what["bar"])
        elif "frame" in what:
            screen.frame(what["frame"], what["color"], what["at"], what["size"])
        else:
            screen.hide()
    going = False
    eyes.join()


if __name__ == "__main__":
    main()
