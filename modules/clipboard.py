"""
modules/clipboard.py — schowek bez okna i bez myszy.

Kopiowanie z programu i wklejanie do niego to klocki „Kopiuj z okna” i „Wklej tekst”
(modules/screen.py). Te tutaj tylko czytają schowek i go ustawiają. Schowek czytamy
wyłącznie wtedy, gdy makro dojdzie do klocka, nigdy w tle.
"""

import hashlib
import time
from urllib.parse import unquote, urlparse

from engine.blocks import Gives, Module, choice, long_text, number
from modules import _desk as desk
from modules._selection import NotSupported, Selection

MODULE = Module("clipboard", "Schowek")
TEXTS = ("text/uri-list", "text/plain;charset=utf-8", "UTF8_STRING", "text/plain", "STRING")
SECRET = "x-kde-passwordManagerHint"        # tak menedżery haseł oznaczają to, czego nie wolno nigdzie zapisywać


@MODULE.block("read_clipboard", "Odczytaj schowek", "Returns what is in the clipboard, without a window or the mouse: the text, or the path of a PNG for a picture. when=new waits until "
              "the user copies something else, and each round of a loop gets the next one. To copy from an app yourself use copy, which also clicks or presses ctrl+c.",
              help="Bierze to, co jest teraz w schowku: tekst albo obraz. Nie potrzebuje okna ani myszy.\n\n"
                   "Z ustawieniem „gdy skopiuję coś nowego” makro czeka, aż coś skopiujesz, a w pętli każdy obrót dostaje następną rzecz. Ta sama treść skopiowana drugi raz nie jest nowa. "
                   "Gdy to makro ma kliknąć „Kopiuj”, użyj „Kopiuj z okna”. Obraz zapisuje do pliku i daje jego ścieżkę. Schowek czyta tylko wtedy, gdy makro dojdzie "
                   "do tego klocka, a haseł skopiowanych z menedżera haseł nie bierze. Przy pierwszym użyciu w makrze zapyta o zgodę.\n\n"
                   "Przykład: kopiujesz po kolei fragmenty z różnych stron, a makro w pętli dopisuje każdy do pliku z notatkami.",
              gives=Gives("schowek", "text", "Rozdział 1. …"), kind="clipboard",
              when=choice("Kiedy", {"now": "to, co jest teraz", "new": "gdy skopiuję coś nowego"}, "now"),
              what=choice("Co wziąć", {"any": "tekst albo obraz", "text": "tylko tekst", "image": "tylko obraz"}, "any"),
              timeout=number("Czekaj najwyżej (sekundy)", 300, when={"when": ["new"]}))
def read_clipboard(ctx, when, what, timeout):
    ctx.need_consent("clipboard", "", lasting=True)
    try:
        with _open() as clip:
            found = _now(clip, what) if when == "now" else _next(ctx, clip, what, timeout)
    except ConnectionError as e:
        raise ValueError(f"lost the clipboard: {e}") from None
    ctx.shared["clip"] = _mark(found)
    kind, data = found
    return desk.new_picture(ctx.settings["home"], data) if kind == "image" else data.decode("utf-8", "replace")


def _now(clip, what: str) -> tuple[str, bytes]:
    if (found := _look(clip, what)) is None:
        raise ValueError("the clipboard holds a password from a password manager; this block doesn't take it" if SECRET in clip.types else
                         "the clipboard is empty" if not clip.types else f"there is no {'picture' if what == 'image' else 'text'} in the clipboard")
    return found


def _next(ctx, clip, what: str, timeout: float) -> tuple[str, bytes]:
    if isinstance(clip, _Once):
        raise ValueError("this desktop doesn't say when the clipboard changes")
    known, end = ctx.shared.get("clip") or _mark(_look(clip, "any")), time.monotonic() + timeout
    ctx.progress("czeka, aż coś skopiujesz")
    while True:
        seen, found = clip.types, _look(clip, what)
        if found and _mark(found) not in (known, desk.own_clip()):
            return found
        while clip.types is seen:
            if time.monotonic() >= end:
                raise ValueError(f"nothing new was copied within {timeout:g} s")
            clip.wait(0.2)
            ctx.check_stop()


@MODULE.block("set_clipboard", "Włóż do schowka", "Puts a text or a picture into the clipboard, without a window, so the user can paste it. To paste it into an app yourself use paste.",
              help="Wkłada tekst albo obraz do schowka, żebyś mógł go wkleić, gdzie chcesz. Niczego nie klika.\n\n"
                   "Gdy to makro ma wkleić, użyj „Wklej tekst”: sam wkłada do schowka i sprawdza, czy dotarła całość. Zastępuje to, co było w schowku. Hasła nie przyjmie, "
                   "bo zostałoby w historii schowka.\n\n"
                   "Przykład: na końcu makra włóż gotowy tekst i pokaż powiadomienie „możesz wkleić”.",
              kind="clipboard", content=long_text("Treść"), what=choice("Co to jest", {"text": "tekst", "image": "obraz z pliku"}, "text"))
def set_clipboard(ctx, content, what):
    data, kind = desk.for_clip(content, what)
    desk.set_clip(data, kind)
    ctx.show("Obraz jest w schowku." if what == "image" else f"W schowku, znaków: {len(data.decode())}.")


class _Once:
    """Odczyt przez wl-paste, gdy pulpit nie zna lepszego sposobu. Na zmianę nie da się tak czekać: odpytywanie zabierałoby klawiaturę."""

    def __init__(self):
        self.types = [t for t in desk.clip_types() if t]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, kind: str) -> bytes:
        return desk.clip_image() if kind.startswith("image/") else desk.clip_text().encode()


def _open():
    try:
        return Selection()
    except NotSupported:
        return _Once()


def _look(clip, what: str) -> tuple[str, bytes] | None:
    """(rodzaj, treść) ze schowka albo None, gdy nie ma tam nic odpowiedniego."""
    types = clip.types
    if not types or SECRET in types:
        return None
    if desk.is_image(types) and "text/uri-list" not in types:
        kind = "image/png" if "image/png" in types else next(t for t in types if t.startswith("image/"))
        data = clip.read(kind) if what != "text" else b""
        return ("image", data) if data else None
    kind = next((t for t in TEXTS if t in types), None)
    if what == "image" or kind is None:
        return None
    text = _paths(clip.read(kind).decode("utf-8", "replace"))
    return ("text", text.encode()) if text else None


def _paths(text: str) -> str:
    """Pliki skopiowane w menedżerze plików: zwykłe ścieżki zamiast adresów file://."""
    lines = text.split()
    return "\n".join(unquote(urlparse(line).path) for line in lines) if lines and all(line.startswith("file://") for line in lines) else text


def _mark(found: tuple[str, bytes] | None) -> str:
    return hashlib.sha256(found[1]).hexdigest() if found else ""
