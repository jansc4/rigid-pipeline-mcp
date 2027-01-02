"""Uruchamianie makr spoza okna: nowy plik w folderze, skrót i komenda „makro”."""

import os
import subprocess
import time
from pathlib import Path

import pytest

from engine import client, starts
from engine.core import Engine
from engine.macros import MacroError
from modules._escape import qt_key
from tests.test_module_talk import server, until  # noqa: F401


class Keys:
    """Udaje skróty KDE."""
    made: list = []

    def __init__(self, names, pressed, keys=None):
        self.names, self.pressed, self.keys = names, pressed, keys
        self.works, self.taken, self.owners, self.closed = True, [], {}, False
        Keys.made.append(self)

    def on(self):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def engine(tmp_path, monkeypatch):
    Keys.made = []
    monkeypatch.setattr("modules._escape.GlobalKeys", Keys)
    monkeypatch.setattr(starts, "SETTLE", 0)
    return Engine(tmp_path / "engine")


@pytest.fixture
def music(tmp_path):
    folder = tmp_path / "Muzyka"
    folder.mkdir()
    (folder / "stara.mp3").write_text("x")
    return folder


def make(engine, music, *steps, name="m", **args):
    engine.op_create("user", name, steps=[{"block": "start", "args": {"folder": str(music), "pattern": "*.mp3, *.flac", **args}, "save_as": "start"},
                                          *(steps or [{"block": "log", "args": {"text": "{start.name} {start.how}"}}])])
    engine.op_start("user", name)
    engine.starts.tick()
    return engine.macros[name]


def go(engine, name="m", rounds=8):
    """Kilka obiegów pilnowania; zwraca dzienniki kolejnych uruchomień."""
    out, last = [], None
    for _ in range(rounds):
        engine.starts.tick()
        engine.wait(name, 5)
        run = engine.runs.get(name)
        if run and run is not last:
            out.append([line["text"] for line in run["log"]])
            last = run
    return out


def test_every_new_file_runs_the_macro_once(engine, music):
    make(engine, music)
    assert go(engine) == []                             # stare pliki nie liczą się
    for name in ("b.mp3", "a.FLAC", "okładka.jpg", ".ukryty.mp3", "c.mp3.part"):
        (music / name).write_text("x")
    (music / "pusty.mp3").touch()
    (music / "Album").mkdir()
    (music / "Album" / "d.mp3").write_text("x")
    assert sorted(go(engine)) == [["a.FLAC file"], ["b.mp3 file"], ["d.mp3 file"]]


def test_a_file_still_being_copied_waits(engine, music, monkeypatch):
    make(engine, music)
    with open(music / "n.mp3", "w") as f:
        f.write("początek")
        f.flush()
        assert go(engine) == []                         # otwarty do zapisu
    assert go(engine) == [["n.mp3 file"]]
    monkeypatch.setattr(starts, "SETTLE", 0.3)
    (music / "p.mp3").write_text("1")
    engine.starts.tick()
    time.sleep(0.2)
    (music / "p.mp3").write_text("12")                  # rośnie, więc czas liczy się od nowa
    engine.starts.tick()
    time.sleep(0.2)
    engine.starts.tick()
    assert not engine.starts.states["m"]["queue"] and engine.runs["m"]["event"]["paths"][0].endswith("n.mp3")
    time.sleep(0.2)
    engine.starts.tick()
    engine.wait("m", 5)
    assert engine.runs["m"]["event"]["paths"][0].endswith("p.mp3")


def test_together_is_one_run_with_all_files(engine, music):
    make(engine, music, {"block": "each", "args": {"list": "{start.files}"}, "steps": [{"block": "log", "args": {"text": "{item}"}}]}, several="together")
    for name in "ab":
        (music / f"{name}.mp3").write_text("x")
    assert go(engine) == [[str(music / "a.mp3"), str(music / "b.mp3")]]


def test_an_error_holds_the_queue_and_nothing_is_lost(engine, music, tmp_path):
    make(engine, music, {"block": "read_file", "args": {"path": str(tmp_path / "x.txt")}}, {"block": "log", "args": {"text": "{start.name}"}})
    for name in "ab":
        (music / f"{name}.mp3").write_text("x")
    go(engine)
    assert engine.runs["m"]["status"] == "failed" and engine._start_view(engine.macros["m"])["queue"] == ["b.mp3"]
    engine.op_reset("user", "m")                        # od początku, ale z tym samym plikiem
    assert engine._start_view(engine.macros["m"])["queue"] == ["a.mp3", "b.mp3"]
    (tmp_path / "x.txt").write_text("jest")
    assert go(engine) == [["a.mp3"], ["b.mp3"]]
    (tmp_path / "x.txt").unlink()
    (music / "c.mp3").write_text("x")
    go(engine)
    engine.op_reset("user", "m", skip_file=True)
    assert go(engine) == []


