"""Klocki ekranowe na sztucznym pulpicie — bez prawdziwej myszy i ekranu."""

import json

import cv2
import numpy as np
import pytest

from blocks import screen
from blocks.portal import keysym, parse_chord


class Desktop:
    """Szum jako tło; 'button' to charakterystyczny wzór, który można przesuwać."""

    def __init__(self):
        rng = np.random.default_rng(1)
        self.background = rng.integers(200, 215, (300, 400, 3), dtype=np.uint8)
        self.button = rng.integers(0, 255, (20, 40, 3), dtype=np.uint8)
        self.places = [(100, 50)]
        self.clipboard = "0"
        self.events = []

    def grab(self):
        image = self.background.copy()
        for x, y in self.places:
            image[y:y + 20, x:x + 40] = self.button
        return image

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.events.append("closed")

    def __getattr__(self, name):
        if name not in {"move", "click", "drag", "scroll", "key", "type"}:
            raise AttributeError(name)
        return lambda *args: self.events.append((name, *args))


@pytest.fixture
def desktop(monkeypatch):
    fake = Desktop()
    monkeypatch.setattr(screen, "_grab", fake.grab)
    monkeypatch.setattr(screen, "_clipboard", lambda: fake.clipboard)
    monkeypatch.setattr(screen, "PortalInput", lambda: fake)
    return fake


@pytest.fixture
def anchor(desktop, tmp_path):
    path = tmp_path / "button.png"
    cv2.imwrite(str(path), desktop.button)
    return str(path)


@pytest.fixture
def run(call):
    return lambda *steps, **kw: call("screen_run_macro", macro=list(steps),
                                     **{"confirm": "EXECUTE", "pause": 0, **kw})


def test_screenshot_region_becomes_anchor(call, desktop, tmp_path):
    full = call("screen_screenshot", path=str(tmp_path / "full.png"))
    assert full["region"] == [0, 0, 400, 300]
    desktop.places = [(300, 200)]  # ekran zmienił się po zrzucie
    made = call("screen_make_anchor", source=full["path"], path=str(tmp_path / "a.png"), region=[100, 50, 40, 20])
    hit = call("screen_check_screen", anchor=made["at"]["anchor"])
    assert (hit["found"], hit["x"], hit["y"]) == (True, 320, 210)
    assert "outside" in call("screen_screenshot", region=[390, 0, 40, 20])["error"]


def test_check_screen_missing_ambiguous_flat(call, desktop, anchor, tmp_path):
    desktop.places = []
    assert call("screen_check_screen", anchor=anchor)["found"] is False
    desktop.places = [(10, 10), (200, 200)]
    hit = call("screen_check_screen", anchor=anchor)
    assert not hit["found"] and "ambiguous" in hit["reason"]
    assert call("screen_check_screen", anchor=anchor, region=[150, 150, 200, 140])["found"]
    flat = tmp_path / "flat.png"
    cv2.imwrite(str(flat), np.full((20, 20, 3), 128, np.uint8))
    assert "flat" in call("screen_check_screen", anchor=str(flat))["error"]


def test_macro_clicks_where_the_anchor_is_now(run, desktop, anchor):
    desktop.places = [(222, 111)]
    result = run({"do": "click", "at": {"anchor": anchor, "dx": 5}},
                 {"do": "key", "keys": "ctrl+v"}, repeat=2)
    assert (result["status"], result["iteration"]) == ("done", 2)
    assert desktop.events == [("move", 247, 121), ("click", "left", 1), ("key", "ctrl+v")] * 2 + ["closed"]


def test_macro_stops_instead_of_clicking_blind(run, desktop, anchor):
    desktop.places = []
    result = run({"do": "click", "at": {"anchor": anchor, "timeout": 0}}, {"do": "key", "keys": "enter"})
    assert result["status"] == "stopped" and "not found" in result["error"]
    assert result["screenshot"]
    assert desktop.events == ["closed"]


@pytest.mark.parametrize("step, message", [
    ({"do": "fly"}, "unknown step"),
    ({"do": "click"}, "missing ['at']"),
    ({"do": "click", "at": {"x": 1}}, "needs an anchor"),
    ({"do": "key", "keys": "ctrl+nope"}, "unknown key"),
    ({"do": "click", "at": {"anchor": "/missing.png"}}, "cannot read image"),
    ({"do": "wait_for", "anchor": "$line"}, "no capture step"),
])
def test_invalid_macro_never_starts(run, desktop, step, message):
    result = run({"do": "key", "keys": "a"}, step)
    assert result["status"] == "invalid" and "step 1" in result["error"] and message in result["error"]
    assert desktop.events == []


def test_macro_needs_confirm(run, desktop):
    assert "EXECUTE" in run({"do": "key", "keys": "a"}, confirm="")["error"]
    assert desktop.events == []


def test_checkpoint_pauses_and_resumes(run, desktop):
    steps = [{"do": "key", "keys": "a"}, {"do": "checkpoint", "ask": "ok?", "every": 2}, {"do": "key", "keys": "b"}]
    first = run(*steps, repeat=3)
    assert (first["status"], first["ask"], first["iteration"]) == ("paused", "ok?", 1)
    assert run(*steps, repeat=3, resume=first["resume"])["status"] == "done"
    assert [e[1] for e in desktop.events if e != "closed"] == ["a", "b", "a", "b", "a", "b"]


