"""Klocki schowka. Schowek jest sztuczny."""

import socket
import struct
import threading
import time

import cv2
import numpy as np
import pytest

from modules import _desk as desk
from modules import _selection as selection
from modules import clipboard
from test_engine import said, until
from test_graph import engine  # noqa: F401
from test_session import WORD

PNG = cv2.imencode(".png", np.zeros((4, 6, 3), np.uint8))[1].tobytes()


class Clip:
    """Schowek i połączenie z nim naraz."""

    def __init__(self):
        self.data, self.types, self.opened = b"", [], 0

    def put(self, data, *types):
        self.data, self.types = data, list(types or ["text/plain", "UTF8_STRING"])

    def __enter__(self):
        self.opened += 1
        return self

    def __exit__(self, *_):
        pass

    def read(self, kind):
        assert kind in self.types
        return self.data

    def wait(self, seconds):
        time.sleep(0.02)


@pytest.fixture
def clip(monkeypatch):
    fake = Clip()
    monkeypatch.setattr(clipboard, "Selection", lambda: fake)
    monkeypatch.setattr(desk.subprocess, "run", lambda command, input=b"", **k: fake.put(input, command[-1]))
    monkeypatch.setattr(desk, "_own_clip", "")
    return fake


def go(e, *steps, name="z"):
    e.op_create("user", name, steps=list(steps))
    e.op_run("user", name)
    return allowed(e, name)


def allowed(e, name="z"):
    run = until(e, name)
    if run["status"] == "waiting":
        e.op_allow("user", name)
        run = until(e, name, status=lambda r: r["status"] != "waiting")
        run = until(e, name)
    return run


def read(**args):
    return {"block": "read_clipboard", "args": args, "save_as": "s"}


LOG = {"block": "log", "args": {"text": "{s}"}}


def test_text_now_after_one_consent(engine, clip):  # noqa: F811
    clip.put("żółw\n2".encode())
    engine.op_create("user", "z", steps=[read(), LOG])
    engine.op_run("user", "z")
    run = until(engine, "z")
    assert run["status"] == "waiting" and clip.opened == 0           # przed zgodą nawet nie zagląda
    engine.op_allow("user", "z")
    assert said(until(engine, "z")) == ["żółw\n2"]
    engine.op_run("user", "z")
    assert until(engine, "z")["status"] == "done"                   # drugi raz nie pyta


def test_a_picture_and_copied_files(engine, clip, tmp_path):  # noqa: F811
    clip.put(PNG, "image/png")
    run = go(engine, read(what="image"), LOG)
    path = said(run)[0]
    assert path.endswith(".png") and open(path, "rb").read() == PNG
    clip.put(b"file:///home/jan/Moje%20zdj%C4%99cie.jpg\r\nfile:///b.txt\r\n", "text/uri-list")
    assert said(go(engine, read(), LOG, name="p")) == ["/home/jan/Moje zdjęcie.jpg\n/b.txt"]


@pytest.mark.parametrize("data, types, what, error", [
    (b"", None, "any", "clipboard is empty"), (b"tekst", ["text/plain"], "image", "no picture"), (PNG, ["image/png"], "text", "no text"),
    (b"Sekret99", ["text/plain", "x-kde-passwordManagerHint"], "any", "password manager")])
def test_nothing_to_take(engine, clip, data, types, what, error):  # noqa: F811
    if types:
        clip.put(data, *types)
    run = go(engine, read(what=what), LOG)
    assert error in run["error"] and "Sekret99" not in str(run)


def test_each_round_waits_for_the_next_copied_text(engine, clip):  # noqa: F811
    clip.put(b"stare")

    def user():
        for text in (b"raz", b"raz", b"dwa"):
            time.sleep(0.8)
            clip.put(text)
    engine.op_create("user", "z", steps=[{"block": "repeat", "args": {"times": 2}, "steps": [
        read(when="new", timeout=6), LOG, {"block": "set_clipboard", "args": {"content": "przerobione {s}"}}]}])
    engine.op_run("user", "z")
    until(engine, "z")
    engine.op_allow("user", "z")
    thread = threading.Thread(target=user)
    thread.start()
    run = until(engine, "z", status=lambda r: r["status"] in ("done", "failed"), seconds=10)
    thread.join()
    assert said(run) == ["raz", "dwa"], run["error"]              # ani „stare”, ani to, co włożyło samo makro
    assert clip.data == b"przerobione dwa"


def test_waiting_ends(engine, clip):  # noqa: F811
    clip.put(b"stare")
    assert "nothing new was copied within 1 s" in go(engine, read(when="new", timeout=1))["error"]


def test_set_clipboard(engine, clip, tmp_path):  # noqa: F811
    (tmp_path / "a.png").write_bytes(PNG)
    assert go(engine, {"block": "set_clipboard", "args": {"content": ["a", "b"]}})["status"] == "done" and clip.data == b"a\nb"
    go(engine, {"block": "set_clipboard", "args": {"content": str(tmp_path / "a.png"), "what": "image"}}, name="o")
    assert clip.types == ["image/png"] and clip.data[:4] == b"\x89PNG"
    assert "cannot read image" in go(engine, {"block": "set_clipboard", "args": {"content": "/brak.png", "what": "image"}}, name="b")["error"]


