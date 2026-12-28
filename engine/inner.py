"""
engine/inner.py — uruchomienia w uruchomieniu i kolejka do myszy: część silnika z engine/core.py.

Klocek „Naraz” dzieli makro na drogi, a klocek „Makro” wchodzi w inne makro. Jedno i drugie
to uruchomienia wewnętrzne, zapisane w run["below"][klocek], z własnym miejscem (at, in),
stanem i pytaniem:

    droga     {"way", "scope", …}  wartości, Pamięć, stany klocków i dziennik ma wspólne z makrem (SHARED)
    makro     {"chain", …}         wszystko własne oprócz zgód i dziennika (LENT)

Gdy jedna droga pyta albo ma błąd, pozostałe kończą bieżący klocek i też stają, a pytanie
i stan przechodzą na makro z wierzchu. Po odpowiedzi drogi ruszają dalej.

Mysz jest jedna: kto jej potrzebuje, staje w kolejce i trzyma ją do końca albo do przerwy.
Makra i drogi bez myszy nie czekają.
"""

import copy
import sys
import threading
import time
from typing import Any, Callable, Iterator

from engine import flow, graph, macros as m
from engine.macros import MacroError
from engine.ports import bank, is_graph, known_type

SHARED = ("values", "steps", "outs", "history", "consents", "log", "taken", "memory", "frames")
LENT = ("consents", "log")
URGENT = ("waiting", "failed", "stopped")       # co pokazać, gdy drogi stanęły z różnych powodów


