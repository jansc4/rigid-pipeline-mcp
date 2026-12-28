"""Klocki ekranowe i nagrywanie na sztucznym pulpicie: bez KDE, myszy i schowka."""

import json
import threading
import time

import cv2
import numpy as np
import pytest

from engine import macros as m
from engine import blocks
from engine.blocks import Context
from engine.core import Engine
from engine.macros import MacroError
from modules import _desk as desk
from modules import _picture as pic
from modules import llm, screen


class Desktop:
    """Pulpit 500x400 z jednym oknem i wzorzystymi przyciskami; pamięta, co zrobiono."""

    def __init__(self):
        rng = np.random.default_rng(1)
        self.back = np.full((400, 500, 3), 240, np.uint8)
        self.looks = {n: cv2.resize(rng.integers(0, 255, (5, 10, 3), dtype=np.uint8), (60, 24), interpolation=cv2.INTER_NEAREST)
                      for n in ("a", "b", "menu")}
        self.shown = {"a": (60, 60), "b": (200, 60)}
        self.window = [20, 20, 400, 300]
        self.open = [{"id": "{1}", "title": "Czytnik - Opera", "app": "opera"}]
        self.clip, self.events, self.on = b"", [], {}
        self.size = (400, 500)

    def grab(self):
        image = self.back.copy()
        for name, (x, y) in self.shown.items():
            image[y:y + 24, x:x + 60] = self.looks[name]
        return image

    def info(self, uid):
        return next(({"rect": self.window, **w, "normal": True} for w in self.open if w["id"] == uid), None)

    def __enter__(self):
        return self

    def close(self):
        self.events.append(("closed",))

    def move(self, x, y):
        self.at = (x, y)

    def click(self, button, count=1):
        hit = next((n for n, (x, y) in self.shown.items() if x <= self.at[0] < x + 60 and y <= self.at[1] < y + 24), None)
        self.events.append(("click", button, count, hit))
        self.on.get((button, hit), lambda: None)()

    def key(self, chord):
        self.events.append(("key", chord))
        self.on.get(chord, lambda: None)()

    def type(self, text):
        self.events.append(("type", text))

    def drag(self, *points):
        self.events.append(("drag", *points))

    def scroll(self, clicks):
        self.events.append(("scroll", clicks))

    def clicks(self):
        return [e[3] for e in self.events if e[0] == "click"]


class Escape:
    """Skrót globalny bez KDE: pressed() to naciśnięcie Esc przez człowieka."""

    def __init__(self, pressed, desktop):
        self.pressed, self.desktop, self.taken = pressed, desktop, False

    def on(self):
        self.taken = True

    def off(self):
        self.taken = False
        self.desktop.events.append(("esc free",))

    close = off


@pytest.fixture
def pc(monkeypatch, tmp_path):
    fake = Desktop()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(desk.pic, "grab", fake.grab)
    monkeypatch.setattr(desk, "windows", lambda: [fake.info(w["id"]) for w in fake.open])
    monkeypatch.setattr(desk, "window_info", fake.info)
    monkeypatch.setattr(desk, "activate", lambda uid, always=False: fake.events.append(("front", uid)) or True)
    monkeypatch.setattr(desk, "PortalInput", lambda: fake)
    monkeypatch.setattr(desk, "_pages", {})
    monkeypatch.setattr(desk, "layout", lambda: {"order": [w["id"] for w in reversed(fake.open)], "screens": [[0, 0, 200, 300], [200, 0, 200, 300]]})
    monkeypatch.setattr(desk, "EscapeKey", lambda pressed: Escape(pressed, fake))
    monkeypatch.setattr(desk, "hands", desk._Hands())
    monkeypatch.setattr(desk, "clip_types", lambda: ["image/png"] if fake.clip[:4] == b"\x89PNG" else ["text/plain"] if fake.clip else [""])
    monkeypatch.setattr(desk, "clip_text", lambda: fake.clip.decode())
    monkeypatch.setattr(desk, "clip_image", lambda: fake.clip)
    monkeypatch.setattr(desk, "set_clip", lambda data, kind="": setattr(fake, "clip", data))
    monkeypatch.setattr(desk, "clear_clip", lambda: setattr(fake, "clip", b""))
    monkeypatch.setattr("modules.llm.SERVERS", [])
    monkeypatch.setattr(blocks, "SETTLE", 0)        # sztuczny program reaguje od razu
    yield fake
    desk.hands.close()


@pytest.fixture
def engine(pc, tmp_path):
    e = Engine(tmp_path / "engine")
    e.op_create("model", "w", desc="kopiuje rozdziały")
    return e


@pytest.fixture
def do(engine):
    def _do(block, by="user", save_as=None, **args):
        return engine.do(by, "w", {"block": block, "args": args, "save_as": save_as})
    return _do


def number(engine, shot, x, y):
    """Numer elementu, w którym leży punkt pulpitu."""
    info = json.loads((engine.folder / "shots" / f"{shot}.json").read_text())
    x, y = x - info["region"][0], y - info["region"][1]
    hits = [(b[2] * b[3], n) for n, b in enumerate(info["elements"], 1) if b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]]
    return min(hits)[1]


def run(engine, seconds=8):
    engine.op_run("user", "w")
    engine.wait("w", seconds)
    engine.op_allow("user", "w")
    engine.wait("w", seconds)
    return engine.runs["w"]


def test_model_needs_permission_then_clicks_by_number(engine, do, pc):
    first = do("window", by="model", name="opera")
    assert "allow this first: screen opera" in first["error"] and not pc.events
    assert engine.view(engine.macros["w"])["request"]["consent"] == "screen"
    with pytest.raises(MacroError, match="only the user"):
        engine.op_allow("model", "w")
    assert "has not answered yet" in engine.text(engine.wait("w", 0.1, asked=True))["next"]
    engine.op_allow("user", "w")
    assert "repeat your last macro_do" in engine.text(engine.macros["w"])["next"]
    seen = do("window", by="model", name="opera")
    assert seen["output"] == "Czytnik - Opera" and seen["image"].endswith("-marks.png")
    assert "next" not in engine.text(engine.macros["w"])
    assert do("click", by="model", at=number(engine, seen["shot"], 230, 70))["ok"]
    assert pc.clicks() == ["b"] and engine.view(engine.macros["w"])["request"] is None
    assert "no element 99" in pytest.raises(MacroError, do, "click", by="model", at=99).value.args[0]


