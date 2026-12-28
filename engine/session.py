"""
engine/session.py — zmienne „do wyłączenia silnika”: część silnika z engine/core.py.

Wartość takiej zmiennej żyje tylko w pamięci procesu i przechodzi z uruchomienia na
uruchomienie tego samego makra. Zapis uruchomienia na dysku jej nie ma: zmienna z niego
znika, a w wynikach, historii i dzienniku jest w jej miejscu znacznik LOST. Hasło jest
tu znacznikiem z engine/secret.py, a sejf trzyma jego treść tak długo jak zmienna.

Gdy silnik przechodzi na nowszy kod, zastępuje sam siebie (execv) i oddaje to wszystko
następcy przez memfd, więc wartości nie widzi ani dysk, ani ten, kto poprosił o wymianę.
"""

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

from engine import macros as m
from engine.graph import dots, saved_in
from engine.macros import MacroError
from engine.secret import LOST, SHORTEST, cover, marks

HANDED = "RIGID_ENGINE_SESSION"         # numer deskryptora z pamięcią poprzednika
ROOT = Path(__file__).parent.parent


def _texts(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value} if len(value) >= SHORTEST and not marks(value) else set()
    if isinstance(value, dict):
        value = list(value.values())
    return set().union(*map(_texts, value)) if isinstance(value, list) else set()


class Session:
    def _session_names(self, x: dict) -> set[str]:
        return {v["name"] for v in x.get("memory", []) if v["keep"] == "session"}

    def _keep_for_session(self, x: dict, name: str, value: Any) -> None:
        if name in self._session_names(x):
            self.session.setdefault(x["id"], {})[name] = value
            self.session_texts.setdefault(x["id"], set()).update(_texts(value))

    def _forget_passwords(self, mid: str) -> None:
        """Hasła z uruchomienia znikają razem z nim, oprócz tych, które trzyma Pamięć do wyłączenia silnika."""
        self.secrets.forget(mid, keep=marks(self.session))

    def _session_changed(self, x: dict, renamed: dict) -> None:
        """Po zmianie listy zmiennych: wartość idzie za nową nazwą, a znika razem ze zmienną."""
        held = {renamed.get(k, k): v for k, v in self.session.get(x["id"], {}).items()}
        self.session[x["id"]] = {k: v for k, v in held.items() if k in self._session_names(x)}
        if not self._session_names(x):
            self.session_texts.pop(x["id"], None)

    def op_forget(self, by: str, macro: str, names: list | None = None) -> dict:
        """Czyści zmienne z Pamięci od razu, także w trwającym uruchomieniu. Bez names: wszystkie do wyłączenia silnika."""
        x = self._graph_of(macro)
        known = {v["name"]: v for v in x["memory"]}
        if missing := [n for n in names or [] if n not in known]:
            raise MacroError(f"there is no {missing[0]!r} in memory")
        run = self.runs.get(x["id"])
        for name in names or sorted(self._session_names(x)):
            self.session.get(x["id"], {}).pop(name, None)
            if run:
                run["values"][name] = [] if known[name]["type"].endswith("[]") else ""
                run.get("history", {}).pop(name, None)
        if not self._running(x) and not self._paused(x):
            self._forget_passwords(x["id"])
        if run:
            self._save_run(run)
        self._touch()
        return x

    def _off_disk(self, flat: dict) -> dict:
        """Kopia do zapisu bez wartości, które nie mogą trafić na dysk."""
        texts = set().union(*self.session_texts.values()) if self.session_texts else set()
        x = self.macros.get(flat["macro"], {})
        gone = self._session_names(x)
        if not texts and not gone:
            return flat
        out = dict(flat)
        for part in ("values", "history"):
            if part in out:
                out[part] = {k: v for k, v in out[part].items() if k not in gone}
        pairs = [(LOST, t) for t in texts]
        for part in ("values", "history", "outs", "log", "result", "error", "fault", "frames", "memory", "event"):
            if out.get(part):
                out[part] = cover(out[part], pairs)
        if "steps" in out:              # stan kroku to słowa silnika, a nie wynik
            out["steps"] = {sid: {k: v if k in ("state", "way") else cover(v, pairs) for k, v in s.items()} for sid, s in out["steps"].items()}
        for step, _ in m.walk(x.get("steps", [])):      # także liczby i krótkie odpowiedzi, których nie szukamy w tekstach
            sid = step["id"]
            if step["block"] == "ask" and "wires" in x and any(gone.intersection(saved_in(x, step, dot)) for dot in dots(step)):
                if "output" in out.get("steps", {}).get(sid, {}):
                    out["steps"][sid] = {**out["steps"][sid], "output": LOST}
                if sid in out.get("outs", {}):
                    out["outs"] = {**out["outs"], sid: {k: LOST for k in out["outs"][sid]}}
        if out.get("ask"):
            out["ask"] = {k: cover(v, pairs) if k in ("question", "after", "was", "known") else v for k, v in out["ask"].items()}
            if "fields" in out["ask"]:
                out["ask"]["fields"] = [{k: cover(v, pairs) if k in ("question", "was") else v for k, v in f.items()} for f in out["ask"]["fields"]]
        return out

    # --- wymiana silnika na nowszy --------------------------------------------

    def holds(self) -> bool:
        """Czy zwykłe zamknięcie silnika zgubiłoby coś, co ma przetrwać do jego wyłączenia."""
        return any(self.session.values())

    def become_newer(self) -> None:
        """Ten sam proces z nowym kodem. Nie wraca."""
        with self.lock:
            held = json.dumps({"session": self.session, "texts": {k: sorted(v) for k, v in self.session_texts.items()}, "passwords": self.secrets.dump()}).encode()
        fd = os.memfd_create("rigid-session", 0)        # 0: execv go nie zamyka
        with open(fd, "wb", closefd=False) as f:
            f.write(held)
        os.lseek(fd, 0, os.SEEK_SET)
        os.environ[HANDED] = str(fd)
        os.chdir(ROOT)
        os.execv(sys.executable, [sys.executable, "-m", "engine", "serve"])

    def take_over(self) -> None:
        """Pamięć poprzednika, jeśli jakaś została."""
        fd = os.environ.pop(HANDED, None)
        if fd is None:
            return
        try:
            with open(int(fd), "rb") as f:
                held = json.loads(f.read())
        except (OSError, ValueError):
            return
        self.session.update({k: v for k, v in held["session"].items() if k in self.macros})
        self.session_texts.update({k: set(v) for k, v in held["texts"].items()})
        self.secrets.load(held["passwords"])
        for mid, values in self.session.items():
            if run := self.runs.get(mid):
                run["values"].update(copy.deepcopy(values))