class InnerRuns:
    # --- kto gdzie stoi -------------------------------------------------------

    @staticmethod
    def _below(run: dict) -> list[dict]:
        return run.get("below", {}).get(run["at"], [])

    def _everyone(self, run: dict) -> Iterator[dict]:
        yield run
        for sub in self._below(run):
            yield from self._everyone(sub)

    def _path(self, run: dict) -> list[dict]:
        """Od makra z wierzchu do miejsca, które naprawdę pyta albo ma błąd."""
        path = [run]
        while following := self._first(self._below(path[-1])):
            path.append(following)
        return path

    @staticmethod
    def _first(subs: list[dict]) -> dict | None:
        return next((s for status in URGENT for s in subs if s["status"] == status), None)

    def _standing(self, mid: str) -> list[tuple[dict, dict]]:
        """(uruchomienie z wierzchu, miejsce) wszędzie tam, gdzie to makro jest w trakcie, także w środku innego."""
        return [(root, run) for root in self.runs.values() if root["status"] != "done"
                for run in self._everyone(root) if run["macro"] == mid and run["status"] != "done"]

    def _busy(self, x: dict) -> bool:
        return any(root["status"] == "running" for root, _ in self._standing(x["id"]))

    def _settle(self, run: dict) -> None:
        """Po zmianie w środku: stan i pytanie makra z wierzchu znowu zgadzają się z tym, co niżej."""
        for sub in self._below(run):
            self._settle(sub)
        if run["status"] != "running" and (first := self._first(self._below(run))):
            run.update({k: first[k] for k in ("status", "ask", "error")})

    # --- dysk -----------------------------------------------------------------

    def _flat(self, run: dict) -> dict:
        """Do zapisu: to, co wspólne, zostaje tylko na wierzchu."""
        return {**self._off_disk(run), "below": {sid: [{k: v for k, v in self._flat(s).items() if k not in (SHARED if "way" in s else LENT)} for s in subs]
                                 for sid, subs in run.get("below", {}).items()}}

    def _tie(self, run: dict) -> None:
        for subs in run.get("below", {}).values():
            for sub in subs:
                sub.update({k: run[k] for k in (SHARED if "way" in sub else LENT)})
                self._tie(sub)

    # --- mysz -----------------------------------------------------------------

    @staticmethod
    def _token(run: dict) -> str:
        return run.get("token") or run["macro"]

    def _wait_for_mouse(self, mid: str, run: dict, state: dict, halted: Callable[[], bool]) -> bool:
        """Czeka na swoją kolej. False: w tym czasie makro zatrzymano."""
        token = self._token(run)
        while True:
            with self.lock:
                if mid in self.stopping or halted():
                    if token in self.mouse:
                        self.mouse.remove(token)
                    return False
                if token not in self.mouse:
                    self.mouse.append(token)
                if self.mouse[0] == token:
                    return True
                if not state["progress"]:
                    state["progress"] = "czeka na mysz"
                    self._touch()
            time.sleep(0.05)

    def _drop_mouse(self, mid: str, token: str) -> None:
        """Oddaje mysz następnemu w kolejce, a Esc aplikacjom."""
        with self.lock:
            held = self.mouse[:1] == [token]
        if held and (desk := sys.modules.get("modules._desk")):     # moduł ekranu bywa niewczytany
            desk.hands.rest(mid)
        with self.lock:
            if token in self.mouse:
                self.mouse.remove(token)

    # --- klocek „Naraz” i klocek „Makro” --------------------------------------

    def _split(self, x: dict, run: dict, step: dict) -> None:
        sid, home = step["id"], next(iter(m.ancestors(x, step["id"])), None)
        if not step.get("rows"):
            raise MacroError("this block has no ways yet")
        subs = []
        for row in step["rows"]:
            sub = {"macro": run["macro"], "root": run.get("root", run["macro"]), "way": row["name"], "scope": home,
                   "token": f"{self._token(run)}/{sid}/{row['name']}", "status": "running", "at": None, "in": None, "ask": None, "error": None,
                   "shared": copy.deepcopy(run.get("shared", {})), "chain": run.get("chain", [run["macro"]]), "below": {}, **{k: run[k] for k in SHARED}}
            self._follow(x, sub, sid, f"case.{row['name']}")
            subs.append(sub)
        run["below"][sid] = subs
        run["steps"][sid] = {"state": "inside"}

    def _enter_macro(self, run: dict, step: dict, args: dict) -> None:
        inner, chain = self._macro(args["macro"]), run.get("chain", [run["macro"]])
        if inner["id"] in chain:
            raise MacroError(f"macro {inner['name']!r} would run itself")
        root = run.get("root", run["macro"])
        sub = self._new_run(inner, args["values"], root=root)
        sub.update(root=root, token=self._token(run), chain=[*chain, inner["id"]],
                   shared=copy.deepcopy(run.get("shared", {})), **{k: run[k] for k in LENT})
        run["below"][step["id"]] = [sub]
        run["steps"][step["id"]] = {"state": "inside"}

    def _inner(self, mid: str, run: dict, sid: str, halted: Callable[[], bool]) -> tuple | None:
        """Praca wewnętrznych uruchomień klocka, na którym stoi run. Wynik jak w _next."""
        with self.lock:
            subs = run["below"][sid]
            ways = "way" in subs[0]
            asking = any(s["status"] == "waiting" for s in subs)        # najpierw wszystkie odpowiedzi
            todo = [] if asking else [s for s in subs if s["status"] != "done"]
            for sub in todo:
                sub.update(status="running", ask=None, error=None, shot=None)
            if todo:
                run["steps"][sid] = {"state": "inside"}
        enough = threading.Event()

        def work(sub: dict) -> None:
            try:
                ending = self._go(mid, sub, lambda: halted() or enough.is_set())
            except Exception as e:                  # błąd silnika w jednej drodze nie może zawiesić pozostałych
                ending = ("failed", str(e) or type(e).__name__)
            if ways:
                self._drop_mouse(mid, sub["token"])
            status, error, shot = (*ending, None, None)[:3]
            with self.lock:
                sub.update(status=status, error=error, shot=shot)
            if status in ("waiting", "failed"):
                enough.set()

        if ways and todo:
            self._drop_mouse(mid, self._token(run))     # każda droga staje w kolejce sama
            threads = [threading.Thread(target=work, args=(s,), name=f"way-{mid}-{s['way']}", daemon=True) for s in todo]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        elif todo:
            work(todo[0])
        with self.lock:
            x = self.macros[run["macro"]]
            broken = next((s for s in subs if s["status"] == "failed"), None)
            if broken and mid not in self.stopping and self._error_way(x, run, sid, broken["error"]):
                return None
            if first := self._first(subs):
                if not ways and first["status"] == "failed":
                    run["steps"][sid] = {"state": "failed", "error": first["error"]}
                run["ask"] = first["ask"]
                return first["status"], first["error"], first.get("shot")
            run["below"].pop(sid)
            run["steps"][sid] = {"state": "done"}
            if ways:
                self._follow(x, run, sid, "all")
            else:
                self._macro_done(x, run, sid, subs[0])
            self._save_run(run)
        return None

    def _macro_done(self, x: dict, run: dict, sid: str, sub: dict) -> None:
        inner = self.macros[sub["macro"]]
        given = (sub.get("result") or {}) if is_graph(inner) else sub["values"]
        outs = {r["name"]: given[r["name"]] for r in self._results(inner) if r["name"] in given}
        run["steps"][sid]["output"] = outs
        if (keep := {v["name"] for v in inner.get("memory", []) if v["keep"] is True}) and not self._running(inner):
            own = self._any_run(inner, {p["name"]: p["value"] for p in inner["params"]})
            own["values"].update({n: v for n, v in sub["values"].items() if n in keep})
            self._save_run(own)
        self._give(x, run, sid, {f"result.{n}": v for n, v in outs.items()})
        self._follow(x, run, sid, "ok")

    # --- makro widziane jako klocek -------------------------------------------

    def _results(self, x: dict) -> list[dict]:
        """Co makro oddaje: wiersze klocków „Wynik”, a zwykła lista swoje nazwane wyniki."""
        if is_graph(x):
            names = dict.fromkeys(r["name"] for s, _ in m.walk(x["steps"]) if s["block"] == "result" for r in s.get("rows", []))
            return [{"name": n, "type": "any"} for n in names]
        params = {p["name"] for p in x["params"]}
        return [{"name": n, "type": known_type(k.kind)} for n, k in flow.scan(x, self.blocks)["names"].items() if n not in params]

    def _faces(self, x: dict) -> bool:
        """Klocki „Makro” zapamiętują kropki swojego makra. True, gdy coś się zmieniło."""
        changed = False
        for step, _ in m.walk(x["steps"]):
            inner = self.macros.get(step["args"].get("macro", "")) if step["block"] == "macro" else None
            if inner is None:
                continue
            face = {"name": inner["name"], "params": [{**p, "type": bank({"params": [p]})[p["name"]]} for p in inner["params"]],
                    "results": self._results(inner)}
            if step.get("face") != face:
                step["face"], changed = face, True
        return changed

    def _faces_of_others(self, macro: dict) -> None:
        for x in self.macros.values():
            if x is not macro and is_graph(x) and self._faces(x):
                graph.prune(x, self.blocks)
                m.write_json(self.folder / "macros" / f"{x['id']}.json", x)

    @staticmethod
    def _inner_macros(steps: list[dict]) -> set[str]:
        return {s["args"]["macro"] for s, _ in m.walk(steps) if s["block"] == "macro" and s["args"].get("macro")}

    def _check_circle(self, x: dict, steps: list[dict]) -> None:
        seen: set[str] = set()
        todo = [*self._inner_macros(steps)]
        while todo:
            mid = todo.pop()
            if mid == x["id"]:
                raise MacroError("a macro can't be a block inside itself")
            if mid not in seen and mid in self.macros:
                seen.add(mid)
                todo += self._inner_macros(self.macros[mid]["steps"])

    def _named(self, args: dict) -> Any:
        """Makro w ustawieniach podane nazwą zapisujemy przez id, żeby zmiana nazwy niczego nie zepsuła."""
        return {**args, "macro": self._macro(args["macro"])["id"]} if args.get("macro") else args