def test_macro_finds_the_element_where_it_is_now(engine, do, pc):
    shot = do("window", name="opera")["shot"]
    do("click", at={"shot": shot, "x": 60, "y": 52})
    pc.shown["a"], pc.window, pc.events = (300, 200), [40, 40, 440, 300], []
    assert run(engine)["status"] == "done" and pc.clicks() == ["a"]
    pc.window = [20, 20, 200, 100]      # element jest na pulpicie, ale poza oknem
    assert run(engine)["status"] == "waiting" and pc.clicks() == ["a"]


def test_lost_element_is_pointed_out_and_the_macro_goes_on(engine, do, pc):
    shot = do("window", name="opera")["shot"]
    do("click", at={"shot": shot, "x": 60, "y": 52}, timeout=0)
    del pc.shown["a"]
    pc.events = []
    stuck = run(engine)
    assert stuck["status"] == "waiting" and stuck["ask"]["spot"] == "at" and pc.clicks() == []
    assert "macro_change that step" in engine.text(engine.macros["w"])["next"]
    engine.op_change("user", "w", 2, args={"at": {"shot": stuck["ask"]["shot"], "x": 200, "y": 52}})
    engine.op_resume("user", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "done" and pc.clicks() == ["b"]


@pytest.mark.parametrize("sure, status", [("yes", "done"), ("no", "waiting")])
def test_local_model_helps_only_when_it_is_sure(engine, do, pc, monkeypatch, sure, status):
    shot = do("window", name="opera")["shot"]
    do("click", at={"shot": shot, "x": 60, "y": 52}, timeout=0)
    del pc.shown["a"]
    pc.events = []

    class Server:
        url = "http://qwen"

        def __init__(self, *_):
            pass

        def pick(self, name):
            return "qwen"

        def sees(self, name):
            return True

        def ask(self, name, prompt, thinking, images=()):
            assert len(images) == 2
            return sure if "same control" in prompt else str(number(engine, sorted((engine.folder / "shots").glob("*-marks.png"))[-1].name[:16], 230, 70))

    monkeypatch.setattr(screen, "connect", lambda *_: Server())
    monkeypatch.setattr(llm, "Server", Server)
    assert run(engine)["status"] == status and pc.clicks() == (["b"] if status == "done" else [])


def test_menu_closed_by_our_own_window_is_opened_again(engine, do, pc):
    def menu(*_):
        pc.shown["menu"] = (120, 80)
    pc.on["right", "a"] = menu
    pc.on["left", "menu"] = lambda: (pc.shown.pop("menu"), setattr(pc, "clip", b"\x89PNG-data"))
    shot = do("window", name="opera")["shot"]
    shot = do("click", at={"shot": shot, "x": 60, "y": 52}, button="right")["shot"]
    info = json.loads((engine.folder / "shots" / f"{shot}.json").read_text())
    pc.shown.pop("menu")                # klik w okno makr zamyka menu
    out = do("copy", at={"shot": shot, "x": 150 - info["region"][0], "y": 90 - info["region"][1]})
    assert out["ok"], out
    assert pc.clicks() == ["a", "a", "menu"] and out["output"].endswith(".png")
    assert [s["block"] for s in engine.macros["w"]["steps"]] == ["window", "click", "copy"]


def test_copy_waits_for_new_content_and_restores_the_old(engine, do, pc):
    do("window", name="opera")
    pc.clip = b"stare"
    pc.on["ctrl+c"] = lambda: setattr(pc, "clip", "żółw".encode())
    assert do("copy")["output"] == "żółw"
    assert do("copy")["ok"]             # ta sama treść drugi raz to też nowa kopia
    pc.on.clear()
    assert "nothing was copied within 0 s" in do("copy", wait=0)["error"] and pc.clip == "żółw".encode()


def test_paste_checks_that_everything_arrived(engine, do, pc, monkeypatch):
    monkeypatch.setattr(Context, "sleep", lambda self, s: None)
    do("window", name="opera")
    field = {"limit": 1000}
    pc.on["ctrl+v"] = lambda: field.update(text=pc.clip[:field["limit"]])
    pc.on["ctrl+c"] = lambda: setattr(pc, "clip", field["text"])
    assert do("paste", content="raz\ndwa")["ok"] and field["text"] == b"raz\ndwa" and pc.clip == b"raz\ndwa"
    field["limit"] = 10
    assert "10 of 50 characters" in do("paste", content="x" * 50)["error"]


def test_wait_for_states(engine, do, pc):
    shot = do("window", name="opera")["shot"]
    at = {"shot": shot, "x": 60, "y": 52}
    assert do("wait_for", at=at)["ok"]
    assert "is still there" in do("wait_for", at=at, until="gone", timeout=0)["error"]
    normal = pc.looks["a"]
    pc.looks["a"] = (normal * 0.3 + 160).astype(np.uint8)
    assert do("wait_for", at=at, until="enabled", timeout=0)["ok"]
    assert "did not appear" in do("wait_for", at=at, timeout=0)["error"]
    del pc.shown["a"]
    assert do("wait_for", at=at, until="gone", timeout=0)["ok"] and do("wait_for", until="still", timeout=3)["ok"]
    assert "needs at" in do("wait_for")["error"]


def test_other_moves_and_window_mistakes(engine, do, pc):
    assert "open windows: Czytnik - Opera" in do("window", name="kokoro", timeout=0)["error"]
    pc.open.append({"id": "{2}", "title": "Poczta - Opera", "app": "opera"})
    assert "2 windows match" in do("window", name="opera")["error"]
    shot = do("window", name="Czytnik")["shot"]
    do("scroll", direction="up", amount=3)
    do("key", keys="ctrl+a", times=2)
    do("drag", start={"shot": shot, "x": 60, "y": 52}, end={"shot": shot, "x": 200, "y": 52})
    assert [e for e in pc.events if e[0] in ("scroll", "key", "drag")] == [("scroll", -3), ("key", "ctrl+a"), ("key", "ctrl+a"), ("drag", 80, 72, 220, 72)]
    assert "unknown key" in do("key", keys="ctrl+nope")["error"]
    pc.open = pc.open[1:]
    assert "is gone" in do("key", keys="a")["error"]


def test_note_returns_with_goal_progress_and_picture(engine, do, pc):
    do("window", name="opera")
    engine.op_add("model", "w", {"block": "repeat", "args": {"times": 4}, "steps": [
        {"block": "note", "args": {"note": "czy tekst się nie powtarza?", "every": 2}}]})
    out = run(engine)
    text = engine.text(engine.macros["w"])
    assert out["status"] == "waiting" and text["goal"] == "kopiuje rozdziały" and text["progress"] == "round 2 of 4"
    assert "czy tekst się nie powtarza?" in text["question"] and text["image"].endswith("-marks.png")
    engine.op_resume("model", "w", answer="ok")
    engine.wait("w", 5)
    assert engine.text(engine.macros["w"])["progress"] == "round 4 of 4"
    engine.op_resume("model", "w", answer="ok")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "done"


def test_pictures_and_anchors_are_only_read_from_their_folders(engine):
    for bad in ("../../etc/passwd", "x", "", "0" * 16):
        with pytest.raises(ValueError):
            desk.shot_file(str(engine.folder), bad)
        with pytest.raises(ValueError):
            desk.anchor_file(str(engine.folder), bad)
    with pytest.raises(MacroError, match="missing"):
        engine.op_add("model", "w", {"block": "click", "args": {"at": {"anchor": "../a.png"}}})


def test_escape_stops_the_macro_but_its_own_escape_does_not(engine, do, pc):
    shot = do("window", name="opera")["shot"]
    do("click", at={"shot": shot, "x": 60, "y": 52}, timeout=0)
    engine.op_add("user", "w", {"block": "key", "args": {"keys": "esc"}})
    engine.op_add("user", "w", {"block": "wait", "args": {"seconds": 5}})
    pc.on["left", "a"] = lambda: None
    pc.events = []
    engine.op_run("user", "w")
    engine.wait("w", 3)
    engine.op_allow("user", "w")
    end = time.monotonic() + 5
    while ("key", "esc") not in pc.events and time.monotonic() < end:
        time.sleep(0.02)
    assert pc.events[pc.events.index(("key", "esc")) - 1] == ("esc free",)      # klawisz makra idzie do aplikacji
    time.sleep(0.3)
    assert desk.hands.escape.taken
    desk.hands.escape.pressed()
    engine.wait("w", 2)
    assert engine.runs["w"]["status"] == "stopped" and not desk.hands.escape.taken


def test_windows_of_one_browser(engine, do, pc):
    """Człowiek wskazuje okno raz, a makro trzyma się go mimo innej karty i drugiego okna."""
    pc.open = [{"id": "{1}", "title": "Makra (Rigid Pipeline) – Opera", "app": "Opera GX"}, {"id": "{2}", "title": "Opera", "app": "Opera GX"}]
    assert do("window", name="Opera")["output"] == "Opera"
    pc.open[1]["title"] = "Poczta – Opera"
    assert do("window", name="Opera")["output"] == "Poczta – Opera"         # okno makr nie wchodzi w drogę
    pc.open.append({"id": "{3}", "title": "Rozdział {1} – Opera", "app": "Opera GX"})
    assert "2 windows match 'Opera'" in do("window", name="Opera")["error"]

    engine.op_create("user", "o", steps=[{"block": "window", "args": {"name": "Opera"}}])
    engine.op_run("user", "o")
    engine.wait("o", 3)
    ask = engine.runs["o"]["ask"]
    assert {w["title"] for w in ask["windows"]} == {"Poczta – Opera", "Rozdział {1} – Opera"}, ask
    assert "pick it with a button" in engine.text(engine.macros["o"])["next"]
    pick = {"name": "Opera", "id": "3", "title": "Rozdział {{1}} – Opera"}
    engine.op_change("user", "o", 1, args={"name": pick})
    engine.op_resume("user", "o")
    engine.wait("o", 3)
    engine.op_allow("user", "o")
    engine.wait("o", 5)
    assert engine.runs["o"]["status"] == "done" and "window picked by the user" in engine.text(engine.macros["o"])["steps"]
    assert next(iter(engine.runs["o"]["steps"].values()))["output"] == "Rozdział {1} – Opera"

    pc.open[2]["title"] = "Inna karta – Opera"
    assert do("window", name=pick)["output"] == "Inna karta – Opera"
    pc.open[2] = {"id": "{9}", "title": "Rozdział {1} – Opera", "app": "Opera GX"}     # przeglądarka ruszyła od nowa
    assert do("window", name=pick)["output"] == "Rozdział {1} – Opera"
    pc.open[1]["title"] = "Opera"
    pc.open[2]["title"] = "Zupełnie inna – Opera"
    assert "2 windows match" in do("window", name=pick)["error"]            # nie zgaduje


def test_which_of_two_windows(engine, do, pc):
    """Dwie Opery: pytanie na starcie, ostatnio używana albo ta na wybranym monitorze."""
    pc.open = [{"id": "{1}", "title": "Poczta – Opera", "app": "Opera GX", "rect": [0, 0, 150, 200]},
               {"id": "{2}", "title": "Zdjęcia – Opera", "app": "Opera GX", "rect": [210, 0, 150, 200]}]
    assert do("window", name="Opera", several="recent")["output"] == "Zdjęcia – Opera"
    pc.open.reverse()
    assert do("window", name="Opera", several="recent")["output"] == "Poczta – Opera"
    assert do("window", name="Opera", several="monitor", monitor=2)["output"] == "Zdjęcia – Opera"
    picked = {"name": "Opera", "id": "2", "title": "Zdjęcia – Opera", "app": "Opera GX"}
    assert do("window", name=picked, several="recent")["output"] == "Poczta – Opera"       # wskazane jest tylko po to, żeby znać program
    assert "2 windows match" in do("window", name="Opera", several="monitor", monitor=3)["error"]

    desk.own_page("DeepSeek")                       # okno makr jako karta DeepSeek Harness, z niej ruszyło makro
    pc.open.append({"id": "{3}", "title": "DeepSeek – Opera", "app": "Opera GX", "rect": [0, 0, 150, 200]})
    assert do("window", name="Opera", several="recent")["output"] == "Poczta – Opera"

    pc.events.clear()
    engine.op_create("user", "o", steps=[{"block": "log", "args": {"text": "start"}}, {"block": "window", "args": {"name": "Opera"}}])
    engine.op_run("user", "o")
    engine.wait("o", 3)
    run = engine.runs["o"]
    assert run["status"] == "waiting" and not run["log"] and not pc.events, run     # pyta, zanim cokolwiek zrobi
    assert [(w["title"], w["monitor"]) for w in run["ask"]["windows"]] == [("Poczta – Opera", 1), ("Zdjęcia – Opera", 2)]
    assert "macro_change step 2" in engine.text(engine.macros["o"])["next"]
    engine.op_change("user", "o", 2, args={"name": picked})
    engine.op_resume("user", "o")
    engine.wait("o", 3)
    engine.op_allow("user", "o")
    engine.wait("o", 5)
    assert run["status"] == "done" and len(run["log"]) == 1 and ("front", "{2}") in pc.events, run


def test_invisible_characters_in_titles():
    assert desk.clean("\u200eOpera\u200b \u2068x\u2069\n") == "Opera x"


@pytest.fixture
def press(engine, pc, monkeypatch):
    """Naciska klawisz nagrywania nad punktem pulpitu i zwraca błąd albo pusty tekst."""
    from modules import _live as live

    class Keys:
        def __init__(self, names, pressed):
            self.press, self.taken, self.works, self.open = pressed, [], True, True

        def on(self):
            pass

        def close(self):
            self.open = False

    class Bar:
        works = True

        def __init__(self, rested):
            self.rested, self.said, self.frames, self.shown = rested, [], [], False

        def bar(self, title, last, keys, picture=None, alert=False):
            self.said.append((last, bool(picture), alert))
            self.shown = True

        def frame(self, box, color, at, size):
            self.frames.append((box, color == live.FOUND))

        def hide(self):
            self.shown = False

        def close(self):
            self.works = False

    where = {"x": 0, "y": 0, "under": "{1}", "active": "{1}", "focus": "{1}"}
    monkeypatch.setattr(live, "GlobalKeys", Keys)
    monkeypatch.setattr(live, "Overlay", Bar)
    monkeypatch.setattr(live._kwin, "look", lambda: dict(where))
    monkeypatch.setattr(live.Live, "_notify", lambda self, text: None)
    pc.on["left", "a"] = lambda: setattr(pc, "clip", b"tekst")

    def _press(key, x, y):
        where.update(x=x, y=y)
        engine.live.keys.press(key)
        end = time.monotonic() + 10
        while (engine.live.busy or not engine.live.jobs.empty()) and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.05)
        return engine.live.error

    _press.where = where
    return _press


