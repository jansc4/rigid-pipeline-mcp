"""
engine/desktop.py — zmienne sesji graficznej.

Silnik uruchomiony przez inny program (np. serwer MCP) dostaje czasem okrojone
środowisko: bez ekranu i bez D-Bus. Wtedy bierze je z systemd użytkownika.
"""

import os
import subprocess
from pathlib import Path

WANTED = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "XDG_SESSION_DESKTOP", "KDE_FULL_SESSION",
          "KDE_SESSION_VERSION", "XDG_DATA_DIRS", "XDG_CONFIG_DIRS", "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")


def missing() -> dict[str, str]:
    """Zmienne sesji, których brakuje temu procesowi. Pusto, gdy ma już ekran."""
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return {}
    found = {}
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if runtime.is_dir():            # bez tego systemctl --user nie znajdzie drogi do systemd
        found["XDG_RUNTIME_DIR"] = str(runtime)
        if (runtime / "bus").exists():
            found["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    pairs = (line.split("=", 1) for line in _shown({**found, **os.environ}).splitlines() if "=" in line)
    found.update((k, v) for k, v in pairs if k in WANTED)
    return {k: v for k, v in found.items() if not os.environ.get(k)}


def _shown(env: dict[str, str]) -> str:
    try:
        return subprocess.run(["systemctl", "--user", "show-environment"], env=env, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def join() -> None:
    os.environ.update(missing())
