"""
engine/core.py — biblioteka makr, edycja i wykonywanie.

Jeden obiekt Engine trzyma wszystko pod jedną blokadą. Okno i model wołają
te same operacje (metody op_*), różnią się tylko polem `by`.

Makro można zmieniać, gdy działa: silnik czyta kolejny krok dopiero wtedy,
gdy do niego dojdzie. Zablokowany jest tylko krok, który właśnie pracuje,
oraz pętle i warunki, w których on siedzi (nie można ich usunąć ani
przenieść).
"""

import copy
import json
import math
import os
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

from engine import flow, graph, macros as m
from engine.graph_edit import GraphEdit, grow
from engine.graph_run import GraphRun
from engine.inner import InnerRuns
from engine.ahead import Ahead
from engine.blocks import Failed, Block, Context, NeedsConsent, NeedsSpot, NeedsWindow, Stopped, load_modules
from engine.macros import MacroError
from engine.ports import FRAMES, is_graph
from engine.secret import GONE, LOST, Vault, has_mark, marks, plain
from engine.session import Session
from engine.shelf import Shelf
from engine.starts import Starts

LOG_LINES = 200
UNDO_STEPS = 50
MAX_ROUNDS = 100_000
GRANT_SECONDS = 30 * 60
FINISHED = ("done", "skipped")


def home() -> Path:
    base = os.environ.get("RIGID_ENGINE_HOME")
    if base:
        return Path(base)
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "rigid-pipeline-mcp"