def test_recording_in_the_app_keeps_its_focus(engine, pc, press):
    """Klawisz nad elementem zapisuje krok i klika, a okno programu nie jest ruszane."""
    with pytest.raises(MacroError, match="only the user"):
        engine.op_live("model", "w")
    engine.op_live("user", "w", back="Makra w DSH")
    keys = engine.live.keys
    assert press("f8", 230, 72) == "" and press("f9", 90, 72) == ""
    steps = engine.macros["w"]["steps"]
    assert [s["block"] for s in steps] == ["window", "click", "copy"] and steps[0]["args"]["name"]["name"] == "Opera"
    assert pc.clicks() == ["b", "a"] and engine.runs["w"]["values"]["schowek"] == "tekst"
    assert len([e for e in pc.events if e[0] == "front"]) <= 1 + 2          # sam krok „Okno”; reszta to atrapa activate()
    where = press.where
    where["under"] = ""
    assert "no app window" in press("f8", 5, 5) and len(engine.macros["w"]["steps"]) == 3
    where["under"], pc.open[0]["title"] = "{1}", "Makra w DSH - Opera"
    assert "macro window" in press("f8", 230, 72)
    engine.op_live("user", "w", on=False)
    assert engine.live is None and not keys.open


def test_frame_bar_and_undo_while_recording(engine, pc, press, monkeypatch):
    engine.op_live("user", "w")
    live = engine.live
    hidden, grab = [], pic.grab
    monkeypatch.setattr(pic, "grab", lambda: hidden.append(live.overlay.shown) or grab())
    for x, found in ((90, True), (220, False)):
        live.overlay.frames.clear()
        live.overlay.rested({**press.where, "x": x, "y": 72 if found else 170})
        end = time.monotonic() + 3
        while not live.overlay.frames and time.monotonic() < end:
            time.sleep(0.02)
        box, seen = live.overlay.frames[-1]
        assert seen is found and box[0] <= x < box[0] + box[2]
    live.seen["bar"] = [60, 60, 100, 30]                # na starym obrazie element pod myszą zasłaniał pasek
    live.seen["image"][:] = 0
    live.overlay.frames.clear()
    live.overlay.rested({**press.where, "x": 90, "y": 72})
    end = time.monotonic() + 3
    while not live.overlay.frames and time.monotonic() < end:
        time.sleep(0.02)
    assert [found for _, found in live.overlay.frames] == [True]
    live.where = None                                   # dalej tylko zrzuty do kroków, a na nich nie ma paska
    time.sleep(0.2)
    hidden.clear()
    assert press("f8", 230, 72) == "" and live.overlay.said[-1] == ("Krok 2: Kliknij", True, False)
    assert hidden and not any(hidden) and live.overlay.shown
    assert press("f9", 90, 72) == ""
    assert press("f11", 0, 0) == "" and [s["block"] for s in engine.macros["w"]["steps"]] == ["window", "click"]
    assert press("f11", 0, 0) == "" and engine.macros["w"]["steps"] == []       # razem z krokiem „Okno”
    assert press("f11", 0, 0) == "" and "czego cofnąć" in live.overlay.said[-1][0]
    assert press("f8", 230, 72) == "" and len(engine.macros["w"]["steps"]) == 2
    engine.op_live("user", "w", on=False)
    assert not live.overlay.works


