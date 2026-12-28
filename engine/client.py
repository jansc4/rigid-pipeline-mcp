"""engine/client.py — łączy się z silnikiem, a gdy nie działa, uruchamia go."""

import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

from engine.core import home
from engine.macros import MacroError
from engine.server import stamp

ROOT = Path(__file__).parent.parent


def _info() -> dict | None:
    try:
        return json.loads((home() / "engine.json").read_text())
    except (OSError, ValueError):
        return None


def _http(info: dict, timeout: float) -> httpx.Client:
    # trust_env=False: adres lokalny nigdy nie idzie przez proxy
    return httpx.Client(base_url=f"http://127.0.0.1:{info['port']}", timeout=timeout, trust_env=False,
                        headers={"authorization": f"Bearer {info['token']}"})


def ping() -> dict | None:
    info = _info()
    if not info:
        return None
    try:
        with _http(info, 2) as http:
            answer = http.get("/api/ping")
        return answer.json() if answer.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


def stop() -> bool:
    if not ping():
        return False
    with _http(_info(), 5) as http:
        http.post("/api/shutdown")
    for _ in range(100):
        if not ping():
            return True
        time.sleep(0.05)
    return False


def _renew() -> bool:
    """Silnik wymienia się sam na nowszy kod i zachowuje Pamięć „do wyłączenia silnika”."""
    try:
        with _http(_info(), 5) as http:
            if http.post("/api/restart").status_code != 200:
                return False
    except httpx.HTTPError:
        return False
    end = time.monotonic() + 15
    while time.monotonic() < end:
        if (now := ping()) and now["stamp"] == stamp():
            return True
        time.sleep(0.05)
    return False


def ensure() -> dict:
    """Adres i token działającego silnika."""
    alive = ping()
    if alive and alive["stamp"] != stamp() and not alive["busy"]:
        if not (alive.get("holds") and _renew()):       # kod się zmienił, a nic nie pracuje
            stop()
            alive = None
    if not alive:
        folder = home()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(folder / "engine.log", "ab") as log:
            subprocess.Popen([sys.executable, "-m", "engine", "serve"], cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=log, stderr=log, start_new_session=True)
        end = time.monotonic() + 15
        while not ping():
            if time.monotonic() > end:
                raise MacroError(f"the macro engine did not start; see {folder / 'engine.log'}")
            time.sleep(0.05)
    return _info()


def url() -> str:
    info = ensure()
    return f"http://127.0.0.1:{info['port']}/#token={info['token']}"


def call(op: str, by: str = "model", **args) -> dict:
    info = ensure()
    args = {k: v for k, v in args.items() if v is not None}
    with _http(info, 330) as http:
        answer = http.post("/api/call", json={"op": op, "by": by, "args": args})
    body = answer.json()
    if answer.status_code != 200:
        raise MacroError(body.get("error", f"engine answered {answer.status_code}"))
    return body
