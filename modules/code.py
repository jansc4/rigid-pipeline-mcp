"""
modules/code.py — własny kod Pythona jako klocek.

Kod działa w osobnym procesie i osobnym środowisku uv (<dom silnika>/python/<skrót paczek>),
więc nie widzi bibliotek silnika i nie może go zepsuć. Od plików i sieci NIE jest odcięty,
dlatego człowiek zgadza się na dokładną treść kodu i listę paczek.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from engine import pycode
from engine.blocks import Gives, Module, folder, items, number, python_code
from modules import system

MODULE = Module("code", "Kod")
RUNNER = Path(__file__).with_name("_pyrun.py")
INSTALL_TIME = 900
_making = threading.Lock()


@MODULE.block("python", "Kod Pythona", "Runs Python code in its own uv environment and returns the value of the last line (or what it printed). Every name the code uses but doesn't "
              "set is an input: write tekst, not {tekst}; values keep their type. Add your own imports; packages outside Python are installed by themselves from the imports. The result must be "
              "text, a number, a list, a dict or a path. The user approves the exact code and packages once, and again after any change. It is not a sandbox: the code sees files and the network.",
              help="Uruchamia Twój kod Pythona i oddaje wartość ostatniego wiersza. Gdy ostatni wiersz nic nie daje, wynikiem jest to, co wypisał print.\n\n"
                   "Dane bierzesz po nazwie, bez klamer: nazwa, której kod używa, a sam jej nie ustawia, staje się wejściem klocka. Gdy ostatni wiersz to słownik, np. {\"autor\": a, \"tytul\": t}, "
                   "każda jego pozycja ma w grafie własną kropkę. "
                   "Biblioteki spoza Pythona pobierają się same z internetu (PyPI) po Twoich importach, za pierwszym razem trwa to dłużej. Kod ma osobne środowisko, więc nie zepsuje silnika makr ani innych projektów, "
                   "ale nie jest zamknięty: widzi Twoje pliki i sieć tak jak każdy program. Dlatego o zgodę pyta przy pierwszym użyciu i po każdej zmianie kodu. Hasła nie przyjmie.\n\n"
                   "Przykład: import re, a pod spodem re.findall(r\"\\d+\", tekst). Klocek dostaje „tekst” i daje listę liczb z niego.",
              gives=Gives("wynik", "any", '["12", "7"]'), kind="system",
              code=python_code("Kod"), timeout=number("Limit czasu w sekundach", 120, advanced=True),
              packages=items("Dodatkowe paczki albo wersje, np. pillow==11.3.0", optional=True, advanced=True), folder=folder("Folder, w którym działa kod", "~", advanced=True))
def python(ctx, code, timeout, packages, folder):
    if timeout <= 0:
        raise ValueError("timeout must be more than 0 seconds")
    where = Path(folder or "~").expanduser()
    if not where.is_dir():
        raise ValueError(f"there is no folder {folder}")
    if wrong := pycode.problem(code.raw):
        raise ValueError(wrong)
    if code.lost:
        raise ValueError(f"the code uses {code.lost[0]}, but doesn't import it; add a first line: import {code.lost[0]}")
    wanted = pycode.packages(code.raw, [str(p) for p in packages])
    plan = [{"text": code.raw}, *([{"text": f"pobierze z PyPI: {', '.join(wanted)}"}] if wanted else [])]
    exact = json.dumps([code.raw, wanted, str(where)])
    ctx.need_consent("python", str(where), f"python {hashlib.sha256(exact.encode()).hexdigest()}", plan, lasting=True)
    ctx.journal(f"python: {code.raw[:300]}", str(where))
    interpreter = _environment(ctx, wanted)
    with tempfile.TemporaryDirectory(prefix="rigid-python-") as box:
        files = [Path(box) / n for n in ("kod.py", "wejscia.json", "wynik.json")]
        files[0].write_text(code.raw, "utf-8")
        files[1].write_text(json.dumps(code.values, ensure_ascii=False), "utf-8")
        status, printed, errors = _run(ctx, [str(interpreter), "-I", "-X", "utf8", "-u", str(RUNNER), *map(str, files)], where, timeout, "the code")
        try:
            size = files[2].stat().st_size
            answer = json.loads(files[2].read_text("utf-8")) if size <= system.MAX_OUTPUT else None
        except (OSError, ValueError):
            raise ValueError(f"the code ended abruptly with exit code {status}: {system._ends(errors.strip(), 1500) or 'it wrote nothing'}") from None
    ctx.show("\n".join(t for t in (printed, errors and f"--- błędy i ostrzeżenia ---\n{errors}") if t))
    if answer is None:
        raise ValueError(f"the result has {size // 1_000_000} MB; save it to a file and give its path")
    if "error" in answer:
        place = f" in line {answer['line']} ({answer['text'][:200]})" if answer["line"] else ""
        raise ValueError(f"the code failed{place}: {system._ends(answer['error'], 1500)}")
    if printed and answer["result"] != printed:
        ctx.tell(system._ends(printed, 1500))
    return answer["result"]


def _run(ctx, command: list[str], where: Path, timeout: float, what: str) -> tuple[int, str, str]:
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(command, cwd=where, env=system._environment(), stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        try:
            system._wait(ctx, process, timeout, out, what)
        except BaseException:
            system._kill(process)
            raise
        return process.returncode, system._read(out), system._read(err)


def _environment(ctx, wanted: list[str]) -> Path:
    """Python ze środowiska z dokładnie tymi paczkami. Raz zrobione zostaje, więc następnym razem nie potrzeba sieci, a wersje się nie zmieniają."""
    base = getattr(sys, "_base_executable", None) or sys.executable
    mark = hashlib.sha256(json.dumps([sys.version_info[:2], base, wanted]).encode()).hexdigest()[:16]
    home = Path(ctx.settings["home"]).resolve() / "python"
    place = home / mark
    interpreter, ready = place / "bin" / "python", place / "gotowe"
    while not _making.acquire(timeout=0.2):         # „Naraz” może chcieć tego samego
        ctx.check_stop()
    try:
        if ready.exists() and interpreter.exists():
            return interpreter
        uv = os.environ.get("UV") or shutil.which("uv") or str(Path.home() / ".local/bin/uv")
        if not Path(uv).exists():
            raise ValueError("there is no uv program, which makes the environment for the code")
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.rmtree(place, ignore_errors=True)
        ctx.progress(f"pobiera: {', '.join(wanted)}" if wanted else "przygotowuje Pythona")
        steps = [[uv, "venv", "--quiet", "--python", base, str(place)]]
        if wanted:
            steps.append([uv, "pip", "install", "--quiet", "--python", str(interpreter), "--", *wanted])
        for command in steps:
            status, _, errors = _run(ctx, command, home, INSTALL_TIME, "downloading packages")
            if status:
                shutil.rmtree(place, ignore_errors=True)
                raise ValueError(f"could not get the packages {', '.join(wanted) or 'none'}: {system._ends(errors.strip(), 1500)}")
        ready.write_text("\n".join(wanted), "utf-8")
        return interpreter
    finally:
        _making.release()