def test_recording_in_the_middle_of_a_macro(engine, do, pc, press):
    do("window", name="opera")
    engine.op_add("user", "w", {"block": "repeat", "args": {"times": 3}, "steps": [{"block": "log", "args": {"text": "koniec"}}]})
    loop = engine.macros["w"]["steps"][1]
    engine.op_live("user", "w", inside=loop["id"])
    assert engine.view(engine.macros["w"])["live"]["place"]["inside"] == loop["id"]
    assert press("f5", 220, 170) == "" and press("f8", 90, 72) == ""
    window, loop = engine.macros["w"]["steps"]
    assert [s["block"] for s in loop["steps"]] == ["log", "click", "click"]     # bez drugiego kroku „Okno”
    assert loop["steps"][1]["args"]["at"] == {"place": [50, 50]} and "anchor" in loop["steps"][2]["args"]["at"]
    assert press("f11", 0, 0) == "" and press("f8", 90, 72) == ""              # po cofnięciu dalej w tym samym miejscu
    assert [s["block"] for s in engine.macros["w"]["steps"][1]["steps"]] == ["log", "click", "click"]
    engine.op_live("user", "w", after=loop["steps"][0]["id"])
    assert press("f8", 230, 72) == ""
    pc.open.append({"id": "{2}", "title": "Notatki", "app": "kate"})
    press.where["under"] = "{2}"
    assert press("f8", 90, 72) == ""                                            # inne okno, więc z krokiem „Okno”
    assert [s["block"] for s in engine.macros["w"]["steps"][1]["steps"]] == ["log", "click", "window", "click", "click", "click"]
    with pytest.raises(MacroError):
        engine.op_live("user", "w", after="nie-ma")
    engine.op_live("user", "w", on=False)


