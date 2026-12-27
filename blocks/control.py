"""
blocks/control.py — wspólny stan uruchomienia dla długich klocków.
Silnik (blocks/runs.py) ustawia tu bieżące uruchomienie, a klocek może
sprawdzić, czy ma przerwać, i zgłosić postęp. Poza uruchomieniem
(klocek wołany pojedynczo) nic się nie dzieje.
"""

import os
from contextvars import ContextVar
from pathlib import Path
from typing import Callable

stop_file: ContextVar[Path | None] = ContextVar("stop_file", default=None)
report: ContextVar[Callable[[str], None] | None] = ContextVar("report", default=None)


class Stopped(Exception):
    """Ktoś poprosił o zatrzymanie uruchomienia. resume: skąd klocek ma
    potem ruszyć dalej, jeśli umie."""

    def __init__(self, message: str, resume: dict | None = None):
        super().__init__(message)
        self.resume = resume


def check_stop() -> None:
    path = stop_file.get()
    if path is not None and path.exists():
        raise Stopped("stopped on request")


def progress(text: str) -> None:
    if (callback := report.get()) is not None:
        callback(text)


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    path = Path(base) / "rigid-pipeline-mcp"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path
