"""Szukanie wycinków na sztucznym zrzucie i kody klawiszy."""

import cv2
import numpy as np
import pytest

from modules import _picture as pic
from modules._portal import keysym, parse_chord


class Screen:
    """Szum jako tło i 'przycisk' z charakterystycznym wzorem w podanych miejscach."""

    def __init__(self, folder):
        rng = np.random.default_rng(1)
        self.background = rng.integers(200, 215, (300, 400, 3), dtype=np.uint8)
        self.button = rng.integers(0, 255, (20, 40, 3), dtype=np.uint8)
        self.anchor = pic.save(self.button, folder / "button.png")

    def find(self, *places, **args):
        image = self.background.copy()
        for x, y in places:
            image[y:y + 20, x:x + 40] = self.button
        return pic.locate(image, args.pop("anchor", self.anchor), **args)


@pytest.fixture
def screen(tmp_path):
    return Screen(tmp_path)


def test_anchor_is_found_where_it_is_now(screen):
    hit = screen.find((222, 111))
    assert hit["found"] and (hit["x"], hit["y"]) == (242, 121)


def test_missing_ambiguous_and_flat_anchors_are_not_found(screen, tmp_path):
    assert screen.find()["found"] is False
    hit = screen.find((10, 10), (200, 200))
    assert not hit["found"] and "ambiguous" in hit["reason"]
    assert screen.find((10, 10), (200, 200), region=[150, 150, 200, 140])["found"]
    flat = tmp_path / "flat.png"
    cv2.imwrite(str(flat), np.full((20, 20, 3), 128, np.uint8))
    with pytest.raises(ValueError, match="flat"):
        screen.find(anchor=str(flat))
    with pytest.raises(ValueError, match="outside"):
        screen.find(region=[390, 0, 40, 20])


def test_greyed_out_button_is_not_the_enabled_one(screen):
    screen.button = (screen.button * 0.35 + 150).astype(np.uint8)
    hit = screen.find((100, 50))
    assert not hit["found"] and hit["score"] > 0.95 and "shade" in hit["reason"]


def test_elements_are_numbered(screen):
    screen.background[:] = 210
    screen.background[50:70, 100:140] = screen.button
    (x, y, w, h), = pic.elements(screen.background)
    assert abs(x + w / 2 - 120) <= 2 and abs(y + h / 2 - 60) <= 2


def test_keys():
    assert parse_chord("Ctrl+Shift+V") == [29, 42, 47]
    assert [keysym(c) for c in "aó\nł"] == [0x61, 0xF3, 0xFF0D, 0x01000142]