def test_recording_on_the_preview_in_the_middle(engine, do, pc):
    assert engine.record_here("w") is None                                      # nie ma jeszcze kroku „Okno”
    do("window", name="opera")
    do("click", at={"shot": engine.record_here("w"), "x": 60, "y": 52})
    first = engine.macros["w"]["steps"][0]["id"]
    engine.runs.clear()                                                         # okno bierze z makra, a nie z ostatniego uruchomienia
    shot = engine.record_here("w", after=first)
    done = engine.do("user", "w", {"block": "click", "args": {"at": {"shot": shot, "x": 200, "y": 52}}}, after=first)
    assert done["ok"] and [s["id"] for s in engine.macros["w"]["steps"]][1] == done["step"] and pc.clicks() == ["a", "b"]


def test_step_done_where_the_macro_stands_is_not_repeated(engine):
    engine.op_create("user", "s", steps=[{"block": "log", "args": {"text": "a"}}, {"block": "log", "args": {"text": "{nic}"}}])
    engine.op_run("user", "s")
    engine.wait("s", 5)
    first, second = engine.macros["s"]["steps"]
    assert engine.do("user", "s", {"block": "log", "args": {"text": "teraz"}}, after=first["id"])["ok"]
    assert engine.runs["s"]["at"] == second["id"] and len(engine.macros["s"]["steps"]) == 3


def test_continue_from_an_earlier_step(engine):
    engine.op_create("user", "s", steps=[{"block": "log", "args": {"text": "a"}}, {"block": "log", "args": {"text": "b"}},
                                         {"block": "log", "args": {"text": "{nic}"}}])
    engine.op_run("user", "s")
    engine.wait("s", 3)
    engine.op_change("user", "s", 3, args={"text": "c"})
    engine.op_resume("user", "s", start=2)
    engine.wait("s", 3)
    assert [line["text"] for line in engine.runs["s"]["log"]] == ["a", "b", "b", "c"]


def test_window_after_a_tab_change_and_a_step_with_the_whole_title(engine, do, pc, monkeypatch):
    monkeypatch.setattr("modules.screen.LOOSE_WAIT", 0)
    pc.open = [{"id": "{1}", "title": "Kot – Opera", "app": "Opera GX"}, {"id": "{5}", "title": "Kokoro TTS", "app": "x"}]
    pick = {"name": "zdjecia.pl", "id": "77", "title": "Pies – Opera", "app": "Opera GX"}
    assert do("window", name="Pies – Opera")["output"] == do("window", name=pick)["output"] == "Kot – Opera"
    # nic nie pasuje: makro pyta człowieka, zamiast się wywrócić
    engine.op_create("user", "n", steps=[{"block": "window", "args": {"name": "zdjecia.pl", "timeout": 0}}])
    engine.op_run("user", "n")
    engine.wait("n", 3)
    engine.op_allow("user", "n")
    engine.wait("n", 3)
    ask = engine.runs["n"]["ask"]
    assert ask["none"] and [w["title"] for w in ask["windows"]] == ["Kot – Opera", "Kokoro TTS"]


def test_click_at_a_fixed_place(engine, do, pc):
    """Inne zdjęcie w tym samym miejscu: klik nie szuka obrazu."""
    shot = do("window", name="opera")["shot"]
    done = do("click", at={"shot": shot, "x": 60, "y": 52, "fixed": True}, button="right")
    assert done["ok"], done
    step = engine.macros["w"]["steps"][-1]
    assert step["args"]["at"] == {"place": [15.0, 17.3]} and "<place in the window: 15.0% 17.3%>" in engine.text(engine.macros["w"])["steps"]
    pc.shown = {"b": (60, 60)}                  # to samo miejsce, inny obraz
    pc.events = []
    engine.op_run("user", "w")
    engine.wait("w", 3)
    engine.op_allow("user", "w")
    engine.wait("w", 8)
    assert engine.runs["w"]["status"] == "done" and pc.clicks() == ["b"], engine.runs["w"]["error"]
    assert "percent" in str(pytest.raises(MacroError, do, "click", at={"place": [150, 0]}).value)
    assert "can recognise" in do("wait_for", at={"place": [50, 50]})["error"]
    engine.op_add("user", "w", {"block": "click", "args": {"at": {"shot": shot, "x": 60, "y": 52}}})
    assert engine.macros["w"]["steps"][-1]["args"]["at"]["was"] == [15.0, 17.3]


