"""Układ okna: wykrywanie obrazu, przykłady, „nie wiem” i praca w grafie. Strony są narysowane."""

import cv2
import numpy as np
import pytest

from engine import blocks
from engine.blocks import Context, load_modules
from engine.core import Engine
from modules import _layout as look
from modules import _reading as reading
from modules import sight
from test_engine import until
from test_graph import Draw

CHANCE = np.random.default_rng(5)


def page(kind, seed=0, dark=False):
    """Strona 900x600. main: duże pole i trzy kafle, list: lewa kolumna i wiersze, text: sama kolumna tekstu."""
    words, back, ink = np.random.default_rng(seed), (30, 28, 27) if dark else (255, 255, 255), (220, 220, 220) if dark else (40, 40, 40)
    image = np.full((600, 900, 3), back, np.uint8)

    def text(x, y, w, rows):
        for n in range(rows):
            said = "".join(words.choice(list("abcdeghklmnoprstuwyz   "), int(w / 9 * words.uniform(0.6, 1))))
            cv2.putText(image, said, (x, y + 22 * n), cv2.FONT_HERSHEY_SIMPLEX, 0.45, ink, 1, cv2.LINE_AA)
    if kind == "main":
        image[60:300] = (160, 90, 30)
        for n in range(3):
            image[340:560, 60 + 270 * n:300 + 270 * n] = (70, 60, 60) if dark else (235, 235, 235)
            text(75 + 270 * n, 370, 200, 4)
    elif kind == "list":
        image[:, :200] = (60, 50, 50) if dark else (240, 236, 232)
        text(20, 60, 150, 20)
        text(240, 60, 620, 24)
    else:
        text(250, 60, 400, 24)
    return image