def test_a_password_does_not_go_to_the_clipboard(engine, clip):  # noqa: F811
    engine.op_create("user", "h", steps=[{"block": "ask", "args": {"question": "?", "answer": "password", "popup": False}}, {"block": "set_clipboard", "args": {"content": "{answer}"}}])
    engine.op_run("user", "h")
    until(engine, "h")
    engine.op_resume("user", "h", answer=WORD)
    assert "can't take a password" in until(engine, "h")["error"] and clip.data == b""


def test_paths_only_from_file_addresses():
    assert clipboard._paths("https://a.pl/x y") == "https://a.pl/x y"


# --- rozmowa z pulpitem -----------------------------------------------------------

class Desktop:
    """Kawałek pulpitu Wayland: rejestr, schowek i podawanie treści przez rurę."""

    def __init__(self, folder, manager="ext_data_control_manager_v1"):
        self.manager, self.device, self.ids, self.texts, self.dropped = manager, 0, 0xFF000000, {}, []
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(folder / "wayland-t"))
        self.server.listen()
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def send(self, target, what, body=b""):
        self.peer.sendall(struct.pack("=II", target, (8 + len(body)) << 16 | what) + body)

    def copy(self, text, *types, primary=False):
        offer, self.ids = self.ids, self.ids + 1
        self.texts[offer] = text
        self.send(self.device, 0, struct.pack("=I", offer))
        for kind in types:
            self.send(offer, 0, selection._text(kind))
        self.send(self.device, 3 if primary else 1, struct.pack("=I", offer))

    def serve(self):
        self.peer, _ = self.server.accept()
        data, fds = b"", []
        while True:
            try:
                got, new, *_ = socket.recv_fds(self.peer, 65536, 4)
            except OSError:
                return
            if not got:
                return
            data, fds = data + got, fds + list(new)
            while len(data) >= 8 and len(data) >= (size := struct.unpack_from("=II", data)[1] >> 16):
                target, head = struct.unpack_from("=II", data)
                self.request(target, head & 0xFFFF, data[8:size], fds)
                data = data[size:]

    def request(self, target, what, body, fds):
        if (target, what) == (1, 1):
            for n, name in enumerate(("wl_compositor", "wl_seat", self.manager), 1):
                self.send(2, 0, struct.pack("=I", n) + selection._text(name) + struct.pack("=I", 1))
        elif (target, what) == (1, 0):
            self.send(struct.unpack("=I", body)[0], 0, struct.pack("=I", 0))
        elif target == 2:
            name, at = selection._read_text(body, 4)
            if name == self.manager:
                self.control = struct.unpack_from("=II", body, at)[1]
        elif what == 1 and target in self.texts:
            self.dropped.append(target)
        elif target in self.texts:
            with open(fds.pop(0), "wb") as out:
                out.write(self.texts[target])
        elif target == self.control and what == 1:
            self.device = struct.unpack_from("=I", body)[0]
            self.copy(b"pierwszy", "text/plain")


@pytest.fixture
def wayland(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("w")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-t")
    return folder


def test_reading_from_the_desktop(wayland):
    there = Desktop(wayland)
    with selection.Selection() as clip:
        assert clip.types == ["text/plain"] and clip.read("text/plain") == b"pierwszy"
        started = time.monotonic()
        clip.wait(0.3)
        assert time.monotonic() - started >= 0.29
        there.copy(b"zaznaczone", "text/plain", primary=True)
        long = "ż".encode() * 300_000
        threading.Timer(0.2, lambda: there.copy(long, "text/plain;charset=utf-8", "x-inny")).start()
        clip.wait(5)
        assert time.monotonic() - started < 3
        assert clip.types == ["text/plain;charset=utf-8", "x-inny"] and clip.read("text/plain;charset=utf-8") == long
        assert len(clip.offers) == 1
    there.thread.join(2)
    assert len(there.dropped) == 2


def test_without_the_protocol_wl_paste_reads_once(wayland, monkeypatch):
    Desktop(wayland, manager="cos_innego")
    with pytest.raises(selection.NotSupported):
        selection.Selection()
    monkeypatch.setenv("WAYLAND_DISPLAY", "nie-ma")
    monkeypatch.setattr(desk, "clip_types", lambda: ["text/plain", ""])
    monkeypatch.setattr(desk, "clip_text", lambda: "żółw")
    ctx = clipboard_context()
    assert clipboard.read_clipboard(ctx, "now", "any", 1) == "żółw"
    with pytest.raises(ValueError, match="doesn't say when"):
        clipboard.read_clipboard(ctx, "new", "any", 1)


def clipboard_context():
    from engine.blocks import Context
    return Context(allowed=("clipboard",))