# --- wzorzec i rozpoznawanie ---

def label(text, scale=0.6):
    """Napis na gładkim tle z sąsiednimi słowami po obu stronach."""
    image = np.full((40, 420, 3), 30, np.uint8)
    cv2.putText(image, text, (120, 26), cv2.FONT_HERSHEY_SIMPLEX, scale, (220, 220, 220), 1, cv2.LINE_AA)
    return image


@pytest.mark.parametrize("name, other", [("anna", "anna_k"), ("anna_k", "anna"), ("anna", "hanna"), ("fox_88", "fox_86"), ("kira", "klra"),
                                         ("rn_fox", "m_fox"), ("silverwolf", "silverwo1f"), ("artist0", "artist8")])
def test_similar_names_are_told_apart(name, other):
    (x, y, w, h), margin = pic.whole_word(label(name), [122, 12, 20, 16])       # ramka nie musi objąć całego napisu
    wanted = label(name)[y:y + h, x:x + w]
    blue = (30 + (label(name) - 30.0) / 190 * np.float32([170, 90, 10])).round().astype(np.uint8)       # odwiedzony link
    alike, place = pic.same_look(label(name), wanted, margin)
    assert alike >= 95 and place == [x, y, w, h] and pic.same_look(blue, wanted, margin)[0] >= pic.SAME_LOOK
    assert pic.same_look(label(other), wanted, margin)[0] < pic.SAME_LOOK


@pytest.fixture
def tabs(pc):
    """Karty z autorem obok stałego przycisku „a”; Ctrl+Page Down zmienia kartę, kółko przesuwa stronę."""
    pc.names, pc.tab, pc.down, pc.hidden = ["anna", "anna", "anna_k", "anna"], 0, 0, 0
    plain = pc.grab

    def grab():
        image = plain()
        if pc.down >= pc.hidden:
            cv2.putText(image, pc.names[pc.tab], (140, 78), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1, cv2.LINE_AA)
        else:
            image[60:84, 60:120] = 240
        image[200:260, 100:104 + 8 * pc.down] = 90      # widać, że strona się przesuwa
        return image

    def scroll(clicks):
        pc.events.append(("scroll", clicks))
        pc.down = max(0, min(6, pc.down + clicks))
    pc.scroll = scroll
    pc.on["ctrl+pagedown"] = lambda: setattr(pc, "tab", (pc.tab + 1) % len(pc.names))
    return grab


def frame(shot):
    return {"shot": shot, "x": 118, "y": 40, "w": 30, "h": 22}      # na „anna”, bez końca słowa


@pytest.mark.parametrize("beside", [True, False])
def test_loop_over_tabs_ends_with_the_author(engine, do, pc, tabs, monkeypatch, beside):
    monkeypatch.setattr(pic, "grab", tabs)
    shot = do("window", name="opera")["shot"]
    extra = {"beside": {"shot": shot, "x": 60, "y": 52}} if beside else {}
    assert do("pattern", at=frame(shot), **extra)["output"]["pattern"].endswith(".png")
    engine.op_add("user", "w", {"block": "repeat", "args": {"times": 9}, "steps": [
        {"block": "recognize", "args": {"pattern": "{wzorzec}", "timeout": 0.3}, "save_as": "same"},
        {"block": "if", "args": {"left": "{same}", "is": "not_equals", "right": "yes"}, "steps": [{"block": "break"}]},
        {"block": "log", "args": {"text": "karta {i}"}}, {"block": "key", "args": {"keys": "ctrl+pagedown"}}]})
    out = run(engine, 40)
    assert not out["error"]
    assert out["status"] == "done" and [line["text"] for line in out["log"]] == ["karta 1", "karta 2"] and pc.tab == 2
    assert out["values"]["same"] == "no"


def test_name_below_the_fold_is_scrolled_to_and_back(engine, do, pc, tabs, monkeypatch):
    monkeypatch.setattr(pic, "grab", tabs)
    shot = do("window", name="opera")["shot"]
    do("pattern", at=frame(shot), beside={"shot": shot, "x": 60, "y": 52})
    pc.hidden = 2
    look = {"pattern": "{wzorzec}", "timeout": 0.2}
    assert do("recognize", **look)["output"] == "not_visible"
    assert do("recognize", **look, scroll=4)["output"] == "yes" and pc.down == 0
    pc.tab = 2
    assert do("recognize", **look, scroll=4)["output"] == "no" and pc.down == 0
    pc.hidden = 99
    assert do("recognize", **look, scroll=9)["output"] == "not_visible" and pc.down == 0


def test_marked_pattern_and_wrong_settings(engine, do, pc, tabs, monkeypatch):
    monkeypatch.setattr(pic, "grab", tabs)
    shot = do("window", name="opera")["shot"]
    pc.tab = 2                              # wzorzec z ramki, a nie z tego, co jest teraz
    do("pattern", at=frame(shot), source="marked")
    assert do("recognize", pattern="{wzorzec}", timeout=0.2)["output"] == "no"
    pc.tab = 0
    assert do("recognize", pattern="{wzorzec}", timeout=0.2)["output"] == "yes"
    pc.tab, pc.names[2] = 2, "anne"         # niższy próg przepuszcza podobną nazwę i widać, co znalazł
    done = do("recognize", pattern="{wzorzec}", timeout=0.2, similarity=5)
    assert done["output"] == "yes" and "próg to 5%" in done["view"]
    home = str(engine.folder)
    assert (desk.with_found(home, done["shot"]) != desk.shot_file(home, done["shot"])) and desk.with_found(home, shot) == desk.shot_file(home, shot)
    out = engine.do("user", "w", {"block": "recognize", "args": {"pattern": "{wzorzec}", "similarity": 0}})
    assert "from 1 to 100" in out["error"]
    with pytest.raises(MacroError, match="nothing in this frame"):
        do("pattern", at={"shot": shot, "x": 300, "y": 220, "w": 40, "h": 20})
    with pytest.raises(MacroError, match="result of a pattern block"):
        do("recognize", pattern="anna")