def photo(h, w):
    rough = cv2.resize(CHANCE.integers(0, 255, (h // 20, w // 20, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(rough + CHANCE.normal(0, 4, (h, w, 3)), 0, 255).astype(np.uint8)


# --- obraz w tekście -----------------------------------------------------------

@pytest.mark.parametrize("dark", [False, True])
def test_a_photo_in_a_text_is_found_where_it_is(dark):
    image = page("text", dark=dark)
    assert look.pictures(image, 60) == []
    image[200:360, 300:520] = photo(160, 220)
    (x, y, w, h), = look.pictures(image, 60)
    assert max(abs(x - 300), abs(y - 200), abs(w - 220), abs(h - 160)) <= 24
    assert look.pictures(image, 200) == []


def test_panels_and_smooth_colours_are_not_pictures():
    assert look.pictures(page("main"), 60) == look.pictures(page("list"), 60) == []
    image = page("text")
    image[100:300, 250:650] = np.linspace((200, 60, 90), (90, 120, 240), 400).astype(np.uint8)
    assert look.pictures(image, 60) == []


def test_a_flat_drawing_counts_but_a_big_heading_does_not():
    drawing, heading = page("text"), page("text")
    for image in (drawing, heading):
        image[180:400, 240:660] = 255
    cv2.circle(drawing, (400, 290), 70, (40, 160, 40), -1)
    cv2.putText(heading, "WODA", (270, 340), cv2.FONT_HERSHEY_DUPLEX, 4, (40, 40, 40), 22, cv2.LINE_AA)
    assert look.pictures(drawing, 60) == []                                     # bez szukania napisów tylko zdjęcia
    assert len(look.pictures(drawing, 60, lambda part: [])) == 1
    assert look.pictures(heading, 60, lambda part: [[0, 0, part.shape[1], part.shape[0]]]) == []


# --- porównywanie układów ---------------------------------------------------------

@pytest.fixture
def home(tmp_path):
    for kind in ("main", "list"):
        for seed in (1, 2):
            look.add(str(tmp_path), "Strony", kind, page(kind, seed))
    return str(tmp_path)


@pytest.mark.parametrize("dark", [False, True])
def test_other_words_and_a_dark_theme_are_still_the_same_layout(home, dark):
    for kind in ("main", "list"):
        far = look.compare(home, "strony", ["main", "list"], page(kind, 9, dark), None)
        other = "list" if kind == "main" else "main"
        assert far[kind] < look.LEAD * far[other] and look.alike(far[kind]) >= 50


def test_examples_are_limited_removable_and_shared_by_name(home):
    for seed in range(look.MOST + 2):
        count = look.add(home, " STRONY ", "Main", page("main", seed))
    assert count == look.MOST
    found = look.manage(home, "strony")
    assert found["names"] == ["STRONY"] and len(found["examples"]) == look.MOST + 2
    gone = found["examples"][0]["id"]
    look.compare(home, "strony", ["list"], page("list"), None)                  # policzone liczby znikają razem z obrazem
    assert len(look.manage(home, "strony", "remove", example=gone)["examples"]) == look.MOST + 1
    assert not list(look.folder(home, "strony").glob(f"{gone}*"))
    with pytest.raises(ValueError, match="gone"):
        look.example_file(home, "strony", gone)
    with pytest.raises(ValueError, match="gone"):
        look.example_file(home, "strony", "../index")
    assert look.manage(home, "strony", "clear") == {"names": [], "examples": []}


def test_a_frame_compares_only_that_part(home):
    """Poza ramką wszystko jest inne, a przykłady to nadal całe okna."""
    now = page("list", 7)
    now[:, 450:] = photo(600, 450)
    box = [0, 0, 440, 600]
    far = look.compare(home, "strony", ["main", "list"], now, box)
    assert look.alike(far["list"]) >= 50 > look.alike(look.compare(home, "strony", ["list"], now, None)["list"])
    wide = cv2.copyMakeBorder(now, 0, 0, 0, 100, cv2.BORDER_REPLICATE)
    assert look.compare(home, "strony", ["list"], wide, [0, 0, 950, 600]) == {}     # okno na przykładzie było mniejsze


# --- klocki ------------------------------------------------------------------------

@pytest.fixture
def screen(monkeypatch):
    """Okno 900x600 w miejscu (50, 30) pulpitu."""
    now = {"page": page("main")}

    def view(shared, near=False):
        image = np.zeros((700, 1000, 3), np.uint8)
        image[30:630, 50:950] = now["page"]
        return image
    monkeypatch.setattr(blocks, "SETTLE", 0)
    monkeypatch.setattr(sight.desk, "view", view)
    monkeypatch.setattr(sight.desk, "area", lambda shared, wide=False: [50, 30, 900, 600])
    monkeypatch.setattr(sight, "_ask_for_hands", lambda ctx: None)
    monkeypatch.setattr(sight, "_to_front", lambda ctx: False)
    monkeypatch.setattr(reading, "boxes", lambda home, part, progress: [[0, 0, part.shape[1], part.shape[0]]])
    return now


@pytest.fixture
def block(home, screen):
    ctx = Context(settings={"home": home})

    def _block(name, **args):
        b = load_modules()[name]
        out = b.run(ctx, **{**{n: f.default for n, f in b.fields.items()}, **args})
        return out, ctx
    return _block


def test_has_picture_answers_or_counts_also_in_a_frame(block, screen):
    assert block("has_picture")[0] == "no"
    screen["page"] = page("text")
    screen["page"][100:260, 600:800] = photo(160, 200)
    assert block("has_picture")[0] == "yes"
    out, ctx = block("has_picture", what="number")
    assert out == 1 and ctx.way == "yes" and ctx.shot
    frame = {"anchor": "a", "page": "b", "box": [0, 0, 560, 600]}
    assert block("has_picture", at=frame)[0] == "no"
    with pytest.raises(ValueError, match="at least 40"):
        block("has_picture", smallest=10)


def test_layout_says_unsure_and_learns_from_the_answer(block, screen):
    ask = {"layouts": "strony", "options": ["main", "list"]}
    out, ctx = block("layout", **ask)
    assert out["answer"] == out["best"] == "main" and out["similarity"] >= 50
    screen["page"] = page("text", 3)
    screen["page"][80:560, 20:880] = photo(480, 860)
    out, ctx = block("layout", **{**ask, "options": ["main", "list", "article"]})
    assert out["answer"] == "unsure" and "Bez przykładów: article" in ctx.window_text
    block("teach_layout", layouts="Strony", answer="article")
    assert block("layout", **{**ask, "options": ["main", "list", "article"]})[0]["answer"] == "article"
    block("teach_layout", layouts="Strony", answer="article")
    with pytest.raises(ValueError, match="no block has looked"):
        block("teach_layout", layouts="Strony", answer="article")


@pytest.mark.parametrize("args, error", [({"options": [" "]}, "at least one"), ({"options": ["Unsure"]}, "can't be named"), ({"layouts": "inne"}, "no examples"),
                                         ({"layouts": " "}, "needs a name"), ({"similarity": 101}, "from 0 to 100")])
def test_wrong_settings_are_explained(block, args, error):
    with pytest.raises(ValueError, match=error):
        block("layout", **{"layouts": "strony", "options": ["main"], **args})


def test_in_a_graph_every_layout_has_its_own_way(home, screen, tmp_path):
    """Nieznany układ -> pytanie -> zapamiętany przykład, a za drugim razem gotowa droga."""
    engine = Engine(tmp_path)
    g = Draw(engine)
    kinds = ["main", "list", "article"]
    g.add("look", "layout", layouts="strony", options=kinds)
    g.add("pic", "has_picture")
    g.add("ask", "ask", question="Co to?", answer="one_of", options=kinds, popup=False)
    g.add("teach", "teach_layout", layouts="strony")
    g.add("yes", "log", text="obraz")
    g.link("start.start -> look.enter", "look.unsure -> ask.enter", "ask.case.article -> teach.enter", "ask.result -> teach.field.answer",
           "look.case.article -> pic.enter", "pic.yes -> yes.enter")
    screen["page"] = page("text", 3)
    screen["page"][80:560, 20:880] = photo(480, 860)
    assert g.run()["status"] == "waiting"
    engine.op_resume("user", "g", "article")
    assert until(engine, "g")["status"] == "done"
    run = g.run()
    assert run["status"] == "done", run
    assert run["steps"][g.ids["look"]]["way"] == "case.article" and [e["text"] for e in run["log"]] == ["obraz"]