class Engine(GraphRun, GraphEdit, InnerRuns, Session, Shelf):
    def __init__(self, folder: Path | None = None, blocks: dict[str, Block] | None = None):
        self.folder = folder or home()
        self.blocks = blocks or load_modules()
        self.lock = threading.RLock()
        self.rev = 1                                # rośnie przy każdej zmianie; okno na nią czeka
        self.macros: dict[str, dict] = {}
        self.runs: dict[str, dict] = {}             # ostatnie uruchomienie każdego makra
        self.seen: dict[str, dict] = {}             # co pokazały klocki „Podgląd”, patrz engine/preview.py
        self.undo: dict[str, list[dict]] = {}
        self.user_edits: dict[str, int] = {}        # żeby model nie trafił w zły krok po Twojej zmianie
        self.model_saw: dict[str, int] = {}
        self.stopping: set[str] = set()
        self.secrets = Vault()
        self.session: dict[str, dict] = {}          # makro -> zmienne do wyłączenia silnika (engine/session.py)
        self.session_texts: dict[str, set[str]] = {}    # co z nich nie może trafić na dysk
        self.threads: dict[str, threading.Thread] = {}
        self.mouse: list[str] = []                  # kolejka do myszy, pierwszy ją trzyma (engine/inner.py)
        self.live = None        # trwające nagrywanie w programie, modules/_live.py
        self.approved: dict[str, list[str]] = {}    # trwałe zgody na komendy; poza makrem, żeby model ich nie dopisał
        self.requests: dict[str, dict] = {}         # zgody, na które czeka krok wykonywany osobno (macro_do)
        self.answered: dict[str, bool] = {}     # makro -> odpowiedź na ostatnią prośbę z macro_do
        self.hinted: set[tuple[str, str]] = set()    # podobne makra, o których model już wie
        self.granted: dict[tuple[str, str], float] = {}     # (makro, klucz) -> do kiedy ważna zgoda dla macro_do
        self.last_shot: str | None = None           # obraz, który ostatnio dostał model: jego numery elementów
        self._load()
        self.ahead = Ahead(self)        # zgody z góry
        self.starts = Starts(self)      # co uruchamia makra spoza okna; pracuje dopiero po starts.begin()

    # --- dysk -------------------------------------------------------------

    def _load(self) -> None:
        try:
            self.approved = json.loads((self.folder / "approved.json").read_text("utf-8"))
        except (OSError, ValueError):
            pass
        for path in sorted((self.folder / "macros").glob("*.json")):
            try:
                macro = json.loads(path.read_text("utf-8"))
                self.macros[macro["id"]] = macro
            except (ValueError, KeyError):
                path.rename(path.with_suffix(".broken"))    # nie kasujemy, ale nie blokuje startu
        for path in (self.folder / "runs").glob("*.json"):
            try:
                run = json.loads(path.read_text("utf-8"))
                if any(r["macro"] not in self.macros for r in self._everyone(run)):
                    continue
                self._tie(run)
            except (ValueError, KeyError):
                continue
            if run["status"] == "running":
                closed = "the engine was closed during this step; check what it managed to do, then resume"
                for r in [r for r in self._everyone(run) if r["status"] == "running"]:
                    r.update(status="failed", error=closed)
                    if r["at"] and not self._below(r):
                        r["steps"][r["at"]] = {"state": "failed", "error": closed}
                self._settle(run)
            self.runs[run["macro"]] = run

    def _touch(self) -> None:
        self.rev += 1

    def _save_macro(self, macro: dict) -> None:
        if is_graph(macro):
            self._faces(macro)
            graph.prune(macro, self.blocks)
            grow(macro, self.blocks)
        macro["updated"] = time.time()
        m.write_json(self.folder / "macros" / f"{macro['id']}.json", macro)
        self._faces_of_others(macro)
        self.ahead.after()
        self._touch()

    def _save_run(self, run: dict) -> None:
        run = self.runs[run["root"]] if "root" in run else run      # wewnętrzne zapisuje się razem z całym
        run["updated"] = time.time()
        for last in (False, False, True):
            try:
                m.write_json(self.folder / "runs" / f"{run['macro']}.json", self._flat(run))
                break
            except RuntimeError:        # klocek innej drogi właśnie dopisał coś do swojej pamięci
                if last:
                    raise
        self._touch()

    def _approved(self, mid: str) -> tuple[str, ...]:
        return tuple(self.approved.get(mid, ()))

    def settings(self) -> dict:
        try:
            saved = json.loads((self.folder / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        return {"db": str(self.folder / "data.db"), **saved, "backups": str(self.folder / "backups"),
                "home": str(self.folder)}

    def set_default_db(self, path: str) -> None:
        chosen = Path(path).expanduser()
        if not chosen.is_absolute():
            raise MacroError(f"path must be a full path, got {path}")
        self._save_setting("db", str(chosen))

    def set_default_llm(self, url: str) -> None:
        """Pusty adres = silnik sam szuka serwera."""
        if url and not url.startswith(("http://", "https://")):
            raise MacroError(f"url must start with http://, got {url}")
        self._save_setting("llm", url)

    def _save_setting(self, key: str, value: str) -> None:
        try:
            saved = json.loads((self.folder / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        m.write_json(self.folder / "settings.json", {**saved, key: value})
        self._touch()

    def _journal(self, macro: str):
        """Dziennik tego, co makra zmieniły na dysku; zostaje po usunięciu makra."""
        def write(action: str, path: str, to: str | None = None) -> None:
            line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "macro": macro, "action": action, "path": path}
            with self.lock, open(self.folder / "journal.jsonl", "a", encoding="utf-8", opener=_private) as f:
                f.write(json.dumps({**line, "to": to} if to else line, ensure_ascii=False) + "\n")
        return write

    # --- pomocnicze -------------------------------------------------------

    def _macro(self, ref: str) -> dict:
        """Po id albo po nazwie, bez względu na wielkość liter."""
        ref = str(ref or "").strip()
        if ref in self.macros:
            return self.macros[ref]
        named = [x for x in self.macros.values() if x["name"].casefold() == ref.casefold()]
        if len(named) == 1:
            return named[0]
        names = ", ".join(repr(x["name"]) for x in self.macros.values()) or "none yet"
        raise MacroError(f"no macro {ref!r}; saved macros: {names}")

    def _running(self, macro: dict) -> bool:
        return (self.runs.get(macro["id"]) or {}).get("status") == "running"

    def _paused(self, macro: dict) -> dict | None:
        run = self.runs.get(macro["id"])
        return run if run and run["status"] in ("failed", "waiting", "stopped") else None

    def _guard(self, macro: dict, sid: str, moving: bool, besides: dict | None = None) -> None:
        """Nie rusza kroku, na którym stoi uruchomienie: własne, jednej z dróg albo makra, które ma to makro w środku."""
        for root, run in self._standing(macro["id"]):
            at = run["at"] or (run["in"] or [None])[0]
            if at is None or run is besides:
                continue
            n = m.number_of(macro, sid)
            whose = "the run" if root["macro"] == macro["id"] else f"the run of {self.macros[root['macro']]['name']!r}"
            if root["status"] == "running" and at == sid:
                raise MacroError(f"step {n} is working right now, so it is locked; stop the macro or wait")
            if moving and (at == sid or sid in m.ancestors(macro, at)):
                raise MacroError(f"{whose} stands in step {n}, so it can't be moved or removed while it works; "
                                 "stop and reset the run first" if root["status"] == "running" else
                                 f"{whose} stands in step {n}; reset the run first")

    def _change(self, macro: dict, by: str, text: str) -> None:
        """Wołane PRZED zmianą: zapamiętuje stan do cofnięcia i wpis do historii zmian."""
        self.answered.pop(macro["id"], None)
        self.ahead.before(by)
        if by == "user":
            macro["touched"] = True     # od teraz zmiany modelu są oznaczane do przejrzenia
            self.user_edits[macro["id"]] = self.user_edits.get(macro["id"], 0) + 1
        stack = self.undo.setdefault(macro["id"], [])
        stack.append(copy.deepcopy({k: macro[k] for k in ("name", "desc", "params", "steps", "wires", "memory", "groups") if k in macro}))
        del stack[:-UNDO_STEPS]
        macro.setdefault("changes", []).append({"by": by, "text": text, "at": time.time()})
        del macro["changes"][:-30]

    def _pinned(self, step: dict) -> dict:
        """Wskazania elementów na zrzucie (numer, punkt) zamienia na kotwice, także w krokach w środku."""
        block = self.blocks.get(step.get("block", "")) if isinstance(step, dict) else None
        if block is None:
            return step                     # new_step powie, co jest nie tak
        out = dict(step)
        if isinstance(step.get("args"), dict):
            out["args"] = self._named(dict(step["args"])) if block.name == "macro" else dict(step["args"])
            for name, value in step["args"].items():
                if name in block.fields and block.fields[name].type in ("spot", "patch") and value not in (None, ""):
                    from modules._desk import pin, pin_patch
                    try:
                        out["args"][name] = pin(str(self.folder), value, self.last_shot) if block.fields[name].type == "spot" else \
                            pin_patch(str(self.folder), value, self.last_shot, block.fields[name].blank)
                    except ValueError as e:
                        raise MacroError(f"{name}: {e}") from None
        for branch in ("steps", "else"):
            if isinstance(step.get(branch), list):
                out[branch] = [self._pinned(s) for s in step[branch]]
        return out

    def _name(self, macro: dict, new: dict, given: dict) -> None:
        """Wynik dostaje domyślną nazwę, chyba że ktoś podał własną albo pustą."""
        if given.get("save_as") is None and not is_graph(macro):
            taken = {p["name"] for p in macro["params"]} | {s.get("save_as") for s, _ in m.walk(macro["steps"])}
            if name := flow.default_name(self.blocks[new["block"]], taken):
                new["save_as"] = name

    def _place(self, macro: dict, after=None, before=None, inside=None, branch: str = "steps") -> tuple[list, int, Any]:
        """Gdzie wstawić: za krokiem, przed krokiem, na końcu wnętrza kroku albo na końcu makra."""
        given = [x for x in (after, before, inside) if x not in (None, "")]
        if len(given) > 1:
            raise MacroError("give only one of: after, before, inside")
        if not given:
            return macro["steps"], len(macro["steps"]), None
        sid = m.step_id(macro, given[0])
        if inside not in (None, ""):
            step = m.find(macro, sid)
            if branch not in self.blocks[step["block"]].branches or is_graph(macro) and step["block"] not in FRAMES:
                inner = ", ".join(self.blocks[step["block"]].branches) or "no steps"
                raise MacroError(f"step {given[0]} ({step['block']}) can hold: {inner}")
            return step[branch], len(step[branch]), (sid, branch)
        steps, i, parent = m.locate(macro["steps"], sid)
        return steps, i + (after not in (None, "")), parent

    def _inserted(self, macro: dict, step: dict, steps: list, i: int, parent) -> None:
        """Krok wstawiony tuż przed miejscem, w którym stoi makro, ma się wykonać."""
        run = self._paused(macro)
        if not run or run["status"] == "waiting" or is_graph(macro):
            return
        following = steps[i + 1]["id"] if i + 1 < len(steps) else None
        same_place = tuple(run["in"] or ()) == tuple(parent or ())
        if same_place and run["at"] == following:
            run["at"] = step["id"]
            self._save_run(run)

    # --- widok ------------------------------------------------------------

    def _run_view(self, macro: dict) -> dict | None:
        run = self.runs.get(macro["id"])
        if not run:
            return None
        view = {k: run.get(k) for k in ("status", "at", "ask", "error", "started", "updated", "shot", "event")}
        view["log"] = [{**line, "text": _short(line["text"])} for line in run["log"]]
        view["values"] = {k: _short(v) for k, v in run["values"].items()}
        view["steps"] = {sid: {k: (_short(v) if k == "output" else v) for k, v in s.items()}
                         for sid, s in run["steps"].items()}
        view["frames"] = {sid: {"i": f["i"], "n": f["n"]} for sid, f in run["frames"].items() if "i" in f}
        path = [r for r in self._path(run) if r["at"]]
        here = [r for r in path if r["macro"] == macro["id"]]
        view["step"] = m.number_of(macro, here[-1]["at"]) if here else None
        view["inside"] = [{"macro": r["macro"], "name": self.macros[r["macro"]]["name"], "step": m.number_of(self.macros[r["macro"]], r["at"])}
                          for r in path if r["macro"] != macro["id"]]
        return view

    def _flow_view(self, macro: dict) -> dict:
        found = flow.scan(macro, self.blocks)
        return {"names": {k: v.view() for k, v in found["names"].items()}, "items": {k: v.view() for k, v in found["items"].items()},
                "problems": [{**p, "n": m.number_of(macro, p["step"])} for p in found["problems"]]}

    def view(self, macro: dict) -> dict:
        return {**{k: macro.get(k) for k in ("id", "name", "desc", "params", "steps", "changes", "updated")},
                "can_undo": bool(self.undo.get(macro["id"])) and not self._running(macro),
                **self._graph_view(macro), "run": self._run_view(macro), "live": self.live.view() if self.live and self.live.macro == macro["id"] else None, "request": self.requests.get(macro["id"]), "start": self._start_view(macro), "ahead": self.ahead.view(macro),
                **self._flow_view(macro)}

    def _start_view(self, macro: dict) -> dict | None:
        view = self.starts.view(macro)
        return view and {**view, "problem": view["problem"] or self.starts.key_problem(macro)}

    def brief(self, macro: dict) -> dict:
        run = self.runs.get(macro["id"])
        return {"id": macro["id"], "name": macro["name"], "desc": macro["desc"], "params": macro["params"], "graph": is_graph(macro),
                "count": sum(1 for _ in m.walk(macro["steps"])), "status": run["status"] if run else None, "start": self.starts.brief(macro, run)}

    def text(self, macro: dict) -> dict:
        """Zwięzły widok dla modelu."""
        self.model_saw[macro["id"]] = self.user_edits.get(macro["id"], 0)
        run = self.runs.get(macro["id"])
        out = {"macro": macro["name"], "desc": macro["desc"],
               "params": {p["name"]: p["value"] for p in macro["params"]},
               "steps": m.outline(macro, run["steps"] if run else None)}
        if problems := flow.scan(macro, self.blocks)["problems"]:
            out["problems"] = [f"step {m.number_of(macro, p['step'])}, {p['field']}: {p['text']}" for p in problems[:10]]
        if self.starts.step(macro) and not self.starts.is_on(macro):
            out["start"] = "the start block is off until the user turns it on in the macro window"
        if self.ahead.step(macro):
            allowed = self.ahead.allowed(macro["id"])
            out["permissions"] = f"allowed in advance: {', '.join(allowed) or 'nothing'}; a change by you turns this off" if self.ahead.is_on(macro) else \
                "nothing is allowed in advance until the user turns the block with permissions on in the macro window"
        if macro["id"] in self.requests:
            out["next"] = ("The user has not answered yet in the macro window. Check again with macro_show and wait_seconds=60, "
                           "then repeat your last macro_do.")
        elif macro["id"] in self.answered:
            out["next"] = ("The user allowed it: repeat your last macro_do with the same arguments now." if self.answered[macro["id"]]
                           else "The user refused it. Don't ask for it again; ask them what to do instead.")
        if not run:
            return out
        out["status"] = run["status"]
        leaf = self._path(run)[-1]
        where = self.macros[leaf["macro"]]
        n = m.number_of(where, leaf["at"]) if leaf["at"] else None
        if n and where is not macro:
            n = f"{n} of the macro {where['name']!r}"
        if run["status"] == "waiting" and run["ask"].get("note"):
            out["question"] = f"your own note for this moment: {run['ask']['question']}"
            out["goal"] = macro["desc"] or macro["name"]
            if run["ask"]["rounds"]:
                out["progress"] = "round " + ", ".join(run["ask"]["rounds"])
            out["next"] = ("This is your note to yourself. Compare the goal with the results and the picture. If all is well, "
                           "macro_continue with a short answer. If not, fix the steps with macro_change first.")
        elif run["status"] == "waiting" and run["ask"].get("spot"):
            out["question"] = run["ask"]["question"]
            out["next"] = (f"Look at the picture. If you clearly see the element of step {n}, macro_change that step with "
                           f"{{\"{run['ask']['spot']}\": its number}} and macro_continue. If you are not sure, ask the user "
                           "to click it in the macro window (macro_window gives its address).")
        elif run["status"] == "waiting" and run["ask"].get("windows"):
            out["question"] = run["ask"]["question"]
            out["next"] = (f"If you know which window it is, macro_change step {m.number_of(where, run['ask']['step'])} and macro_continue. If not, the user can "
                           "pick it with a button in the macro window (macro_window gives its address).")
        elif run["status"] == "waiting":
            if fields := run["ask"].get("fields"):
                out["answer_with"] = "an object: " + ", ".join(f"{f.get('name', 'answer')} ({f['answer']})" for f in fields)
            if run["ask"].get("after"):
                out["after_error"] = run["ask"]["after"]
            out["question"] = run["ask"]["question"] + (f" (one of: {', '.join(run['ask']['buttons'])})" if run["ask"].get("buttons") else "")
            out["next"] = ("Only the user can type the password, in the macro window (macro_window gives its address). Never ask for it in the chat. "
                           "Tell them, then check with macro_show." if any(f.get("answer") == "password" for f in [run["ask"], *run["ask"].get("fields", [])]) else
                           "Only the user can allow this, with a button in the macro window (macro_window gives its "
                           "address). Tell them, then check with macro_show." if run["ask"].get("consent") else
                           "This question is for the user: ask them, then macro_continue with their answer."
                           if run["ask"]["who"] == "user" else
                           "This question is for you: check it, then macro_continue with your answer.")
        elif run["status"] == "failed":
            out["error"] = run["error"]
            out["next"] = (f"Fix only step {n} with macro_change, then macro_continue. Finished steps are not repeated."
                           if n else "Call macro_continue.")
        elif run["status"] == "stopped":
            out["next"] = f"macro_continue goes on from step {n}." if n else "macro_continue goes on."
        elif run["status"] == "running":
            out["next"] = "macro_show with wait_seconds=60 waits for it."
        saved = {k: _short(v, 300) for k, v in run["values"].items() if k not in out["params"]}
        if saved:
            out["saved"] = saved
        if image := self._shown_image(run.get("shot")) or run.get("image"):
            out["image"] = image
        if run["log"]:
            out["log"] = [_short(line["text"], 300) for line in run["log"][-10:]]
        return out

    def check_fresh(self, ref: str) -> None:
        """Numery kroków, które zna model, mogły się przesunąć po zmianie w oknie."""
        x = self._macro(ref)
        if self.user_edits.get(x["id"], 0) != self.model_saw.get(x["id"], 0):
            raise MacroError("the user has just changed this macro in the window, so step numbers may differ. "
                             f"Nothing was done. Current steps:\n{self.text(x)['steps']}\nRepeat with the right number.")

    # --- operacje: biblioteka i edycja ------------------------------------

    def _steps_of(self, macro: str) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self.macros[macro]["steps"]) if macro in self.macros else []

    def op_create(self, by: str, name: str, desc: str = "", params: Any = None, steps: list | None = None) -> dict:
        name = str(name).strip()
        if not name:
            raise MacroError("a macro needs a name")
        if any(x["name"].casefold() == name.casefold() for x in self.macros.values()):
            raise MacroError(f"there already is a macro {name!r}; change it or pick another name"
                             + (". " + self._how_to_run(self._macro(name)) if by == "model" else ""))
        if by == "model" and (same := self._alike(name, str(desc), params)) and (same["id"], name) not in self.hinted:
            self.hinted.add((same["id"], name))
            raise MacroError(f"the saved macro {same['name']!r} looks like the same job: {same['desc']}. {self._how_to_run(same)} "
                             "Only if it really does something else, call macro_create again")
        mid = base = m.slug(name)
        n = 2
        while mid in self.macros:
            mid, n = f"{base}-{n}", n + 1
        macro = {"id": mid, "name": name, "desc": str(desc).strip(), "params": m.check_params(params),
                 "steps": [m.new_step(self.blocks, s) for s in steps or []], "created": time.time(), "touched": by == "user",
                 "changes": [{"by": by, "text": "create", "at": time.time()}]}
        self.macros[mid] = macro
        self._save_macro(macro)
        return macro

    def _alike(self, name: str, desc: str, params: Any) -> dict | None:
        """Gotowe makro o podobnej nazwie, opisie albo tych samych parametrach: model ma je uruchomić, a nie budować kopię."""
        words = set(name.casefold().split())
        inputs = set(params) if isinstance(params, dict) else set()
        for x in self.macros.values():
            known = set(x["name"].casefold().split())
            close = desc and x["desc"] and SequenceMatcher(None, desc.casefold(), x["desc"].casefold()).ratio() > 0.8
            if x["steps"] and (words and (words <= known or known <= words) or close
                               or len(inputs) > 1 and inputs == {p["name"] for p in x["params"]}):
                return x
        return None

    def _how_to_run(self, x: dict) -> str:
        params = {p["name"]: p["value"] for p in x["params"]}
        values = f", params={json.dumps(params, ensure_ascii=False)} with your own values" if params else ""
        return f"Don't rebuild or change it: macro_run(macro={x['name']!r}{values})."

    def op_edit(self, by: str, macro: str, name: str | None = None, desc: str | None = None,
                params: Any = None, renamed: dict | None = None) -> dict:
        """renamed: {stara: nowa} przenosi na nową nazwę parametru odwołania {stara} i linie, także w makrach, które mają to makro jako klocek."""
        x = self._macro(macro)
        if name is not None:
            name = str(name).strip()
            if not name:
                raise MacroError("a macro needs a name")
            if any(o is not x and o["name"].casefold() == name.casefold() for o in self.macros.values()):
                raise MacroError(f"there already is a macro {name!r}")
        checked = m.check_params(params) if params is not None else None
        self._change(x, by, "edit")
        if name is not None:
            x["name"] = name
        if desc is not None:
            x["desc"] = str(desc).strip()
        if checked is not None:
            x["params"] = checked
            self._rename_params(x, dict(renamed or {}))
        self._save_macro(x)
        return x

    def op_delete(self, by: str, macro: str) -> None:
        x = self._macro(macro)
        if self._busy(x):
            raise MacroError("the macro is working; stop it first")
        if users := [o["name"] for o in self.macros.values() if o is not x and x["id"] in self._inner_macros(o["steps"])]:
            raise MacroError(f"this macro is a block in {', '.join(map(repr, users))}; remove it there first")
        # plik zostaje w trash/, żeby pomyłkę dało się odkręcić
        source = self.folder / "macros" / f"{x['id']}.json"
        trash = self.folder / "trash"
        trash.mkdir(mode=0o700, exist_ok=True)
        source.replace(trash / f"{x['id']}-{int(time.time())}.json")
        (self.folder / "runs" / f"{x['id']}.json").unlink(missing_ok=True)
        for store in (self.macros, self.runs, self.undo, self.user_edits, self.model_saw):
            store.pop(x["id"], None)
        self.session.pop(x["id"], None)
        self._forget_passwords(x["id"])
        self.starts.forget(x["id"])
        self.ahead.forget(x["id"])
        if self.approved.pop(x["id"], None):
            m.write_json(self.folder / "approved.json", self.approved)
        self._touch()

    def op_add(self, by: str, macro: str, step: dict, after=None, before=None, inside=None,
               branch: str = "steps", link: list | None = None) -> dict:
        """link: [klocek, kropka, in | out], z której w grafie wyciągnięto linię do nowego klocka."""
        x = self._macro(macro)
        new = m.new_step(self.blocks, self._pinned(step), is_graph(x))
        self._check_circle(x, [new])
        steps, i, parent = self._place(x, after, before, inside, branch)
        if new["block"] == "start":
            if self.starts.step(x):
                raise MacroError("this macro already has a start block; change that one")
            if inside not in (None, "") or parent:
                raise MacroError("the start block stays outside of loops")
            i = i if is_graph(x) else 0
        if new["block"] == "allow_ahead":
            if self.ahead.step(x):
                raise MacroError("this macro already has a block with permissions; change that one")
            if inside not in (None, "") or parent:
                raise MacroError("the block with permissions stays outside of loops")
            i = i if is_graph(x) else int(self.starts.step(x) is not None)
        self._name(x, new, step)
        if by == "model" and x.get("touched"):
            new["mark"] = {"kind": "added"}
        self._change(x, by, f"add {new['block']}")
        steps.insert(i, new)
        self._inserted(x, new, steps, i, parent)
        if is_graph(x) and "x" not in step and after in (None, ""):
            self._free_spot(x, new, parent)
        if is_graph(x) and (link or after not in (None, "")):
            wires = list(x["wires"])
            try:
                if link:
                    self._faces(x)
                    self._join(x, link, new)
                else:
                    self._splice(x, steps[i - 1], new, "x" in step)
            except MacroError:          # tu nie pasuje, więc makro zostaje takie, jakie było
                steps.pop(i)
                x["wires"] = wires
                self.undo[x["id"]].pop()
                x["changes"].pop()
                raise
            if after not in (None, "") and not link:
                self._join_group(x, steps[i - 1], new)
        self._save_macro(x)
        return x

    def op_change(self, by: str, macro: str, step, args: dict | None = None, title: str | None = None,
                  save_as: str | None = None) -> dict:
        """args dopisują się do obecnych: wystarczy podać to, co się zmienia. Puste = wartość domyślna."""
        x = self._macro(macro)
        sid = m.step_id(x, step)
        self._guard(x, sid, moving=False)
        old = m.find(x, sid)
        block = self.blocks[old["block"]]
        merged = m.check_args(block, {**old["args"], **self._pinned({"block": old["block"], "args": args or {}})["args"]}, is_graph(x))
        merged = {k: v for k, v in merged.items() if v not in (None, "") or block.fields[k].required}
        if save_as and is_graph(x):
            raise MacroError("in a graph draw a line from the result to memory")
        name = m.check_name(save_as) if save_as else save_as
        self._check_circle(x, [{**old, "args": merged}])
        broken = any(run["status"] == "failed" and run["at"] == sid for _, run in self._standing(x["id"]))
        if by == "model" and x.get("touched") and not broken:
            for p in x["params"]:           # parametr przestałby działać
                hole = "{" + p["name"] + "}"
                if any(hole in str(v) and hole not in str(merged.get(k, "")) for k, v in old["args"].items()):
                    raise MacroError(f"this step uses the parameter {hole}, so keep it. For another value: "
                                     f"macro_run(macro={x['name']!r}, params={{{json.dumps(p['name'])}: ...}})")
        self._change(x, by, f"change {old['block']}")
        now = m.find(x, sid)
        if by == "model" and x.get("touched") and "mark" not in now:
            now["mark"] = {"kind": "changed", "before": copy.deepcopy(
                {k: now[k] for k in ("args", "title", "save_as") if k in now})}
        elif by == "user":
            now.pop("mark", None)
        if old["block"] == "python" and is_graph(x):
            self._code_changed(x, now, merged.get("code", ""))
        now["args"] = merged
        for key, value in (("title", title), ("save_as", name)):
            if value:
                now[key] = value
            elif value == "":
                now.pop(key, None)
        own = self.runs.get(x["id"])
        for root, run in [*([(own, own)] if own and own["status"] == "done" else []), *self._standing(x["id"])]:
            if root["status"] == "running":
                continue
            run["steps"].pop(sid, None)
            run.get("memory", {}).pop(sid, None)
            if run["status"] == "waiting" and run["at"] == sid and not self._below(run):     # pytanie dotyczyło starej wersji kroku
                run.update(status="stopped", ask=None)
                self._settle(root)
            self._save_run(root)
        self._save_macro(x)
        return x

    def _several(self, x: dict, refs: list) -> list[str]:
        """Zaznaczone kroki w kolejności z makra; krok ze środka zaznaczonego jedzie razem z nim."""
        chosen = {m.step_id(x, r) for r in refs}
        if not chosen:
            raise MacroError("no steps given")
        return [s["id"] for s, _ in m.walk(x["steps"]) if s["id"] in chosen and not chosen & set(m.ancestors(x, s["id"]))]

    def op_wrap(self, by: str, macro: str, steps: list, step: dict) -> dict:
        """Wkłada gotowe kroki do nowej pętli albo warunku, w miejscu pierwszego z nich."""
        x = self._macro(macro)
        if is_graph(x):
            raise MacroError("in a graph add the loop and move the blocks inside it")
        chosen = self._several(x, steps)
        for sid in chosen:
            self._guard(x, sid, moving=True)
        new = m.new_step(self.blocks, self._pinned(step))
        if "steps" not in self.blocks[new["block"]].branches:
            raise MacroError(f"{new['block']} can't hold steps; use repeat, each or if")
        if by == "model" and x.get("touched"):
            new["mark"] = {"kind": "added"}
        self._change(x, by, f"wrap in {new['block']}")
        here, i, _ = m.locate(x["steps"], chosen[0])
        here.insert(i, new)
        new["steps"] += [self._take(x, sid) for sid in chosen]
        self._save_macro(x)
        return x

    def _take(self, x: dict, sid: str) -> dict:
        steps, i, _ = m.locate(x["steps"], sid)
        return steps.pop(i)

    def op_remove(self, by: str, macro: str, step) -> dict:
        x = self._macro(macro)
        if isinstance(step, list):
            chosen = self._several(x, step)
            for sid in chosen:
                self._guard(x, sid, moving=True)
            self._change(x, by, f"remove {len(chosen)} steps")
            for sid in chosen:
                self._take(x, sid)
            self._save_macro(x)
            return x
        sid = m.step_id(x, step)
        steps, i, parent = m.locate(x["steps"], sid)
        run = self._paused(x)
        stands_here = run and run["at"] == sid and not is_graph(x)
        self._guard(x, sid, moving=True, besides=run if stands_here else None)
        self._change(x, by, f"remove {steps[i]['block']}")
        del steps[i]
        if stands_here:     # makro stało na usuniętym kroku: ruszy od następnego
            run.update(at=steps[i]["id"] if i < len(steps) else None, status="stopped", ask=None, error=None)
            run["frames"].pop(sid, None)
            self._save_run(run)
        self._save_macro(x)
        return x

    def op_move(self, by: str, macro: str, step, after=None, before=None, inside=None, branch: str = "steps") -> dict:
        x = self._macro(macro)
        chosen = self._several(x, step if isinstance(step, list) else [step])
        for sid in chosen:
            self._guard(x, sid, moving=True)
        target = next((t for t in (after, before, inside) if t not in (None, "")), None)
        if target is not None:
            tid = m.step_id(x, target)
            if {tid, *m.ancestors(x, tid)} & set(chosen):
                raise MacroError("a step can't be moved into itself")
        self._place(x, after, before, inside, branch)       # sprawdza, zanim cokolwiek ruszymy
        after, before, inside = (m.step_id(x, t) if t not in (None, "") else None for t in (after, before, inside))
        self._change(x, by, f"move {m.find(x, chosen[0])['block'] if len(chosen) == 1 else f'{len(chosen)} steps'}")
        moved = [self._take(x, sid) for sid in chosen]
        steps, i, _ = self._place(x, after, before, inside, branch)
        steps[i:i] = moved
        self._save_macro(x)
        return x

    def op_undo(self, by: str, macro: str) -> dict:
        x = self._macro(macro)
        if self._busy(x):
            raise MacroError("the macro is working; stop it first")
        stack = self.undo.get(x["id"])
        if not stack:
            raise MacroError("nothing to undo")
        if by == "user":
            self.user_edits[x["id"]] = self.user_edits.get(x["id"], 0) + 1
        x.pop("groups", None)
        x.update(stack.pop())
        self._session_changed(x, {})
        self._check_place(x)
        self._save_macro(x)
        return x

    def _check_place(self, x: dict) -> None:
        """Po cofnięciu krok, na którym stało makro, mógł zniknąć."""
        for root, run in self._standing(x["id"]):
            spots = [s for s in (run["at"], (run["in"] or [None])[0]) if s]
            if is_graph(x) and all(m.locate(x["steps"], s) for s in (*spots, *run["frames"])):
                continue
            if all(m.locate(x["steps"], s) for s in spots):
                if not run["at"] or tuple(m.locate(x["steps"], run["at"])[2] or ()) == tuple(run["in"] or ()):
                    continue
            self.op_reset("user", root["macro"])

    def op_accept(self, by: str, macro: str, step=None) -> dict:
        """Zostaw zmianę modelu (bez step: wszystkie)."""
        x = self._macro(macro)
        only = m.step_id(x, step) if step not in (None, "") else None
        for s, _ in m.walk(x["steps"]):
            if only in (None, s["id"]):
                s.pop("mark", None)
        self._save_macro(x)
        return x

    def op_reject(self, by: str, macro: str, step) -> dict:
        """Cofnij zmianę modelu w jednym kroku, bez ruszania późniejszych zmian."""
        x = self._macro(macro)
        sid = m.step_id(x, step)
        mark = m.find(x, sid).get("mark")
        if not mark:
            raise MacroError("the model did not change this step")
        if mark["kind"] == "added":
            return self.op_remove(by, macro, sid)
        self._guard(x, sid, moving=False)
        self._change(x, by, "reject")
        s = m.find(x, sid)
        for key in ("mark", "args", "title", "save_as"):
            s.pop(key, None)
        s.update(copy.deepcopy(mark["before"]))
        self._save_macro(x)
        return x

    # --- operacje: uruchamianie -------------------------------------------

    def op_start(self, by: str, macro: str, on: bool = True) -> dict:
        """Włącza i wyłącza klocek „Start”. Tylko człowiek decyduje, czy makro może ruszać samo."""
        x = self._macro(macro)
        if by != "user":
            raise MacroError("only the user can turn the start block on or off, in the macro window")
        self.starts.switch(x, on)
        return x

    def op_ahead(self, by: str, macro: str, on: bool = True) -> dict:
        """Włącza i wyłącza zgody z góry. Tylko człowiek, i to w oknie."""
        x = self._macro(macro)
        if by != "user":
            raise MacroError("only the user can allow things in advance, in the macro window")
        self.ahead.switch(x, on)
        return x

    def op_run(self, by: str, macro: str, params: dict | None = None, event: dict | None = None) -> dict:
        """event: co uruchomiło makro spoza okna, {how: key | terminal | file, paths}."""
        x = self._macro(macro)
        if self._running(x):
            raise MacroError("this macro is already working")
        run = self._new_run(x, params, event)
        if by == "model" and params:
            run["model_values"] = True
        self._forget_passwords(x["id"])
        self.runs[x["id"]] = run
        self._launch(x, run)
        return x

    def _new_run(self, x: dict, params: dict | None, event: dict | None = None, root: str | None = None) -> dict:
        if not x["steps"]:
            raise MacroError("this macro has no steps yet")
        values = {p["name"]: p["value"] for p in x["params"]}
        for p in x["params"]:
            if p.get("choices") and str(now := (params or {}).get(p["name"], p["value"])) not in p["choices"] and m.needed(p, x["params"], params or {}):
                raise MacroError(f"{p['name']} must be one of {', '.join(p['choices'])}; got {str(now)[:60]!r}")
        if unknown := set(params or {}) - set(values):
            raise MacroError(f"unknown parameter {', '.join(sorted(unknown))}; it takes: {', '.join(values) or 'none'}")
        run = {"macro": x["id"], "status": "running", "at": x["steps"][0]["id"], "in": None, "frames": {}, "steps": {},
               "values": {**self._memory_at_start(x), **values, **(params or {})}, "log": [], "ask": None, "error": None, "consents": [], "shared": {"began": time.time()},
               "memory": {}, "below": {}, "started": time.time()}
        if event:
            run["event"] = {"how": str(event.get("how")), "paths": [str(p) for p in event.get("paths") or []]}
            if self.starts.is_on(x) and self.starts.settings(x)["hands"]:
                run["consents"] += ["screen", "browser"]
        if is_graph(x):
            if root is None:
                self.seen.pop(x["id"], None)
            else:
                run["root"] = root
            self._begin(x, run)
        return run

    def op_resume(self, by: str, macro: str, answer: Any = None, skip: bool = False, start=None) -> dict:
        """start: wcześniejszy krok z tej samej listy, od którego zacząć jeszcze raz."""
        x = self._macro(macro)
        run = self._paused(x)
        if not run:
            raise MacroError("this macro is already working" if self._running(x) else
                             "there is nothing to continue; use run")
        if start not in (None, "") and run["at"] and is_graph(x):
            raise MacroError("in a graph run the macro again from the beginning")
        if start not in (None, "") and run["at"]:
            siblings, now, _ = m.locate(x["steps"], run["at"])
            chosen = next((i for i, s in enumerate(siblings) if s["id"] == m.step_id(x, start)), None)
            if chosen is None or chosen > now:
                raise MacroError("start must be an earlier step of the same list")
            run["at"] = siblings[chosen]["id"]
            for step in siblings[chosen:now + 1]:
                run["steps"].pop(step["id"], None)
                run.get("memory", {}).pop(step["id"], None)
                run["frames"].pop(step["id"], None)
            self._launch(x, run)
            return x
        if run["status"] == "waiting" and run["ask"].get("early"):      # pytanie dotyczyło dalszego kroku, a makro jeszcze nie ruszyło
            run["windows_known"] = skip
            run["steps"].pop(run["ask"]["step"], None)
            self._launch(x, run)
            return x
        path = self._path(run)          # odpowiedź i pominięcie dotyczą miejsca, które naprawdę stoi
        outer, outer_run, run = x, run, path[-1]
        x = self.macros[run["macro"]]
        if run["status"] == "waiting" and not skip and run["ask"].get("consent"):
            raise MacroError("only the user can allow this, with a button in the macro window")
        if run["status"] == "waiting" and not skip and (run["ask"].get("spot") or run["ask"].get("windows")):
            pass                            # ten sam krok jeszcze raz, zwykle już z nowym wskazaniem
        elif run["status"] == "waiting" and not skip:
            if answer in (None, ""):
                raise MacroError(f"the macro waits for an answer to: {run['ask']['question']}")
            step = m.find(x, run["at"])
            asked = run["ask"]
            answer = self._checked(outer["id"], by, asked, answer)
            if asked.get("allows") and by == "user" and "screen" not in outer_run.setdefault("consents", []):
                outer_run["consents"].append("screen")
            if is_graph(x):
                self._answered(x, run, step, {"result": answer} if step["block"] == "ask" and "fields" not in asked else answer)
            elif step["block"] == "message":
                run["steps"][run["at"]] = {"state": "done"}
                self._advance(x, run)
            else:
                run["values"]["answer"] = answer
                if step.get("save_as"):
                    run["values"][step["save_as"]] = answer
                run["steps"][run["at"]] = {"state": "done", "output": answer}
                self._advance(x, run)
        elif skip and run["at"]:
            run["steps"][run["at"]] = {"state": "skipped"}
            run.get("memory", {}).pop(run["at"], None)
            run["frames"].pop(run["at"], None)
            self._advance(x, run)
        self._launch(outer, outer_run, path)
        return outer

    def _checked(self, mid: str, by: str, asked: dict, answer: Any) -> Any:
        """Sprawdzona odpowiedź: jedna albo, gdy pytań jest kilka, {kropka: odpowiedź}. Hasła są już tylko znacznikami."""
        fields = asked.get("fields") or [asked]
        if by != "user" and any(f.get("answer") == "password" for f in fields):
            raise MacroError("only the user can type a password, in the macro window")
        if "fields" in asked:
            names = [f.get("name", "answer") for f in fields]
            try:
                given = json.loads(answer) if isinstance(answer, str) else answer
            except ValueError:
                given = None
            if not isinstance(given, dict):
                raise MacroError(f"answer all the questions with an object: {', '.join(names)}")
            said = {f["id"]: given.get(f["id"], given.get(name)) for f, name in zip(fields, names)}
            if missing := [name for f, name in zip(fields, names) if said[f["id"]] in (None, "")]:
                raise MacroError(f"no answer yet: {', '.join(missing)}")
        else:
            said = {"result": answer}
        said = {f.get("id", "result"): check_answer(f, said[f.get("id", "result")]) for f in fields}        # najpierw wszystkie, żeby zła nie zostawiła haseł
        said = {f.get("id", "result"): self.secrets.keep(mid, said[f.get("id", "result")]) if f.get("answer") == "password" else said[f.get("id", "result")] for f in fields}
        return {**asked["known"], **said} if "fields" in asked else said["result"]

    def op_allow(self, by: str, macro: str, yes: bool = True) -> dict:
        """Odpowiedź na NeedsConsent. Tylko z okna: model nie może zgodzić się sam."""
        x = self._macro(macro)
        run = self._paused(x)
        if by != "user":
            raise MacroError("only the user can allow this, with a button in the macro window")
        if request := self.requests.pop(x["id"], None):
            self.answered[x["id"]] = yes
            if yes and request["lasting"]:
                self.approved.setdefault(x["id"], []).append(request["key"])
                m.write_json(self.folder / "approved.json", self.approved)
            elif yes:
                self.granted[x["id"], request["key"]] = time.time() + GRANT_SECONDS
            self._touch()
            return x
        if not run or run["status"] != "waiting" or not run["ask"].get("consent"):
            raise MacroError("nothing waits for permission")
        path = self._path(run)
        leaf = path[-1]
        if yes:
            if run["ask"].get("lasting"):       # trwała zgoda należy do makra, w którym jest ten krok
                self.approved.setdefault(leaf["macro"], []).append(run["ask"]["key"])
                m.write_json(self.folder / "approved.json", self.approved)
            else:
                run.setdefault("consents", []).append(run["ask"]["key"])
            self._launch(x, run, path)
        else:
            error = "the user did not allow this"
            leaf["steps"][leaf["at"]] = {"state": "failed", "error": error}
            leaf.update(status="failed", ask=None, error=error)
            self._settle(run)
            self._finish(run, run["status"], run["error"])
        return x

    def op_stop(self, by: str, macro: str) -> dict:
        x = self._macro(macro)
        if self._running(x):
            self.stopping.add(x["id"])
        return x

    def op_live(self, by: str, macro: str, on: bool = True, back: str = "", after=None, inside=None, branch: str = "steps") -> dict:
        """Nagrywanie w samym programie: włącza je i wyłącza człowiek. Bez miejsca kroki idą na koniec."""
        x = self._macro(macro)
        if by != "user":
            raise MacroError("only the user can record")
        if on and self._running(x):
            raise MacroError("the macro is working; stop it first")
        self._place(x, after, None, inside, branch)
        if self.live:
            self.live.stop()
        if on:
            from modules._live import Live
            try:
                self.live = Live(self, x["id"], back, {"after": after} if after else {"inside": inside, "branch": branch} if inside else {})
            except ValueError as problem:
                raise MacroError(str(problem)) from None
        self._touch()
        return x

    def op_reset(self, by: str, macro: str, skip_file: bool = False) -> dict:
        """Makro uruchomione przez plik wraca do niego od początku, chyba że skip_file."""
        x = self._macro(macro)
        if self._running(x):
            raise MacroError("the macro is working; stop it first")
        if (run := self._paused(x)) and not skip_file:
            self.starts.again(x, run)
        self.runs.pop(x["id"], None)
        self.seen.pop(x["id"], None)
        self._forget_passwords(x["id"])
        (self.folder / "runs" / f"{x['id']}.json").unlink(missing_ok=True)
        self._touch()
        return x

    def do(self, by: str, macro: str, step: dict, after=None, save: bool = True, quick: bool = False, inside=None,
           branch: str = "steps") -> dict:
        """Wykonuje jeden krok od razu i dopisuje go do makra tylko wtedy, gdy się udał (i save)."""
        with self.lock:
            x = self._macro(macro)
            self.answered.pop(x["id"], None)
            new = m.new_step(self.blocks, self._pinned(step), is_graph(x))
            self._name(x, new, step)
            block = self.blocks[new["block"]]
            if block.run is None:
                raise MacroError(f"{block.name} can't be tried on its own; add it with macro_add")
            if self._running(x):
                raise MacroError("the macro is working; stop it first")
            if after not in (None, ""):
                after = m.step_id(x, after)
            if inside not in (None, ""):
                inside = m.step_id(x, inside)
            self._place(x, after, None, inside, branch)     # błąd ma wyjść, zanim cokolwiek klikniemy
            last = self.runs.get(x["id"])
            names = {**{p["name"]: p["value"] for p in x["params"]}, **(last["values"] if last else {})}
            args = self._arguments(block, new, names)
            shared = copy.deepcopy(last.get("shared", {})) if last else {}
            token = f"do {x['id']}" if block.uses == "mouse" else ""
            if token and self.mouse:
                raise MacroError("another macro is using the mouse and keyboard right now")
            if token:
                self.mouse.append(token)
            now = time.time()
            keys = [k for (mid, k), until in self.granted.items() if mid == x["id"] and until > now]
            if by == "user":
                keys += ["screen", "browser", "clipboard"]       # sam klika, więc nie pytamy, czy wolno
        halt = threading.Event()
        ctx = Context(halt.is_set, stop=halt.set, allowed=(*keys, *self._approved(x["id"])), journal=self._journal(x["name"]), settings=self.settings(),
                      shared=shared, macro=x["id"], single=True, by=by, quick=quick, reveal=self.secrets.reveal, steps=lambda: self._steps_of(x["id"]))
        output, error = None, None
        try:
            _no_password(block, args)
            output = self.secrets.hide(_plain(block.run(ctx, **args)))
        except NeedsConsent as e:
            with self.lock:
                self.requests[x["id"]] = {"consent": e.what, "subject": e.subject, "key": e.key, "plan": e.plan,
                                          "lasting": e.lasting, "question": str(e)}
                self._touch()
            return {"ok": False, "macro": x, "shot": None, "image": None,
                    "error": f"{e}. A question with a button is now in the macro window (macro_window gives its address). "
                             "Tell the user, call macro_show with wait_seconds=60, and once it is allowed repeat this call with the same arguments"}
        except Exception as e:
            error = self.secrets.hide(_message(e))
        finally:
            ctx.model_text, ctx.window_text = self.secrets.hide(ctx.model_text), self.secrets.hide(ctx.window_text)
            if token:
                self._drop_mouse(ctx.macro, token)
        with self.lock:
            x = self._macro(x["id"])
            for key in keys:
                if key in ("screen", "browser") and by == "model":      # to wiele kroków pod rząd
                    self.granted[x["id"], key] = time.time() + GRANT_SECONDS
                else:
                    self.granted.pop((x["id"], key), None)
            if by == "model" and ctx.shot:
                self.last_shot = ctx.shot
            result = {"shot": ctx.shot, "image": self._shown_image(ctx.shot) if by == "model" else None}
            if not error and save:
                paused = self._paused(x)
                stands = paused and (paused["at"], paused["in"])
                known = {s["id"] for s, _ in m.walk(x["steps"])}
                self.op_add(by, x["id"], {k: v for k, v in new.items() if k not in ("x", "y")} if is_graph(x) else new, after=after, inside=inside, branch=branch)
                result["step"] = next(s["id"] for s, _ in m.walk(x["steps"]) if s["id"] not in known)
                if is_graph(x):
                    self._did(x, names, result["step"], output)
                if stands:                  # krok już się wykonał, więc wznowienie go nie powtórzy
                    paused["at"], paused["in"] = stands
                    self._save_run(paused)
            if shared or (not error and save and new.get("save_as")):
                run = self._any_run(x, names)
                run["shared"] = shared
                if not error and save and new.get("save_as"):
                    run["values"][new["save_as"]] = output
                self._save_run(run)
        if error:
            return {"ok": False, "error": error, "macro": x, **result}
        return {"ok": True, "output": _short(output), "text": ctx.model_text, "view": ctx.window_text, "saved": save, "macro": x, **result}

    def _any_run(self, x: dict, names: dict) -> dict:
        """Ostatnie uruchomienie albo puste: tu kroki robione osobno trzymają okno i wyniki."""
        return self.runs.setdefault(x["id"], {
            "macro": x["id"], "status": "done", "at": None, "in": None, "frames": {}, "steps": {}, "log": [],
            "values": names, "ask": None, "error": None, "started": time.time()})

    def window_at(self, ref: str, after=None, inside=None, branch: str = "steps") -> dict | None:
        """Okno, w którym makro pracuje w tym miejscu, według ostatniego klocka „Okno” przed nim."""
        from modules import _desk as desk
        with self.lock:
            x = self._macro(ref)
            trial = copy.deepcopy(x)
            steps, i, _ = self._place(trial, after, None, inside, branch)
            here = {"id": "", "block": "", "args": {}}
            steps.insert(i, here)
            name = None
            for s, _ in m.walk(trial["steps"]):
                if s is here:
                    break
                if s["block"] == "window":
                    name = s["args"]["name"]
            if name is None:
                return None
            name = m.fill(name, {p["name"]: p["value"] for p in x["params"]} | (self.runs.get(x["id"]) or {}).get("values", {}))
        found = desk.find_window(name)
        if found is None:
            raise MacroError(f"there is no window {desk.window_name(name)!r}; open windows: {'; '.join(w['title'] for w in desk.windows())}")
        return {"name": desk.window_name(name), "id": found["id"], "title": found["title"], "app": found["app"]}

    def use_window(self, ref: str, window: dict) -> None:
        """Kolejne kroki robione osobno pracują w tym oknie, jakby makro samo do niego doszło."""
        with self.lock:
            x = self._macro(ref)
            run = self._any_run(x, {p["name"]: p["value"] for p in x["params"]})
            if run.get("shared", {}).get("window", {}).get("id") != window["id"]:
                run["shared"] = {"window": window}
                self._save_run(run)

    def record_here(self, ref: str, back: str = "", **place) -> str | None:
        """Początek nagrywania w środku makra: zrzut okna z wcześniejszego kroku. None: nie ma takiego kroku."""
        from modules import _desk as desk
        window = self.window_at(ref, **place)
        if window is None:
            return None
        self.use_window(ref, window)
        desk.activate(window["id"])
        time.sleep(0.6)
        shot = desk.take(str(self.folder), {"window": window})
        if back:
            self.back_to(back)
        return shot

    def look(self, ref: str, step=None, back: str = "") -> str:
        """Świeży zrzut do wskazania elementu: okno, w którym pracuje ten krok, albo cały pulpit."""
        from modules import _desk as desk
        with self.lock:
            x = self._macro(ref)
            every = [s for s, _ in m.walk(x["steps"])]
            sid = m.step_id(x, step) if step not in (None, "") else None
            before = every[:[s["id"] for s in every].index(sid)] if sid else every
            name = next((s["args"]["name"] for s in reversed(before) if s["block"] == "window"), None)
            names = {p["name"]: p["value"] for p in x["params"]} | (self.runs.get(x["id"]) or {}).get("values", {})
        shared = {}
        if name:
            name = m.fill(name, names)
            found = desk.find_window(name)
            name = desk.window_name(name)
            if found is None:
                raise MacroError(f"there is no window {name!r}; open windows: {'; '.join(w['title'] for w in desk.windows())}")
            shared["window"] = {"name": name, "id": found["id"], "title": found["title"], "app": found["app"]}
            desk.activate(found["id"])
            time.sleep(0.6)
        shot = desk.take(str(self.folder), shared)
        if back:
            self.back_to(back)
        return shot

    def back_to(self, title: str) -> None:
        """Wysuwa z powrotem okno makr, żeby dało się klikać dalej na podglądzie."""
        from modules import _desk as desk
        try:
            if found := next((w for w in desk.windows() if title.casefold() in w["title"].casefold()), None):
                desk.activate(found["id"])
        except ValueError:
            pass

    def _shown_image(self, shot: str | None) -> str | None:
        """Zrzut z numerami elementów, taki jak go widzi model."""
        if not shot:
            return None
        from modules._desk import marked
        try:
            return str(marked(str(self.folder), shot))
        except ValueError:
            return None

    def try_step(self, ref: str, step) -> dict:
        """Próba jednego kroku na pierwszym elemencie, bez zapisu i bez uruchamiania makra.
        Wcześniejsze kroki, które tylko czytają, wykonuje po drodze; wyniki pozostałych
        bierze z ostatniego uruchomienia."""
        with self.lock:
            x = copy.deepcopy(self._macro(ref))
            sid = m.step_id(x, step)
            if is_graph(x):
                raise MacroError("trying one block works in list macros only; run the graph")
            if not self.blocks[m.find(x, sid)["block"]].can_try:
                raise MacroError("this block can't be tried on its own; run the macro")
            last = self.runs.get(x["id"]) or {"values": {}}
            names = {**last["values"], **{p["name"]: p["value"] for p in x["params"]}}

        def do(s: dict) -> tuple[Any, Context]:
            block, ctx = self.blocks[s["block"]], Context(settings=self.settings())
            return _plain(block.run(ctx, **self._arguments(block, s, names))), ctx

        for target in [*reversed(m.ancestors(x, sid)), sid]:
            steps, i, _ = m.locate(x["steps"], target)
            for before in steps[:i]:
                block = self.blocks.get(before["block"])
                if before.get("save_as") and block and (block.can_try or block.name == "set"):
                    names[before["save_as"]] = do(before)[0]
            if target == sid:
                break
            loop = m.find(x, target)
            if loop["block"] == "each":
                items = self._arguments(self.blocks["each"], loop, names)["list"]
                if not items:
                    raise MacroError("the list is empty, so there is nothing to try")
                names["item"] = items[0]
            if loop["block"] in ("each", "repeat"):
                names["i"] = 1
        output, ctx = do(m.find(x, sid))
        return {"output": _short(output, 3000), "view": ctx.window_text}

    # --- wykonanie --------------------------------------------------------

    def _launch(self, x: dict, run: dict, path: list[dict] = ()) -> None:
        """path: miejsca w środku, które właśnie dostały odpowiedź, patrz engine/inner.py."""
        self.answered.pop(x["id"], None)
        for r in (run, *path):
            r.update(status="running", ask=None, error=None)
        self.stopping.discard(x["id"])
        self._save_run(run)
        thread = threading.Thread(target=self._work, args=(x["id"], run), name=f"macro-{x['id']}", daemon=True)
        self.threads[x["id"]] = thread
        thread.start()

    def _names(self, x: dict, run: dict, sid: str) -> dict:
        names = dict(run["values"])
        for parent in reversed(m.ancestors(x, sid)):
            frame = run["frames"].get(parent, {})
            if "i" in frame:
                names["i"] = frame["i"]
            if "items" in frame:
                names["item"] = frame["items"][frame["i"] - 1]
        return names

    def _arguments(self, block: Block, step: dict, names: dict) -> dict:
        args = {n: f.default for n, f in block.fields.items() if not f.required}
        bind = {"sql": m.bind_sql, "bash": m.bind_bash, "python": m.bind_python}
        args.update({n: bind.get(block.fields[n].type, m.fill)(v, names) for n, v in step["args"].items()})
        return {n: m.convert(n, block.fields[n], v) for n, v in args.items()}

    def _advance(self, x: dict, run: dict) -> None:
        """Za krokiem run['at']: następny na tej samej liście albo koniec listy."""
        if is_graph(x):
            return self._follow(x, run, run["at"])
        steps, i, parent = m.locate(x["steps"], run["at"])
        run["in"] = list(parent) if parent else None
        run["at"] = steps[i + 1]["id"] if i + 1 < len(steps) else None

    def _enter(self, x: dict, run: dict, step: dict, branch: str) -> None:
        """Pierwszy krok wnętrza; stany z poprzedniego obrotu znikają."""
        for s, _ in m.walk(step.get("steps", []) + step.get("else", [])):
            run["steps"].pop(s["id"], None)
            run["frames"].pop(s["id"], None)
        run["in"] = [step["id"], branch]
        run["at"] = step[branch][0]["id"] if step[branch] else None

    def _leave(self, x: dict, run: dict, step: dict) -> None:
        run["frames"].pop(step["id"], None)
        run["steps"][step["id"]] = {"state": "done"}
        run["at"] = step["id"]
        self._advance(x, run)

    def _end_of_branch(self, x: dict, run: dict) -> None:
        """Skończyło się wnętrze pętli albo warunku."""
        step = m.find(x, run["in"][0])
        frame = run["frames"].get(step["id"], {})
        if step["block"] in ("repeat", "each"):
            if step["block"] == "repeat":   # liczbę obrotów można zmienić w trakcie
                frame["n"] = self._rounds(x, run, step)
            if frame["i"] < frame["n"] and step["steps"]:
                frame["i"] += 1
                return self._enter(x, run, step, "steps")
        self._leave(x, run, step)

    def _rounds(self, x: dict, run: dict, step: dict) -> int:
        times = self._inputs(x, run, step)["times"]
        if not 0 <= times <= MAX_ROUNDS:
            raise MacroError(f"times must be between 0 and {MAX_ROUNDS}, got {times}")
        return int(times)

    def _logic(self, x: dict, run: dict, step: dict) -> str | None:
        """Klocki, które zmieniają kolejność. Zwraca 'waiting', gdy trzeba czekać na odpowiedź, a 'inside', gdy praca toczy się w środku klocka."""
        kind, sid = step["block"], step["id"]
        args = self._inputs(x, run, step)
        if kind == "start":
            output = self.starts.values(args, run.get("event"))
            run["steps"][sid] = {"state": "done", "output": output}
            if step.get("save_as"):
                run["values"][step["save_as"]] = output
            self._advance(x, run)
            return None
        if is_graph(x) and kind not in ("ask", "note", "message"):
            return self._graph_logic(x, run, step, args)
        if kind in ("repeat", "each"):
            frame = {"i": 1, "n": self._rounds(x, run, step)} if kind == "repeat" else \
                    {"i": 1, "n": len(args["list"]), "items": args["list"]}
            if frame["n"] == 0 or not step["steps"]:
                self._leave(x, run, step)
            else:
                run["frames"][sid] = frame
                run["steps"][sid] = {"state": "inside"}
                self._enter(x, run, step, "steps")
        elif kind == "if":
            true = compare(args["left"], args["is"], args["right"])
            run["frames"][sid] = {}
            run["steps"][sid] = {"state": "inside"}
            self._enter(x, run, step, "steps" if true else "else")
            for s, _ in m.walk(step["else" if true else "steps"]):
                run["steps"][s["id"]] = {"state": "skipped"}
        elif kind == "break":
            loop = next((a for a in m.ancestors(x, sid) if m.find(x, a)["block"] in ("repeat", "each")), None)
            if loop is None:
                raise MacroError("break works only inside repeat or each")
            for a in m.ancestors(x, sid):
                if a == loop:
                    break
                run["steps"][a] = {"state": "done"}
                run["frames"].pop(a, None)
            run["steps"][sid] = {"state": "done"}
            self._leave(x, run, m.find(x, loop))
        elif kind == "message":
            if is_graph(x):
                self._came_back(x, run, sid)
            run["steps"][sid] = {"state": "waiting"}
            run["ask"] = {"step": sid, "question": plain(str(args["text"])), "who": "user", "answer": "ok", "buttons": [args["button"] or "OK"], "popup": args["popup"],
                          "allows": args["allows"]}
            return "waiting"
        elif kind == "ask":
            options = list(dict.fromkeys(str(o).strip() for o in args["options"] if str(o).strip())) if args["answer"] == "one_of" else []
            if args["answer"] == "one_of" and not options:
                raise MacroError("this question has no possible answers; fill in options")
            mine = args["who"] == "user"
            asked = [{"id": "result", "question": args["question"], "answer": args["answer"], "options": options},
                     *({"id": f"result.{r['name']}", "name": r["name"], "question": r["value"] or r["name"], "answer": r.get("answer", "text"), "options": []} for r in args.get("rows", []))]
            if not mine and any(q["answer"] == "password" for q in asked):
                raise MacroError("a password question is only for the user; set who to user")
            if args["remember"] and not is_graph(x):
                raise MacroError("remember works only in a graph")
            back = is_graph(x) and self._came_back(x, run, sid)
            known, fields = {}, []
            for q in asked:
                kept = graph.remembers(x, step, q["id"]) if is_graph(x) else None
                before = run["values"].get(kept) if kept else run.get("outs", {}).get(sid, {}).get(q["id"])
                if kept:
                    graph.variable(x, kept)
                    if not back and (value := self._known_answer(run, kept, q)) is not None:
                        known[q["id"]] = value
                        continue
                fields.append({"question": plain(str(q["question"])), "answer": q["answer"], **{k: q[k] for k in ("id", "name") if k in q},
                               **({"buttons": buttons} if (buttons := _buttons(q)) else {}),
                               **({"was": before} if back and before not in (None, "", []) and not has_mark(before) else {}),
                               **({"session": True} if kept and graph.variable(x, kept)["keep"] == "session" else {})})
            if not fields:
                self._answered(x, run, step, known)
                return None
            run["steps"][sid] = {"state": "waiting"}
            run["ask"] = {"step": sid, "who": args["who"], "popup": args["popup"] and mine, "allows": args["allows"] and mine,
                          **(self._what_happened(run, back) if is_graph(x) else {})}
            if len(asked) == 1:
                run["ask"].update({k: v for k, v in fields[0].items() if k != "id"})
            else:
                run["ask"].update(question="\n".join(f["question"] for f in fields), answer="fields", fields=fields, known=known)
            return "waiting"
        elif kind == "note":
            rounds = [run["frames"][a] for a in m.ancestors(x, sid) if "i" in run["frames"].get(a, {})]
            if rounds and rounds[0]["i"] % max(1, int(args["every"])):
                run["steps"][sid] = {"state": "skipped"}
                self._advance(x, run)
                return None
            run["steps"][sid] = {"state": "waiting"}
            run["ask"] = {"step": sid, "question": str(args["note"]), "who": "model", "note": True,
                          "rounds": [f"{f['i']} of {f['n']}" for f in reversed(rounds)]}
            return "waiting"
        return None

    def _known_answer(self, run: dict, kept: str, q: dict) -> Any:
        """Odpowiedź, która już jest w Pamięci i nadal pasuje do pytania. None: trzeba zapytać."""
        value = run["values"].get(kept)
        if value in (None, "", []) or (q["answer"] == "password") != has_mark(value) or not self.secrets.knows(value):
            return None
        try:
            return check_answer({"answer": q["answer"], "buttons": _buttons(q)}, value)
        except MacroError:              # np. plik zniknął albo lista odpowiedzi jest już inna
            return None

    def wait(self, ref: str, seconds: float, asked: bool = False) -> dict:
        """Czeka, aż makro przestanie działać (asked: i aż człowiek odpowie na prośbę o zgodę), najwyżej seconds."""
        end = time.monotonic() + seconds
        while True:
            with self.lock:
                x = self._macro(ref)
                if not (self._running(x) or asked and x["id"] in self.requests) or time.monotonic() >= end:
                    return x
            time.sleep(0.05)

    def _finish(self, run: dict, status: str, error: str | None = None) -> None:
        run.update(status=status, error=error)
        self.stopping.discard(run["macro"])
        if status == "done":
            self._forget_passwords(run["macro"])
        self._save_run(run)

    def _end(self, run: dict, status: str, error: str | None = None, shot: str | None = None) -> None:
        """Koniec albo przerwa: razem z obrazem okna, w którym makro pracowało. Wołane bez blokady, bo zrzut trwa."""
        with self.lock:
            shared = self._path(run)[-1].get("shared", {})
        if not shot and shared.get("window"):
            from modules.screen import picture
            shot = picture(str(self.folder), shared)
        with self.lock:
            run["shot"] = shot
            self._finish(run, status, error)
            if status == "waiting":
                self._pop_up(run)
            self.starts.finished(run)

    def _pop_up(self, run: dict) -> None:
        """Pytanie także na pulpicie, bo okno makr bywa zasłonięte. Odpowiada się tam albo w oknie."""
        leaf = self._path(run)[-1]
        ask, mid = leaf["ask"], run["macro"]
        if not ask or not ask.get("popup"):
            return
        from modules import _form
        from modules._desk import OWN_TITLE
        from modules._popup import Question

        def still() -> bool:
            return self.runs.get(mid) is run and run["status"] == "waiting" and leaf["ask"] is ask

        def reply(answer: Any) -> str | None:
            with self.lock:
                if still():
                    try:
                        self.op_resume("user", mid, answer)
                    except MacroError as e:
                        said = str(e)
                        return "To musi być liczba." if "must be a number" in said else "Nie ma takiego pliku ani folderu. Podaj pełną ścieżkę." if "no file or folder" in said else said
            return None
        text = ask["question"] + ("\nOdpowiedź to też zgoda na mysz i klawiaturę." if ask.get("allows") else "")
        if ask.get("after"):
            text = f"{ask['after']}\n{text}"
        form = None
        if (kind := ask.get("answer")) in ("password", "path", "fields"):       # pole w powiadomieniu jest jedno, pokazuje litery i zostaje w historii
            if _form.available():
                many, name = ask.get("fields"), self.macros[mid]["name"]
                note = "\n".join(t for t in (ask.get("after"), "Odpowiedź to też zgoda na mysz i klawiaturę." if ask.get("allows") else "") if t)

                def form(token: str) -> None:
                    _form.ask(f"{OWN_TITLE}: {name}", note, many or [{"id": "result", **{k: ask[k] for k in ("question", "answer", "was") if k in ask}}],
                              lambda said: reply(said if many else said["result"]), still, token)
            elif kind != "path":
                text += "\nWpisz hasło w oknie makr." if kind == "password" else "\nOdpowiedz w oknie makr."
        Question(self.macros[mid]["name"], text, ask.get("buttons", []), reply, still, form, typed=kind not in ("password", "fields")).start()

    def _work(self, mid: str, run: dict) -> None:
        """Wątek jednego uruchomienia."""
        ending = self._unclear_window(run) or self._go(mid, run, lambda: False)
        self._drop_mouse(mid, self._token(run))
        self._end(run, *ending)

    def _unclear_window(self, run: dict) -> tuple | None:
        """Zanim makro czegokolwiek dotknie, pyta o okna, do których już teraz pasuje kilka. Raz na uruchomienie."""
        if run.get("windows_known"):
            return None
        from modules import _desk as desk
        with self.lock:
            x = copy.deepcopy(self.macros[run["macro"]])
            names = dict(run["values"])
        for step, _ in m.walk(x["steps"]):
            if step["block"] != "window" or step["args"].get("several", "ask") != "ask" \
                    or not is_graph(x) and any(m.find(x, p)["block"] == "if" for p in m.ancestors(x, step["id"])):
                continue
            try:
                desk.find_window(m.fill(step["args"]["name"], names))
            except NeedsWindow as many:
                with self.lock:
                    run["steps"][step["id"]] = {"state": "waiting"}
                    run["ask"] = {"none": False, "early": True, "step": step["id"], "question": str(many), "who": "user", "window": many.name, "windows": many.windows}
                return ("waiting",)
            except Exception:                   # nazwa z późniejszego kroku albo brak pulpitu: wyjdzie w swoim miejscu
                pass
        run["windows_known"] = True
        return None

    def _go(self, mid: str, run: dict, halted: Callable[[], bool]) -> tuple:
        """Krok po kroku aż do końca albo przerwy. mid to makro z wierzchu: jego dotyczy zatrzymanie."""
        while (ending := self._next(mid, run, halted)) is None:
            pass
        return ending

    def _next(self, mid: str, run: dict, halted: Callable[[], bool]) -> tuple | None:
        """Jeden krok. Zwraca (stan, błąd, zrzut), gdy makro ma stanąć."""
        with self.lock:
            x = self.macros[run["macro"]]
            if mid in self.stopping or halted():
                return ("stopped",)
            if run["at"] is None and run["in"] is None:
                return ("done",)
            sid = run["at"] or run["in"][0]
            step = m.find(x, sid)
            block = self.blocks.get(step["block"])
            inside, turn = bool(self._below(run)), True
            try:
                if inside:
                    pass
                elif run["at"] is None:
                    self._end_of_branch(x, run)
                    self._touch()
                    return None
                elif block is None:
                    raise MacroError(f"block {step['block']} is not installed any more")
                elif block.run is None:
                    said = self._logic(x, run, step)
                    if said == "waiting":
                        return ("waiting",)
                    self._touch()
                    if said != "inside":
                        return None
                    inside = True
                else:
                    turn = block.uses != "mouse" or self.mouse[:1] == [self._token(run)]
                    args = self._inputs(x, run, step) if turn else {}
            except Exception as e:
                if is_graph(x) and self._error_way(x, run, sid, _message(e)):
                    return None
                run["steps"][sid] = {"state": "failed", "error": _message(e)}
                return "failed", _message(e)
            if not inside:
                state = {"state": "running", "progress": ""}
                run["steps"][sid] = state
            self._save_run(run)
        if inside:
            return self._inner(mid, run, sid, halted)
        if not turn:        # ustawienia czytamy dopiero, gdy przyjdzie kolej, bo Pamięć mogła się zmienić
            if self._wait_for_mouse(mid, run, state, halted):
                return None
            with self.lock:
                run["steps"].pop(sid, None)
            return ("stopped",)

        def progress(text: str, state=state) -> None:
            state["progress"] = self.secrets.hide(str(text))[:200]
            self._touch()

        ctx = Context(lambda: mid in self.stopping, progress, (*run.get("consents", ()), *self._approved(x["id"]), *self.ahead.allowed(mid, self.runs.get(mid))),
                      run.setdefault("memory", {}).setdefault(sid, {}), self._journal(x["name"]), self.settings(),
                  copy.deepcopy(run.get("shared", {})), mid, stop=lambda: self.stopping.add(mid), reveal=self.secrets.reveal, within=x["id"], steps=lambda: self._steps_of(x["id"]))
        started = time.monotonic()
        output, error, stopped, consent, lost, many = None, None, False, None, None, None
        try:
            if block.uses != "mouse" and block.module not in ("logic", "graph", "talk"):
                ctx.settle()                    # np. szuka pliku, który program dopiero zapisuje po kliknięciu
            _no_password(block, args)
            output = self.secrets.hide(_plain(block.run(ctx, **args)))
        except Stopped:
            stopped = True
        except NeedsConsent as e:
            consent = e
        except NeedsSpot as e:
            lost = e
        except NeedsWindow as e:
            many = e
        except Exception as e:
            error = self.secrets.hide(_message(e))
            if isinstance(e, Failed):
                output = self.secrets.hide(_plain(e.output))
        with self.lock:
            x = self.macros[run["macro"]]
            ctx.window_text = self.secrets.hide(ctx.window_text)
            result = {"state": "failed" if error else "done", "seconds": round(time.monotonic() - started, 1)}
            if ctx.image:
                result["image"] = run["image"] = ctx.image
            run["shared"] = ctx.shared
            if ctx.shot:
                result["shot"] = ctx.shot
            if ctx.window_text:
                result["view"] = ctx.window_text
            if stopped:
                run["steps"].pop(sid, None)
                return ("stopped",)
            if consent:
                run["steps"][sid] = {"state": "waiting"}
                run["ask"] = {"step": sid, "question": str(consent), "who": "user",
                              "consent": consent.what, "subject": consent.subject,
                              "key": consent.key, "plan": consent.plan, "lasting": consent.lasting}
                return ("waiting",)
            # komu poprowadzono drogę dla błędów, tego nie pytamy o brakujący element ani okno
            if (lost and step["args"].get(lost.field) or many and str(many).startswith("there is no")) and self._takes_error(x, run, sid):
                if lost:
                    result["shot"] = lost.shot
                self._error_way(x, run, sid, _message(lost or many), result)
                return None
            if lost:
                run["steps"][sid] = {"state": "waiting"}
                run["ask"] = {"step": sid, "question": str(lost), "who": "user", "spot": lost.field, "shot": lost.shot}
                return "waiting", None, lost.shot
            if many:
                run["steps"][sid] = {"state": "waiting"}
                run["ask"] = {"none": str(many).startswith("there is no"), "step": sid, "question": str(many), "who": "user", "window": many.name, "windows": many.windows}
                return ("waiting",)
            if error:
                if output is not None:
                    result["output"] = output
                run["steps"][sid] = {**result, "error": error}
                if is_graph(x) and self._error_way(x, run, sid, error, result):
                    return None
                return "failed", error, ctx.shot
            if output is not None:
                result["output"] = output
            run["steps"][sid] = result
            run["memory"].pop(sid, None)
            if step.get("save_as"):
                run["values"][step["save_as"]] = output
            if step["block"] == "log":
                run["log"].append({"at": time.time(), "text": output})
                del run["log"][:-LOG_LINES]
            if is_graph(x):
                self._leave_block(x, run, step, output, way=ctx.way)
            else:
                self._advance(x, run)
            self._save_run(run)
        return None


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


def compare(left: Any, how: str, right: Any) -> bool:
    if how in ("empty", "not_empty"):
        blank = left is None or left == [] or left == {} or str(left).strip() == ""
        return blank == (how == "empty")
    if how in ("contains", "not_contains"):
        inside = any(_same(v, right) for v in left) if isinstance(left, list) else \
            str(right).casefold() in _as_text(left).casefold()
        return inside == (how == "contains")
    if how in ("equals", "not_equals"):
        return _same(left, right) == (how == "equals")
    a, b = _number(left), _number(right)
    if a is None or b is None:
        raise MacroError(f"{how} compares numbers, got {str(left)[:40]!r} and {str(right)[:40]!r}")
    return a > b if how == "greater" else a < b


def _buttons(q: dict) -> list[str]:
    return ["Tak", "Nie"] if q["answer"] == "yes_no" else q["options"]


def check_answer(ask: dict, answer: Any) -> Any:
    """Odpowiedź w postaci, o którą prosił klocek: yes albo no, liczba, pozycja z listy."""
    kind = ask.get("answer", "text")
    if kind == "yes_no":
        if (said := _WORDS.get(str(answer).strip().casefold())) is None:
            raise MacroError("answer yes or no")
        return said
    if kind == "number":
        if (value := _number(answer)) is None or not math.isfinite(value):
            raise MacroError(f"the answer must be a number, got {str(answer)[:60]!r}")
        return int(value) if value.is_integer() else value
    if kind == "one_of":
        chosen = next((b for b in ask["buttons"] if b.casefold() == str(answer).strip().casefold()), None)
        if chosen is None:
            raise MacroError(f"answer with one of: {', '.join(ask['buttons'])}")
        return chosen
    if kind == "path":
        path = Path(str(answer).strip().removeprefix("file://")).expanduser()
        if not path.is_absolute() or not path.exists():
            raise MacroError(f"there is no file or folder {str(answer)[:200]!r}; give a full path")
        return str(path)
    return str(answer) if kind == "password" else answer


def _no_password(block: Block, args: dict) -> None:
    """Hasło trafia tylko do pól, które umieją je przyjąć: do pliku, bazy albo modelu nie poszłoby nawet zasłonięte."""
    if block.module in ("logic", "graph", "talk"):
        return
    for name, value in args.items():
        if LOST in marks(value):
            raise MacroError(GONE)
        if name in block.fields and not block.fields[name].secret and has_mark(value):
            raise MacroError(f"{name} can't take a password; a password goes only to a paste or bash block")


def _number(value: Any) -> float | None:
    try:
        return float(str(value).strip().replace(",", "."))
    except ValueError:
        return None


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


_WORDS = {"yes": "yes", "tak": "yes", "true": "yes", "no": "no", "nie": "no", "false": "no"}


def _same(a: Any, b: Any) -> bool:
    """Bez względu na wielkość liter; tak, yes i true znaczą to samo."""
    p, q = (_WORDS.get(_as_text(v).strip().casefold()) for v in (a, b))
    if p and q:
        return p == q
    x, y = _number(a), _number(b)
    return x == y if x is not None and y is not None else _as_text(a).strip().casefold() == _as_text(b).strip().casefold()


def _plain(value: Any) -> Any:
    """Wynik klocka musi dać się zapisać jako JSON."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _message(e: Exception) -> str:
    return str(e) or type(e).__name__


def _short(value: Any, limit: int = 600) -> Any:
    text = _as_text(value)
    if len(text) <= limit:
        return value
    if isinstance(value, list):
        return f"{len(value)} items: {text[:limit]}…"
    return f"{text[:limit]}… (the beginning only; {len(text)} characters, {text.count(chr(10)) + 1} lines in total)"