def test_pattern_from_a_scrolled_page_is_not_background(engine, do, pc, tabs, monkeypatch):
    """Ramka to miejsce w oknie, więc po przewinięciu pod nią jest co innego niż napis."""
    lines = [0]

    def grab():
        image = tabs()
        image[60:84, 136:260] = 240
        cv2.putText(image, "anna", (140, 78 + lines[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1, cv2.LINE_AA)
        return image
    monkeypatch.setattr(pic, "grab", grab)
    shot = do("window", name="opera")["shot"]
    place = {"shot": shot, "x": 118, "y": 40, "w": 30, "h": 22}
    assert do("pattern", at=place)["output"]["margin"]
    for moved in (8, -14):
        lines[0] = moved
        out = engine.do("user", "w", {"block": "pattern", "args": {"at": place}})
        assert not out["ok"] and "scrolled differently" in out["error"] and out["shot"]


def test_comparing_a_pattern_with_an_answer_is_a_problem(engine, do, pc, tabs, monkeypatch):
    monkeypatch.setattr(pic, "grab", tabs)
    shot = do("window", name="opera")["shot"]
    do("pattern", at=frame(shot))
    for left, wrong in (("{wzorzec}", 1), ("{rozpoznane}", 0)):
        engine.op_add("user", "w", {"block": "recognize", "args": {"pattern": "{wzorzec}"}, "save_as": "rozpoznane"})
        x = engine.op_add("user", "w", {"block": "if", "args": {"left": left, "is": "equals", "right": "{rozpoznane}" if wrong else "yes"}})
        found = [p for p in engine.view(x)["problems"] if p["step"] == x["steps"][-1]["id"]]
        assert len(found) == wrong and all("remembered look" in p["text"] for p in found)


def test_tight_frame_between_avatar_and_buttons_takes_the_whole_word():
    """Tło bierzemy z ramki, bo obok są duże kolorowe rzeczy."""
    def page(name):
        image = np.full((60, 700, 3), 30, np.uint8)
        image[8:52, 28:72] = (205, 90, 106)
        image[10:50, 270:690] = 235
        cv2.putText(image, name, (86, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (220, 220, 220), 1, cv2.LINE_AA)
        return image
    (x, y, w, h), margin = pic.whole_word(page("silverwolf"), [86, 21, 88, 21])
    wanted = page("silverwolf")[y:y + h, x:x + w]
    assert margin and pic.same_look(page("silverwolf"), wanted, margin)[0] >= 95
    assert all(pic.same_look(page(n), wanted, margin)[0] < pic.SAME_LOOK for n in ("silverwolf_", "silverwolf92", "silverwolves"))


# --- patrzenie na ramkę ----------------------------------------------------

@pytest.fixture
def framed(engine, do):
    """Ramka 80x40 w oknie, w pustym miejscu pulpitu (250, 200)."""
    shot = do("window", name="Opera")["shot"]

    def _framed(block, **args):
        return do(block, at={"shot": shot, "x": 230, "y": 180, "w": 80, "h": 40}, **args)
    return _framed


def test_watch_sees_a_change_in_an_empty_frame_and_ignores_the_rest(pc, framed):
    later = threading.Timer(0.5, lambda: pc.shown.update(a=(260, 210)))
    pc.shown["b"] = (60, 100)
    later.start()
    done = framed("watch", timeout=5)
    assert done["ok"] and done["output"] == "yes" and done["shot"]
    assert pc.clicks() == [] and not [e for e in pc.events if e[0] == "key"]


def test_watch_gives_up_politely_and_follows_the_window(pc, framed):
    later = threading.Timer(0.2, lambda: pc.shown.update(b=(60, 150)))
    later.start()
    assert framed("watch", timeout=0.6)["output"] == "no"
    pc.window = [40, 40, 400, 300]                      # samo przesunięcie okna to nie zmiana
    assert framed("watch", since="marked", timeout=0)["output"] == "no"
    pc.window = [40, 40, 150, 100]
    assert "draw the frame again" in framed("watch", since="marked", timeout=0)["error"]
    assert "needs a timeout" in framed("watch", timeout=0)["error"]


def test_watch_in_a_loop_compares_with_the_previous_round(pc, engine, framed):
    framed("watch", since="last", timeout=0)
    at = m.find(engine.macros["w"], engine.macros["w"]["steps"][-1]["id"])["args"]["at"]
    engine.op_remove("user", "w", 2)
    engine.op_add("user", "w", {"block": "repeat", "args": {"times": 3}})
    engine.op_add("user", "w", {"block": "watch", "args": {"at": at, "since": "last", "timeout": 0}, "save_as": "z"}, inside=2)
    engine.op_add("user", "w", {"block": "log", "args": {"text": "{z}"}}, inside=2)
    engine.op_add("user", "w", {"block": "wait", "args": {"seconds": 0.4}}, inside=2)
    log = lambda: [line["text"] for line in engine.runs["w"]["log"]]  # noqa: E731
    for _ in range(2):                                  # nowe uruchomienie zaczyna od nowa
        pc.shown["a"] = (60, 60)
        engine.op_run("user", "w")
        engine.wait("w", 8)
        engine.op_allow("user", "w")
        while len(log()) < 1:
            time.sleep(0.02)
        pc.shown["a"] = (260, 210)
        engine.wait("w", 8)
        assert engine.runs["w"]["status"] == "done", engine.runs["w"]["error"]
        assert log() == ["no", "yes", "no"]


def test_read_text_gives_text_or_a_number(monkeypatch, framed):
    monkeypatch.setattr("modules._reading.read", lambda home, image, progress: "Pozostało: 1 234,50 zł" if image.shape[:2] == (40, 80) else "zła ramka")
    assert framed("read_text")["output"] == "Pozostało: 1 234,50 zł"
    assert framed("read_text", what="number")["output"] == 1234.5
    monkeypatch.setattr("modules._reading.read", lambda *a: "")
    assert framed("read_text")["output"] == ""
    assert "no number" in framed("read_text", what="number")["error"]


@pytest.mark.parametrize("text, value", [("37% (12 s)", 37), ("−5,5 °C", -5.5), ("12 345 678", 12345678), ("12 40", 12), ("1 234 zł", 1234), ("brak", None)])
def test_first_number(text, value):
    from modules._reading import first_number
    assert first_number(text) == value


def test_alphabet_comes_from_the_model_file():
    from modules._reading import _alphabet
    chars = "\n".join("abą" * 60).encode()
    size = bytes([len(chars) & 127 | 128, len(chars) >> 7])
    assert _alphabet(b"x\n\x09character\x12" + size + chars + b"rest") == ["", *"abą" * 60, " "]


# --- tempo ----------------------------------------------------------------

def test_a_moving_element_is_clicked_where_it_stops(engine, do, pc, monkeypatch):
    """Zaraz po kliknięciu okienko może jeszcze jechać, więc jeden zrzut nie wystarcza."""
    shot = do("window", name="opera")["shot"]
    engine.op_add("user", "w", {"block": "click", "args": {"at": {"shot": shot, "x": 190, "y": 50}}})
    monkeypatch.setattr(blocks, "SETTLE", 1.3)
    monkeypatch.setattr(screen, "SETTLE_SEEN", 0.1)
    plain, seen = pc.grab, []

    def grab():
        seen.append(1)
        pc.shown["b"] = (200, 60 + 30 * max(0, 3 - len(seen)))
        return plain()
    monkeypatch.setattr(pic, "grab", grab)
    ctx = Context(allowed=("screen",), settings={"home": str(engine.folder)}, macro="w",
                  shared={"window": {"name": "opera", "id": "{1}"}, "acted": time.time()})
    x, y = screen._find(ctx, "at", engine.macros["w"]["steps"][-1]["args"]["at"], 5)
    assert 60 <= y < 84 and len(seen) == 4
    ctx.shared["acted"] = time.time() - 5           # dawno nic się nie działo: jeden zrzut
    seen.extend([1] * 5)
    count = len(seen)
    screen._find(ctx, "at", engine.macros["w"]["steps"][-1]["args"]["at"], 5)
    assert len(seen) == count + 1


def test_blind_steps_wait_for_the_app_and_take_no_pictures(engine, do, pc, monkeypatch):
    do("window", name="opera")
    monkeypatch.setattr(blocks, "SETTLE", 0.4)
    monkeypatch.setattr(pic, "grab", lambda *one: pytest.fail("a picture is not needed here"))
    shared = {"window": {"name": "opera", "id": "{1}"}, "acted": time.time()}
    ctx = Context(allowed=("screen",), settings={"home": str(engine.folder)}, macro="w", shared=shared)
    for step in (lambda: screen.key(ctx, "ctrl+a", 1), lambda: screen.scroll(ctx, "down", 2, None, 1),
                 lambda: screen.click(ctx, {"place": [50, 50]}, "left", 1)):
        started = time.monotonic()
        step()
        assert 0.2 < time.monotonic() - started < 1.5


def test_only_the_monitor_with_the_window_is_captured(pc, monkeypatch):
    taken, mouse = [], {"x": 300, "y": 50, "screens": [[0, 0, 200, 400], [200, 0, 300, 400]]}
    whole = pc.grab()

    def grab(one=False):
        taken.append(one)
        return whole[:, 200:] if one and mouse["x"] >= 200 else whole[:, :200] if one else whole
    monkeypatch.setattr(pic, "grab", grab)
    monkeypatch.setattr(desk, "pointer", lambda: dict(mouse))
    shared, pc.window = {"window": {"name": "opera", "id": "{1}"}}, [200, 20, 250, 300]
    image = desk.view(shared)
    assert taken == [True] and image.shape == whole.shape and (image[:, 200:] == whole[:, 200:]).all() and not image[:, :200].any()
    shared["menu"] = True                           # menu może wyjść na drugi monitor
    desk.view(shared)
    desk.view(shared, near=True)
    assert taken == [True, False, True]
    del shared["menu"], taken[:]
    pc.window = [100, 20, 250, 300]                 # okno na dwóch monitorach
    assert (desk.view(shared) == whole).all() and taken == [False]
    pc.window, mouse["x"] = [200, 20, 250, 300], 50     # mysz gdzie indziej
    assert (desk.view(shared) == whole).all() and taken == [False, False]
    mouse["x"] = 300                                # człowiek przesunął mysz w trakcie zrzutu
    places = iter([dict(mouse), {**mouse, "x": 50}])
    monkeypatch.setattr(desk, "pointer", lambda: next(places))
    assert (desk.view(shared) == whole).all() and taken == [False, False, True, False]


def test_a_password_is_typed_and_never_touches_the_clipboard(pc, engine, do):
    do("window", name="Opera")
    pc.clip = b"moje"
    engine.op_add("user", "w", {"block": "ask", "args": {"question": "Hasło?", "answer": "password", "allows": True}}, before=1)
    engine.op_add("user", "w", {"block": "paste", "args": {"content": "{answer}", "replace": True}})
    engine.op_run("user", "w")
    engine.wait("w", 8)
    engine.op_resume("user", "w", answer="Taj#ne")      # jedna odpowiedź, bez osobnej zgody na mysz
    engine.wait("w", 8)
    assert engine.runs["w"]["status"] == "done", engine.runs["w"]
    assert ("type", "Taj#ne") in pc.events and ("key", "ctrl+a") in pc.events and pc.clip == b"moje"
    assert "Taj#ne" not in str(engine.runs["w"])