def test_files_added_while_the_engine_was_off_and_a_disk_that_came_back(engine, music, tmp_path):
    make(engine, music)
    (music / "nowa.mp3").write_text("x")
    again = Engine(tmp_path / "engine")
    assert go(again) == [["nowa.mp3 file"]]
    music.rename(tmp_path / "odłączony")
    go(again)
    assert "there is no folder" in again._start_view(again.macros["m"])["problem"]
    music.mkdir()                                       # pusty punkt montowania
    go(again)
    music.rmdir()
    (tmp_path / "odłączony").rename(music)
    run = again.runs["m"]
    go(again)
    assert again.runs["m"] is run and again._start_view(again.macros["m"])["problem"] is None


def test_only_the_user_turns_it_on(engine, music):
    x = make(engine, music)
    with pytest.raises(MacroError, match="only the user"):
        engine.op_start("model", "m")
    engine.op_change("model", "m", 1, {"folder": str(music.parent)})
    assert not engine.starts.is_on(x) and "off until the user" in engine.text(x)["start"]
    (music / "a.mp3").write_text("x")
    assert go(engine) == []
    engine.op_start("user", "m")
    assert go(engine) == []                             # liczą się pliki od włączenia
    (music / "b.mp3").write_text("x")
    assert go(engine) == [["b.mp3 file"]]


def test_by_hand_it_takes_the_newest_file(engine, music):
    make(engine, music)
    engine.op_run("user", "m")
    engine.wait("m", 5)
    assert engine.runs["m"]["log"][0]["text"] == "stara.mp3 window"


def test_one_start_block_always_first(engine, music):
    engine.op_create("user", "z", steps=[{"block": "log", "args": {"text": "a"}}])
    engine.op_add("user", "z", {"block": "start"})
    assert engine.macros["z"]["steps"][0]["block"] == "start"
    with pytest.raises(MacroError, match="already has"):
        engine.op_add("user", "z", {"block": "start"})


def test_a_graph_gets_the_file_too(engine, music):
    make(engine, music)
    engine.op_graph("user", "m", "g")
    g = engine.macros["g"]
    assert not engine.starts.is_on(g) and not engine.view(g)["problems"]
    engine.op_run("user", "g", event={"how": "file", "paths": ["/x/y.mp3"]})
    engine.wait("g", 5)
    assert engine.runs["g"]["log"][0]["text"] == "y.mp3 file", engine.runs["g"]["error"]


def test_shortcut_starts_the_macro_and_asks_when_it_stands(engine, tmp_path, server):  # noqa: F811
    engine.op_create("user", "k", steps=[{"block": "start", "args": {"keys": "meta+f1"}, "save_as": "start"},
                                         {"block": "read_file", "args": {"path": str(tmp_path / "x.txt")}}, {"block": "log", "args": {"text": "{start.how}"}}])
    engine.op_start("user", "k")
    engine.starts.tick()
    keys = Keys.made[-1]
    keys.taken, keys.owners = ["start-k"], {"start-k": "KWin, Przełącz na pulpit 1"}
    assert engine._start_view(engine.macros["k"])["problem"] == "this shortcut is taken: KWin, Przełącz na pulpit 1"
    keys.taken = []
    assert keys.keys["start-k"][0] == 0x10000000 | 0x01000030
    keys.pressed("start-k")
    until(lambda: engine.runs.get("k", {}).get("status") == "failed")
    until(lambda: any("zatrzymał błąd" in s["text"] for s in server.shown))
    (tmp_path / "x.txt").write_text("")
    keys.pressed("start-k")
    until(lambda: server.shown[-1]["actions"] == ["b0", "Wznów", "b1", "Od początku"])
    server.acts.append(("ActionInvoked", "us", (len(server.shown), "b0")))
    until(lambda: engine.runs["k"]["status"] == "done")
    assert engine.runs["k"]["log"][0]["text"] == "key"
    engine.op_start("user", "k", on=False)
    engine.starts.tick()
    assert keys.closed and engine.starts.keys is None


def test_shortcut_names():
    assert qt_key("ctrl+alt+M") == 0x04000000 | 0x08000000 | ord("M")
    assert qt_key("f9") == 0x01000038
    for bad in ("m", "shift+a", "esc", "ctrl+dupa", "hyper+a", "", "ctrl+"):
        with pytest.raises(ValueError):
            qt_key(bad)


def mouse_macro(engine, music, monkeypatch, **args):
    """Klocek „press” udaje klik: potrzebuje myszy i zgody na nią."""
    from dataclasses import replace

    def press(ctx, keys, times):
        ctx.need_consent("screen", "okno")
    engine.blocks["key"] = replace(engine.blocks["key"], run=press)
    return make(engine, music, {"block": "key", "args": {"keys": "a"}}, {"block": "log", "args": {"text": "{start.name}"}}, **args)