def test_captured_anchor_follows_moving_content(run, desktop, anchor, monkeypatch):
    monkeypatch.setattr(screen.time, "sleep", lambda s: None)
    capture = {"do": "capture", "name": "line", "at": {"x": 120, "y": 60}, "size": [40, 20]}
    pause = {"do": "checkpoint", "ask": "?"}
    first = run(capture, pause, {"do": "move", "at": {"anchor": "$line"}})
    desktop.places = [(100, 10)]  # przewinięte
    run(capture, pause, {"do": "move", "at": {"anchor": "$line"}}, resume=first["resume"])
    assert ("move", 120, 20) in desktop.events


def test_wait_clipboard(run, desktop):
    stale = run({"do": "wait_clipboard", "timeout": 0})
    assert stale["status"] == "stopped" and "clipboard" in stale["error"]


def test_macro_file_with_params_in_pipeline(pipeline, desktop, tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps([{"do": "type", "text": "Hi {who}"}, {"do": "scroll", "clicks": "{n}"}]))
    bad, ok = pipeline(
        {"block": "run_macro", "args": {"macro": str(path), "confirm": ""}, "on_error": "continue"},
        {"block": "run_macro", "args": {"macro": str(path), "confirm": "EXECUTE", "params": {"who": "Jan", "n": 3}}},
    )
    assert ok["ok"] and not bad["ok"]
    assert desktop.events[:2] == [("type", "Hi Jan"), ("scroll", 3)]


def test_keys():
    assert parse_chord("Ctrl+Shift+V") == [29, 42, 47]
    assert [keysym(c) for c in "aó\nł"] == [0x61, 0xF3, 0xFF0D, 0x01000142]


def test_numbered_element_becomes_clickable(call, run, desktop, tmp_path):
    desktop.background[:] = 210
    shot = call("screen_screenshot", path=str(tmp_path / "w.png"), region=[50, 20, 300, 200], mark=True)
    assert shot["elements"] == 1
    made = call("screen_make_anchor", source=shot["path"], path=str(tmp_path / "a.png"), element=1)
    assert run({"do": "move", "at": made["at"]})["status"] == "done"
    _, x, y = desktop.events[0]
    assert abs(x - 120) <= 2 and abs(y - 60) <= 2
    assert "no element 2" in call("screen_make_anchor", source=shot["path"], path="/tmp/x.png", element=2)["error"]


def test_repeated_element_takes_in_surroundings(call, run, desktop, tmp_path):
    desktop.places = [(60, 50), (200, 50)]
    desktop.background[45:75, 245:255] = 0  # tylko drugi ma obok kreskę
    shot = call("screen_screenshot", path=str(tmp_path / "s.png"))
    made = call("screen_make_anchor", source=shot["path"], path=str(tmp_path / "a.png"), region=[200, 50, 40, 20])
    assert made["margin"] > 0
    run({"do": "move", "at": made["at"]})
    assert desktop.events[0] == ("move", 220, 60)


def test_record_keeps_only_steps_that_worked(run, desktop, anchor, tmp_path):
    macro = tmp_path / "m.json"
    assert run({"do": "key", "keys": "a"}, record=str(macro))["recorded_steps"] == 1
    desktop.places = []
    failed = run({"do": "click", "at": {"anchor": anchor, "timeout": 0}}, record=str(macro))
    assert failed["failed_step"]["do"] == "click"
    assert json.loads(macro.read_text()) == [{"do": "key", "keys": "a"}]


def test_once_and_wait_stable(run, desktop, monkeypatch):
    monkeypatch.setattr(screen.time, "sleep", lambda s: None)
    run({"do": "key", "keys": "a", "once": True}, {"do": "wait_stable"}, {"do": "key", "keys": "b"}, repeat=2)
    assert [e[1] for e in desktop.events if e != "closed"] == ["a", "b", "b"]
    frames = iter(range(100))
    monkeypatch.setattr(screen, "_grab", lambda: np.full((50, 50, 3), next(frames) % 2 * 200, np.uint8))
    assert "stop changing" in run({"do": "wait_stable", "timeout": 0})["error"]


def test_corrected_macro_in_a_run_continues_where_it_stopped(call, desktop, anchor, monkeypatch):
    clicks = {"do": "click", "at": {"anchor": anchor, "timeout": 0}}
    typed = {"do": "key", "keys": "a"}

    def vanish_after_two(chord):
        desktop.events.append(("key", chord))
        if len([e for e in desktop.events if e[0] == "key"]) == 2:
            desktop.places = []
    desktop.key = vanish_after_two

    def step(*steps):
        return {"block": "run_macro", "args": {"macro": list(steps), "confirm": "EXECUTE", "repeat": 3, "pause": 0}}
    run = call("run_pipeline", steps=[step(typed, clicks)])
    assert run["status"] == "failed" and run["steps"][0]["continues_at"] == {"iteration": 1, "step": 1}
    call("run_edit", run_id=run["run_id"], step=1, new=step(typed, {"do": "click", "at": {"x": 1, "y": 1}}))
    assert call("run_resume", run_id=run["run_id"])["status"] == "done"
    assert [e[0] for e in desktop.events if e[0] in ("key", "click")] == ["key", "click"] * 3


def test_greyed_out_button_is_not_the_enabled_one(call, run, desktop, anchor):
    enabled = desktop.button
    desktop.button = (enabled * 0.35 + 150).astype(np.uint8)
    hit = call("screen_check_screen", anchor=anchor)
    assert not hit["found"] and hit["score"] > 0.95 and "shade" in hit["reason"]
    assert run({"do": "wait_for", "anchor": anchor, "gone": True, "timeout": 0})["status"] == "done"
