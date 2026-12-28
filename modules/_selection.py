"""
modules/_selection.py — odczyt schowka wprost od pulpitu, bez zabierania klawiatury.

wl-paste zna tylko starszy protokół, więc na KWin czyta przez małe okienko i na chwilę
odbiera klawiaturę programowi, w którym ktoś pisze. Tutaj rozmawiamy z pulpitem sami, przez
ext-data-control-v1 (albo starszy odpowiednik wlr z tymi samymi numerami): pulpit mówi, kiedy
schowek się zmienił, i podaje treść przez rurę. Połączenie żyje tylko w czasie pracy klocka.

Wiadomość Wayland: numer obiektu, (długość << 16 | numer operacji), argumenty po 4 bajty.
"""

import os
import select
import socket
import struct
import time
from pathlib import Path

MANAGERS = ("ext_data_control_manager_v1", "zwlr_data_control_manager_v1")
DISPLAY, REGISTRY = 1, 2
TIMEOUT = 20


class NotSupported(Exception):
    """Pulpit nie daje dostępu do schowka tą drogą."""


class Selection:
    def __init__(self):
        name = Path(os.environ.get("WAYLAND_DISPLAY") or "wayland-0")
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(TIMEOUT)
        self.data, self.last, self.done = b"", REGISTRY, 0
        self.globals: dict[str, int] = {}
        self.offers: dict[int, list[str]] = {}          # obiekt -> typy, które podaje
        self.device = self.offer = 0
        try:
            self.socket.connect(str(name if name.is_absolute() else Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / name))
            self._send(DISPLAY, 1, struct.pack("=I", REGISTRY))
            self._sync()
            manager = next((m for m in MANAGERS if m in self.globals), None)
            if not manager or "wl_seat" not in self.globals:
                raise NotSupported("no data control")
            seat, control, self.device = self._bind("wl_seat"), self._bind(manager), self._new()
            self._send(control, 1, struct.pack("=II", self.device, seat))
            self._sync()                                # razem z tym przychodzi obecny schowek
        except OSError as e:
            self.close()
            raise NotSupported(str(e)) from None
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        self.socket.close()

    @property
    def types(self) -> list[str]:
        return self.offers.get(self.offer, [])

    def wait(self, seconds: float) -> None:
        """Wraca, gdy schowek się zmieni albo minie czas."""
        before, end = self.offer, time.monotonic() + seconds
        while self.offer == before and (left := end - time.monotonic()) > 0:
            if select.select([self.socket], [], [], left)[0]:
                self._receive()

    def read(self, kind: str) -> bytes:
        out, given = os.pipe()
        try:
            try:
                self._send(self.offer, 0, _text(kind), given)
            finally:
                os.close(given)
            parts, end = [], time.monotonic() + TIMEOUT
            while select.select([out], [], [], max(0, end - time.monotonic()))[0]:
                if not (part := os.read(out, 1 << 16)):
                    return b"".join(parts)
                parts.append(part)
            raise ValueError("the program that owns the clipboard does not answer")
        finally:
            os.close(out)

    # --- protokół -------------------------------------------------------------

    def _new(self) -> int:
        self.last += 1
        return self.last

    def _send(self, target: int, what: int, body: bytes, fd: int | None = None) -> None:
        message = struct.pack("=II", target, (8 + len(body)) << 16 | what) + body
        if fd is None:
            self.socket.sendall(message)
        else:
            socket.send_fds(self.socket, [message], [fd])

    def _bind(self, name: str) -> int:
        made = self._new()
        self._send(REGISTRY, 0, struct.pack("=I", self.globals[name]) + _text(name) + struct.pack("=II", 1, made))
        return made

    def _sync(self) -> None:
        asked = self._new()
        self._send(DISPLAY, 0, struct.pack("=I", asked))
        while self.done != asked:
            self._receive(asked)

    def _receive(self, asked: int = 0) -> None:
        if not (got := self.socket.recv(1 << 16)):
            raise ConnectionError("the desktop closed the connection")
        self.data += got
        while len(self.data) >= 8:
            target, head = struct.unpack_from("=II", self.data)
            size = head >> 16
            if len(self.data) < size:
                return
            body, self.data = self.data[8:size], self.data[size:]
            self._event(target, head & 0xFFFF, body, asked)

    def _event(self, target: int, what: int, body: bytes, asked: int) -> None:
        if target == DISPLAY and what == 0:
            raise ConnectionError(f"the desktop refused: {_read_text(body, 8)[0]}")
        if target == REGISTRY and what == 0:
            self.globals.setdefault(_read_text(body, 4)[0], struct.unpack_from("=I", body)[0])
        elif target == asked and asked:
            self.done = asked
        elif target in self.offers and what == 0:
            self.offers[target].append(_read_text(body, 0)[0])
        elif target == self.device and self.device and what == 0:
            self.offers[struct.unpack("=I", body)[0]] = []
        elif target == self.device and self.device and what == 1:
            self.offer = struct.unpack("=I", body)[0]
            for old in [o for o in self.offers if o != self.offer]:
                self._drop(old)
        elif target == self.device and self.device and what == 2:
            raise ConnectionError("the desktop closed the clipboard")
        elif target == self.device and self.device and what == 3 and (primary := struct.unpack("=I", body)[0]) and primary != self.offer:
            self._drop(primary)             # zaznaczenie myszą, nie schowek

    def _drop(self, offer: int) -> None:
        if self.offers.pop(offer, None) is not None:
            self._send(offer, 1, b"")


def _text(value: str) -> bytes:
    raw = value.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def _read_text(body: bytes, at: int) -> tuple[str, int]:
    size = struct.unpack_from("=I", body, at)[0]
    return body[at + 4:at + 3 + size].decode("utf-8", "replace"), at + 4 + size + -size % 4
