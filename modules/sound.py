"""
modules/sound.py — dźwięki: krótki sygnał z zestawu systemu i wskazany plik.

Gra zwykły odtwarzacz systemu, bo zna i głośność, i wybrane głośniki. pw-play
(PipeWire) czyta też mp3; pozostałe są na zapas.
"""

import shutil
import subprocess
import threading
import time
from pathlib import Path

from engine.blocks import Module, choice, file, flag, number

MODULE = Module("sound", "Dźwięk")
FOLDER = Path("/usr/share/sounds")
THEMES = ("ocean", "freedesktop", "Yaru", "oxygen")
SOUNDS = {"ding": ("bell", "message-highlight"), "done": ("completion-success", "outcome-success", "complete"), "message": ("message-new-instant", "message"),
          "warning": ("dialog-warning",), "error": ("dialog-error",)}
PLAYERS = {"pw-play": lambda v: [f"--volume={v / 100:g}"], "paplay": lambda v: [f"--volume={round(v * 655.36)}"],
           "ffplay": lambda v: ["-nodisp", "-autoexit", "-loglevel", "error", "-volume", f"{v:g}"]}
FIRST_LOOK = 0.4            # tyle czekamy, czy odtwarzacz nie odrzucił pliku
VOLUME = "Głośność w procentach"


@MODULE.block("ding", "Sygnał", "Plays a short sound and goes on at once.",
              help="Gra krótki sygnał i od razu idzie dalej.\n\n"
                   "Dodaj go obok „Powiadomienia” albo na końcu długiego makra. Dźwięki pochodzą z zestawu systemu. "
                   "Jeśli wolisz własny dźwięk albo głos, użyj „Odtwórz plik”.\n\n"
                   "Przykład: „gotowe” na końcu makra, „błąd” za klockiem „Gdy błąd”.",
              kind="sound", which=choice("Jaki", {"ding": "ding", "done": "gotowe", "message": "wiadomość", "warning": "uwaga", "error": "błąd"}, "ding"),
              volume=number(VOLUME, 100))
def ding(ctx, which, volume):
    found = next((p for theme in THEMES for name in SOUNDS[which] for p in (FOLDER / theme / "stereo").glob(f"{name}.og[ag]")), None)
    if found is None:
        raise ValueError(f"there is no sound {which} in {FOLDER}")
    _play(ctx, found, volume, wait=False)


@MODULE.block("play_file", "Odtwórz plik", "Plays a sound file such as mp3, wav, ogg or flac. wait: go on only when it has ended; stopping the macro then stops the sound.",
              help="Odtwarza wskazany plik z dźwiękiem: mp3, wav, ogg albo flac.\n\n"
                   "Zwykle makro czeka, aż nagranie się skończy, i wtedy zatrzymanie makra przerywa też dźwięk. Po wyłączeniu „Poczekaj” "
                   "idzie dalej od razu, a nagranie gra do końca w tle.\n\n"
                   "Przykład: własne nagranie „gotowe” w pliku mp3, odtwarzane na końcu długiego makra.",
              kind="sound", path=file("Plik"), wait=flag("Poczekaj, aż się skończy", True), volume=number(VOLUME, 100))
def play_file(ctx, path, wait, volume):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    _play(ctx, source.resolve(), volume, wait)


def _play(ctx, source: Path, volume: float, wait: bool) -> None:
    if not 0 <= volume <= 100:
        raise ValueError("volume must be from 0 to 100")
    players = [p for p in PLAYERS if shutil.which(p)]
    if not players:
        raise ValueError(f"no sound player; install one of: {', '.join(PLAYERS)}")
    said = ""
    for player in players:
        process = subprocess.Popen([player, *PLAYERS[player](volume), str(source)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
        words: list[str] = []
        reader = threading.Thread(target=lambda p=process, w=words: (w.append(p.stderr.read()), p.wait()), name="sound", daemon=True)   # odbiera też koniec procesu
        reader.start()
        try:
            end = time.monotonic() + FIRST_LOOK
            while reader.is_alive() and (wait or time.monotonic() < end):
                ctx.sleep(0.05)
        except BaseException:
            process.kill()
            raise
        if reader.is_alive() or process.returncode == 0:
            ctx.show(f"Gra {source.name}." if reader.is_alive() else f"Zagrane: {source.name}.")
            return
        said = "".join(words).strip()[-300:]
    raise ValueError(f"could not play {source.name}: {said or 'the player gave no reason'}")