def test_a_mouse_macro_counts_down_and_can_be_cancelled(engine, music, monkeypatch, server):  # noqa: F811
    monkeypatch.setattr(starts, "COUNTDOWN", 1)
    mouse_macro(engine, music, monkeypatch, hands=True)
    (music / "a.mp3").write_text("x")
    go(engine, rounds=2)
    until(lambda: server.shown)
    assert "zajmie mysz" in server.shown[0]["text"] and "m" not in engine.runs
    server.acts.append(("ActionInvoked", "us", (1, "b0")))
    until(lambda: not engine.starts.counting)
    assert "m" not in engine.runs and not engine.starts.states["m"]["queue"]
    (music / "b.mp3").write_text("x")
    go(engine, rounds=2)
    until(lambda: engine.runs.get("m", {}).get("status") == "done")
    assert engine.runs["m"]["log"][0]["text"] == "b.mp3"
    (music / "c.mp3").write_text("x")                   # tuż po poprzednim: bez odliczania
    assert go(engine)[-1] == ["c.mp3"] and len(server.shown) == 2


def test_a_mouse_macro_never_starts_without_a_warning(engine, music, monkeypatch):
    mouse_macro(engine, music, monkeypatch, hands=True)
    (music / "a.mp3").write_text("x")
    go(engine)
    until(lambda: not engine.starts.counting)
    assert "m" not in engine.runs and "could not show" in engine._start_view(engine.macros["m"])["problem"]


def test_consent_can_be_given_on_the_notification(engine, music, monkeypatch, server):  # noqa: F811
    mouse_macro(engine, music, monkeypatch)
    (music / "a.mp3").write_text("x")
    go(engine, rounds=2)
    until(lambda: server.shown)
    assert engine.runs["m"]["status"] == "waiting" and "Zezwól" in server.shown[0]["actions"]
    server.acts.append(("ActionInvoked", "us", (1, "b0")))
    until(lambda: engine.runs["m"]["status"] == "done")


def test_a_macro_that_feeds_itself_is_held(engine, music, monkeypatch):
    monkeypatch.setattr(starts, "MAX_PER_HOUR", 3)
    make(engine, music, {"block": "write_file", "args": {"path": f"{music}/kopia-{{start.name}}", "content": "x"}})
    (music / "a.mp3").write_text("x")
    assert len(go(engine, rounds=12)) == 3 and engine._start_view(engine.macros["m"])["held"]


def test_autostart_file(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert not starts.autostart()
    starts.set_autostart(True)
    assert starts.autostart() and f'Exec="{client.ROOT}/makro" silnik' in (tmp_path / "autostart/rigid-macros.desktop").read_text()
    with open(tmp_path / "autostart/rigid-macros.desktop", "a") as f:
        f.write("Hidden=true\n")            # tak wyłącza je system
    assert not starts.autostart()
    starts.set_autostart(True)
    assert starts.autostart()
    starts.set_autostart(False)
    assert not starts.autostart()


def makro(*args, cwd="/"):
    return subprocess.run([client.ROOT / "makro", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=cwd, timeout=60, env=dict(os.environ))


def test_terminal_command(macro, tmp_path):
    macro("create", name="Moje makro", desc="Test", params={"ile": 2})
    macro("add", macro="Moje makro", block="start", save_as="start")
    macro("add", macro="Moje makro", block="repeat", args={"times": "{ile}"})
    macro("add", macro="Moje makro", block="log", args={"text": "{i} {start.name}"}, inside=2)
    (tmp_path / "a b.txt").write_text("x")
    done = makro("uruchom", "moje makro", "ile=3", "--plik", "a b.txt", cwd=tmp_path)
    assert (done.returncode, done.stdout) == (0, "1 a b.txt\n2 a b.txt\n3 a b.txt\n"), done.stderr
    assert "Moje makro  [ile=2]  Test" in makro("lista").stdout and makro("stan", "Moje makro").stdout == "skończone\n"
    assert makro("uruchom", "Moje makro", "ile=x").returncode == 2 and makro("uruchom", "nie ma").returncode == 1
    macro("add", macro="Moje makro", block="read_file", args={"path": "/nie/ma"})
    failed = makro("uruchom", "Moje makro")
    assert failed.returncode == 1 and "Błąd w kroku 4" in failed.stderr
    assert "od-poczatku" in makro("uruchom", "Moje makro").stderr


def test_the_running_engine_watches_by_itself(macro, music):
    client.call("create", by="user", name="s", steps=[])
    client.call("add", by="user", macro="s", step={"block": "start", "args": {"folder": str(music)}})
    client.call("add", by="user", macro="s", step={"block": "log", "args": {"text": "{start.name}"}})
    view = client.call("show", by="user", macro="s")["macro"]
    assert view["start"]["on"]                          # człowiek sam dodał klocek
    time.sleep(2.5)
    (music / "nowa.mp3").write_text("x")
    until(lambda: "nowa.mp3" in macro("show", macro="s"), 12)
    assert Path(client.home() / "starts" / "s.json").is_file()
