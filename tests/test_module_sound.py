"""Dźwięki. Odtwarzacz jest sztuczny: zapisuje, co dostał, i nic nie gra."""

import os
import time

import pytest

from engine.blocks import Context, Stopped
from modules import sound


@pytest.fixture
def player(tmp_path, monkeypatch):
    """Odtwarzacze to skrypty; każdy dopisuje swoje argumenty do listy."""
    bin_, said = tmp_path / "bin", tmp_path / "zagrane"
    bin_.mkdir()
    said.touch()

    def add(name, then="exit 0"):
        script = bin_ / name
        script.write_text(f'#!/bin/bash\necho "$(basename "$0") $*" >> "{said}"\n{then}\n')
        script.chmod(0o755)
    monkeypatch.setattr(sound.shutil, "which", lambda name: str(bin_ / name) if (bin_ / name).exists() else None)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.setattr(sound, "FOLDER", tmp_path / "sounds")
    for theme, name in (("freedesktop", "bell.oga"), ("ocean", "dialog-error.oga"), ("freedesktop", "dialog-error.oga")):
        (tmp_path / "sounds" / theme / "stereo").mkdir(parents=True, exist_ok=True)
        (tmp_path / "sounds" / theme / "stereo" / name).touch()
    add.said = lambda: said.read_text().splitlines()
    return add


def test_ding_goes_on_at_once(player, tmp_path):
    player("pw-play", "exec sleep 2")
    started = time.monotonic()
    sound.ding(Context(), "ding", 100)
    assert time.monotonic() - started < 1.5
    sound.ding(Context(), "error", 50)
    assert player.said() == [f"pw-play --volume=1 {tmp_path}/sounds/freedesktop/stereo/bell.oga", f"pw-play --volume=0.5 {tmp_path}/sounds/ocean/stereo/dialog-error.oga"]
    with pytest.raises(ValueError, match="no sound message"):
        sound.ding(Context(), "message", 100)


def test_a_file_waits_or_not_and_stops_with_the_macro(player, tmp_path):
    song = tmp_path / "-głos {1}.mp3"
    song.touch()
    player("pw-play", f'sleep 0.8; echo koniec >> "{tmp_path}/zagrane"')
    sound.play_file(Context(), str(song), True, 100)
    assert player.said() == [f"pw-play --volume=1 {song}", "koniec"]
    sound.play_file(Context(), str(song), False, 100)
    assert len(player.said()) == 3
    time.sleep(1)
    assert player.said()[-1] == "koniec"
    asked = time.monotonic()
    with pytest.raises(Stopped):
        sound.play_file(Context(stopping=lambda: time.monotonic() > asked + 0.3), str(song), True, 100)
    time.sleep(1)
    assert player.said()[-1] != "koniec"


def test_the_next_player_tries_when_the_first_refuses(player, tmp_path):
    song = tmp_path / "a.mp3"
    song.touch()
    player("pw-play", "echo nie znam tego >&2; exit 1")
    with pytest.raises(ValueError, match="could not play a.mp3: nie znam tego"):
        sound.play_file(Context(), str(song), True, 100)
    player("ffplay")
    sound.play_file(Context(), str(song), False, 30)
    assert player.said()[-1] == f"ffplay -nodisp -autoexit -loglevel error -volume 30 {song}"


def test_clear_errors(player, tmp_path):
    (tmp_path / "a.mp3").touch()
    with pytest.raises(ValueError, match="no sound player"):
        sound.play_file(Context(), str(tmp_path / "a.mp3"), True, 100)
    with pytest.raises(ValueError, match="there is no file"):
        sound.play_file(Context(), str(tmp_path / "brak.mp3"), True, 100)
    with pytest.raises(ValueError, match="volume"):
        sound.play_file(Context(), str(tmp_path / "a.mp3"), True, 101)
