"""
engine/graph_run.py — wykonanie i edycja grafu: część silnika z engine/core.py.

Uruchomienie grafu trzyma dodatkowo:
    outs     {klocek: {kropka: wartość}}  wyniki z ostatniego razu
    taken    [linia]                      którędy szło makro (w tym obrocie)
    history  {zmienna: [[obrót, wartość]]}
    result   to, co oddał klocek „Wynik”
    fault    ostatni błąd, który poszedł dalej zamiast zatrzymać makro
    caught   [klocek „Gdy błąd”]          które już złapały błąd; każdy łapie raz na uruchomienie albo obrót
Zgody, zatrzymywanie, wskazywanie elementów i wznawianie są wspólne ze zwykłymi makrami.
"""

import copy
import itertools
import json
from typing import Any

from engine import graph, macros as m, pycode
from engine.blocks import Block, Context
from engine.macros import MacroError
from engine.polish import polish
from engine.preview import Previews, rounds_at
from engine.ports import FRAMES, bank, exits, is_graph, main_exit, ports

HISTORY = 100


class GraphRun(Previews):
    # --- widok --------------------------------------------------------------

    def _graph_view(self, x: dict) -> dict:
        """Kropki liczy silnik, więc okno nie musi znać reguł."""
        if not is_graph(x):
            return {}
        run = self.runs.get(x["id"]) or {}
        return {"wires": x["wires"], "memory": x["memory"], "groups": x.get("groups", []),
                "remembers": {s["id"]: found for s, _ in m.walk(x["steps"]) if (found := {d: name for d in graph.dots(s) if (name := graph.remembers(x, s, d))})},
                "ports": {s["id"]: [p.view() for p in ports(x, self.blocks[s["block"]], s)] for s, _ in m.walk(x["steps"]) if s["block"] in self.blocks},
                "taken": run.get("taken", []), "history": run.get("history", {}), "result": run.get("result"), "seen": self._seen_view(x)}

    # --- wejścia klocka -------------------------------------------------------

    def _inputs(self, x: dict, run: dict, step: dict) -> dict:
        """Ustawienia klocka tuż przed pracą: wpisane, z Pamięci po nazwie albo z linii."""
        block, sid = self.blocks[step["block"]], step["id"]
        names = self._names(x, run, sid)
        if not is_graph(x):
            return self._arguments(block, step, names)
        given: dict[str, Any] = {}
        for w in x["wires"]:
            if w["to"][0] != sid or not w.get("type"):
                continue
            kind, name = w["to"][1].split(".", 1)
            if kind == "name":
                names[name] = self._value(x, run, w["from"])
            else:
                try:
                    given[kind, name] = self._value(x, run, w["from"])
                except MacroError:
                    if kind != "row":       # „Wynik” oddaje puste, gdy makro szło inną drogą
                        raise
                    given[kind, name] = ""
        fields = {n: v for (kind, n), v in given.items() if kind == "field"}
        typed = {n: v for n, v in step["args"].items() if n not in fields}
        if block.name == "macro":           # jeszcze pusta zmienna: niech zostanie wartość początkowa parametru
            typed["values"] = {n: v for n, v in (typed.get("values") or {}).items()
                               if m.whole_ref(v) in names or m.whole_ref(v) not in {k["name"] for k in x["memory"]}}
        args = self._arguments(block, {**step, "args": typed}, names)
        args.update({n: m.convert(n, block.fields[n], _fit(block.fields[n], v)) for n, v in fields.items()})
        if empty := [n for n, f in block.fields.items() if f.required and n not in args]:
            raise MacroError(f"{', '.join(empty)} is empty")
        if block.name == "macro":
            args["values"] = {**args["values"], **{n: v for (kind, n), v in given.items() if kind == "arg"}}
        if block.own_rows == "changes":
            args["rows"] = [{**r, "value": given.get(("row", r["name"]), m.fill(r.get("value", ""), names))} for r in step.get("rows", [])]
        if block.own_rows == "questions":
            args["rows"] = [{**r, "value": m.fill(r.get("value", ""), names)} for r in step.get("rows", [])]
        if block.own_rows == "values":
            args["rows"] = {r["name"]: given.get(("row", r["name"]), m.fill(r.get("value"), names)) for r in step.get("rows", [])}
        return args

    def _value(self, x: dict, run: dict, start: list) -> Any:
        """Wartość na początku linii danych."""
        sid, name = start
        step = m.find(x, sid)
        block = self.blocks[step["block"]]
        if block.name == "memory":
            name = name.removeprefix("var.")
            if name not in run["values"]:
                raise MacroError(f"{name} in memory is still empty")
            return run["values"][name]
        outs = _outs(block, _run_pure(block, self._inputs(x, run, step))) if block.pure else run["outs"].get(sid, {})
        if name not in outs:
            raise MacroError(f"step {m.number_of(x, sid)} ({block.name}) has not given its result yet")
        return outs[name]

    # --- Pamięć ---------------------------------------------------------------

    def _memory_at_start(self, x: dict) -> dict:
        last = (self.runs.get(x["id"]) or {}).get("values", {})
        out = {}
        for v in x.get("memory", []):
            held = self.session.get(x["id"], {}) if v["keep"] == "session" else last if v["keep"] else {}
            if v["name"] in held and self.secrets.knows(held[v["name"]]):       # hasła, którego już nie ma, nie udajemy
                out[v["name"]] = held[v["name"]]
            elif "value" in v:
                out[v["name"]] = v["value"] if isinstance(v["value"], list) or not v["type"].endswith("[]") else [v["value"]]
            elif v["type"].endswith("[]"):
                out[v["name"]] = []
        return copy.deepcopy(out)

    def _store(self, x: dict, run: dict, sid: str, name: str, value: Any, how: str | None = None) -> None:
        variable = graph.variable(x, name)
        how = how or variable["mode"]
        now = run["values"].get(name)
        if how == "add":
            a, b = (m.convert(name, self.blocks["wait"].fields["seconds"], v) for v in (now if now not in (None, "") else 0, value))
            value = a + b
        elif how == "append":
            value = [*(now if isinstance(now, list) else [] if now in (None, "") else [now]), *(value if isinstance(value, list) else [value])]
        elif how == "clear":
            value = [] if variable["type"].endswith("[]") else ""
        elif variable["type"].endswith("[]") and not isinstance(value, list):
            value = [value]
        run["values"][name] = value
        self._keep_for_session(x, name, copy.deepcopy(value))
        rounds = rounds_at(x, run, sid)
        shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        run["history"].setdefault(name, []).append([rounds, shown[:200]])
        del run["history"][name][:-HISTORY]
        self._preview(x, run, sid, names={name})

    def _give(self, x: dict, run: dict, sid: str, outs: dict) -> None:
        """Klocek skończył: jego wyniki są gotowe, a linie do Pamięci zapisują właśnie teraz."""
        run["outs"][sid] = outs
        for w in x["wires"]:
            if w["from"][0] == sid and w["to"][1].startswith("var.") and w["from"][1] in outs:
                self._store(x, run, sid, w["to"][1].removeprefix("var."), copy.deepcopy(outs[w["from"][1]]))
        self._preview(x, run, sid, outs)

    # --- chodzenie po liniach -------------------------------------------------

    def _begin(self, x: dict, run: dict) -> None:
        starts = [s["id"] for s in x["steps"] if s["block"] == "input"]
        if len(starts) != 1:
            raise MacroError("a graph needs exactly one input block")
        if crossed := graph.crossing(x, self.blocks, x["wires"]):
            raise MacroError(crossed[1])
        run.update(outs={}, taken=[], history={}, result=None, fault=None, caught=[])
        for s in x["steps"]:
            if s["block"] == "start":
                output = self.starts.values(self._inputs(x, run, s), run.get("event"))
                run["steps"][s["id"]] = {"state": "done", "output": output}
                self._give(x, run, s["id"], _outs(self.blocks["start"], output))
        run["steps"][starts[0]] = {"state": "done"}
        self._give(x, run, starts[0], {f"param.{p['name']}": run["values"][p["name"]] for p in x["params"]})
        self._preview(x, run, starts[0], names=set(run["values"]), first=True)
        self._follow(x, run, starts[0], "start")

    def _follow(self, x: dict, run: dict, sid: str, way: str | None = None) -> None:
        """Ustawia run['at'] na klocek za tym wyjściem. Wyjście bez linii kończy obrót pętli albo całe makro."""
        way = way or main_exit(exits(self.blocks[m.find(x, sid)["block"]], m.find(x, sid))).id
        while True:
            loop = sid if way == "each" else next(iter(m.ancestors(x, sid)), None)
            wire = next((w for w in x["wires"] if w["from"] == [sid, way]), None)
            if wire:
                run["taken"][:] = [t for t in run["taken"] if t != wire["id"]] + [wire["id"]]
                if wire["to"][1] == "enter":
                    run["at"] = wire["to"][0]
                    return
            elif loop is None or "way" in run and loop == run["scope"]:     # droga klocka „Naraz” kończy się tutaj
                run["at"] = None
                return
            frame, step = run["frames"][loop], m.find(x, loop)
            broken = bool(wire) and wire["to"][1] == "break"
            if step["block"] == "repeat" and not broken:
                try:                    # liczbę obrotów można zmienić w trakcie
                    frame["n"] = self._rounds(x, run, step)
                except (MacroError, ValueError):
                    pass
            if not broken and frame["i"] < frame["n"]:
                frame["i"] += 1
                self._round(x, run, step)
                sid, way = loop, "each"
                continue
            run["frames"].pop(loop)
            run["steps"][loop] = {"state": "done"}
            sid, way = loop, "broken" if broken else "done"

    def _round(self, x: dict, run: dict, loop: dict) -> None:
        """Nowy obrót: stany i wyniki z poprzedniego znikają, Pamięć zostaje."""
        inside = {s["id"] for s, _ in m.walk(loop["steps"])}
        for sid in inside:
            for part in ("steps", "frames", "outs"):
                run[part].pop(sid, None)
        for part in ("caught", "asked"):
            run[part] = [c for c in run.get(part, []) if c not in inside]
        gone = {w["id"] for w in x["wires"] if w["from"][0] in inside or w["from"] == [loop["id"], "each"]}
        run["taken"][:] = [t for t in run["taken"] if t not in gone]
        frame = run["frames"][loop["id"]]
        self._give(x, run, loop["id"], {"i": frame["i"], **({"item": frame["items"][frame["i"] - 1]} if "items" in frame else {})})

    def _graph_logic(self, x: dict, run: dict, step: dict, args: dict) -> str | None:
        """Klocki, które wybierają drogę. 'waiting', gdy trzeba czekać na odpowiedź, 'inside', gdy praca toczy się w środku."""
        from engine.core import _same, compare
        kind, sid = step["block"], step["id"]
        if kind in FRAMES:
            frame = {"i": 1, "n": self._rounds(x, run, step)} if kind == "repeat" else {"i": 1, "n": len(args["list"]), "items": args["list"]}
            if frame["n"] == 0 or not any(w["from"] == [sid, "each"] for w in x["wires"]):
                way = "done"
            else:
                run["frames"][sid] = frame
                run["steps"][sid] = {"state": "inside"}
                self._round(x, run, step)
                self._follow(x, run, sid, "each")
                return None
        elif kind == "together":
            self._split(x, run, step)
            return "inside"
        elif kind == "macro":
            self._enter_macro(run, step, args)
            return "inside"
        elif kind == "if":
            way = "yes" if compare(args["left"], args["is"], args["right"]) else "no"
        elif kind == "switch":
            way = next((f"case.{r['name']}" for r in step.get("rows", []) if _same(args["value"], r["name"])), "other")
        elif kind == "change":
            self._store(x, run, sid, args["name"], args["value"], args["how"])
            for r in args["rows"]:
                self._store(x, run, sid, r["name"], r["value"], r.get("how", "set"))
            way = None
        elif kind == "on_error":
            fault = run.get("fault") or {"message": "", "text": "", "block": "", "number": 0}
            run["steps"][sid] = {"state": "done", "output": fault["message"]}
            self._give(x, run, sid, {"result": fault["message"], **{f"result.{k}": fault[k] for k in ("text", "block", "number")}})
            self._follow(x, run, sid, "ok")
            return None
        elif kind == "ask_way":
            if not step.get("rows"):
                raise MacroError("this question has no buttons")
            back = self._came_back(x, run, sid)
            run["steps"][sid] = {"state": "waiting"}
            run["ask"] = {"step": sid, "question": str(args["question"]), "who": "user", "buttons": [r["name"] for r in step["rows"]], **self._what_happened(run, back)}
            return "waiting"
        elif kind == "result":
            if "way" in run:
                raise MacroError("one of the parallel ways can't end the macro; put the result behind the all dot")
            run["result"] = args["rows"]
            run["steps"][sid] = {"state": "done", "output": args["rows"]}
            run.update(at=None, frames={})
            return None
        else:
            raise MacroError(f"{kind} does not work in a graph")
        run["steps"][sid] = {"state": "done", **({"way": way} if way else {})}
        self._follow(x, run, sid, way)
        return None

    def _leave_block(self, x: dict, run: dict, step: dict, output: Any, more: dict | None = None, way: str = "") -> None:
        """Klocek się udał: oddaje wynik i wychodzi tą drogą, którą ten wynik wskazuje."""
        block, sid = self.blocks[step["block"]], step["id"]
        self._give(x, run, sid, {**_outs(block, output), **(more or {})})
        ways = [p.id for p in exits(block, step) if p.id != "error"]
        output = output["answer"] if block.ways else output
        said = str(output).strip().casefold() if isinstance(output, (str, int, float)) else None
        way = way or next((w for w in ways if w.removeprefix("case.").casefold() == said), ways[0])
        if len(ways) > 1:
            run["steps"][sid]["way"] = way
        self._follow(x, run, sid, way)

    def _error_way(self, x: dict, run: dict, sid: str, error: str, result: dict | None = None) -> bool:
        """Błąd idzie swoją linią, a bez niej do klocka „Gdy błąd”. Gdy nie ma żadnego z nich, zatrzymuje makro."""
        wired = any(w["from"] == [sid, "error"] for w in x["wires"])
        catcher = None if wired else self._catcher(x, run, sid)
        if not wired and catcher is None:
            return False
        run["fault"] = self._fault(x, run, sid, error)
        run["below"].pop(sid, None)
        run["steps"][sid] = {**(result or {}), "state": "failed", "error": error, "way": "error"}
        run.get("memory", {}).pop(sid, None)
        if result and "output" in result:       # np. kod wyjścia komendy
            self._give(x, run, sid, _outs(self.blocks[m.find(x, sid)["block"]], result["output"]))
        if wired:
            self._follow(x, run, sid, "error")
        else:
            home = next(iter(m.ancestors(x, catcher)), None)
            for loop in m.ancestors(x, sid):        # pętle między błędem a klockiem „Gdy błąd” kończą się tutaj
                if loop == home:
                    break
                run["frames"].pop(loop, None)
                run["steps"][loop] = {"state": "failed", "error": error}
            run["caught"] = [*run.get("caught", []), catcher]
            run["at"] = catcher
        self._save_run(run)
        return True

    def _catcher(self, x: dict, run: dict, sid: str) -> str | None:
        """Klocek „Gdy błąd” z tej samej ramki albo z najbliższej dookoła. Droga klocka „Naraz” nie wychodzi poza siebie:
        błąd łapie dopiero makro, gdy pozostałe drogi staną."""
        around: list[str | None] = [*m.ancestors(x, sid), None]
        if "way" in run:
            around = around[:around.index(run["scope"])]
        for home in around:
            for s in m.find(x, home)["steps"] if home else x["steps"]:
                if s["block"] == "on_error" and s["args"].get("which", "all") == "all" and s["id"] not in run.get("caught", []):
                    return s["id"]
        return None

    def _takes_error(self, x: dict, run: dict, sid: str) -> bool:
        return is_graph(x) and (any(w["from"] == [sid, "error"] for w in x["wires"]) or self._catcher(x, run, sid) is not None)

    def _fault(self, x: dict, run: dict, sid: str, error: str) -> dict:
        """Co się stało i gdzie, słowami dla człowieka. Błąd z wnętrza innego makra podaje też tamten klocek."""
        names, deepest = [], None
        for place in [{"macro": run["macro"], "at": sid}, *(p for p in self._path(run)[1:])]:
            inner = self.macros[place["macro"]]
            if not place["at"] or not m.locate(inner["steps"], place["at"]):
                continue
            step = m.find(inner, place["at"])
            title = step.get("title") or (step.get("face") or {}).get("name") or (self.blocks[step["block"]].title if step["block"] in self.blocks else step["block"])
            if step["block"] != "together":
                names.append(title)
            if place["macro"] == run["macro"]:
                deepest = place["at"]
        block, number, text = " → ".join(names), m.number_of(x, deepest or sid), polish(error)
        return {"message": f"{block} (klocek {number}): {text}", "text": text, "block": block, "number": number}

    def _answered(self, x: dict, run: dict, step: dict, answer: Any) -> None:
        if step["block"] == "ask_way":
            names = [r["name"] for r in step.get("rows", [])]
            chosen = next((n for n in names if n.casefold() == str(answer).strip().casefold()), None)
            if chosen is None:
                raise MacroError(f"answer with one of: {', '.join(names)}")
            run["steps"][step["id"]] = {"state": "done", "output": chosen, "way": f"case.{chosen}"}
            return self._follow(x, run, step["id"], f"case.{chosen}")
        if step["block"] != "ask":
            run["steps"][step["id"]] = {"state": "done", "output": answer}
            return self._leave_block(x, run, step, answer)
        for dot in graph.dots(step):
            chosen = graph._chosen(step, dot)
            if chosen and chosen != graph.ASK_AGAIN:        # linia zapisze się sama
                self._store(x, run, step["id"], chosen, answer[dot], "set")
        more = {dot: v for dot, v in answer.items() if dot != "result"}
        run["steps"][step["id"]] = {"state": "done", "output": {"odpowiedź": answer["result"], **{k.removeprefix("result."): v for k, v in more.items()}} if more else answer["result"]}
        self._leave_block(x, run, step, answer["result"], more)

    def _what_happened(self, run: dict, back: bool) -> dict:
        """Przy powtórzonym pytaniu widać błąd, przez który makro do niego wróciło."""
        fault = run.get("fault") if back else None
        run["fault"] = None
        return {"after": fault["message"]} if fault else {}

    def _came_back(self, x: dict, run: dict, sid: str) -> bool:
        """Czy makro wróciło do pytania linią, np. po błędzie. Wtedy pyta na nowo, a to, co było dalej, zaczyna się od początku."""
        if sid not in run.setdefault("asked", []):
            run["asked"].append(sid)
            return False
        ahead = graph.onward(x, sid) - {sid}
        inside = {s["id"] for a in ahead for s, _ in m.walk([m.find(x, a)])}
        for gone in inside:
            run["steps"].pop(gone, None)
            run["frames"].pop(gone, None)
        lines = {w["id"] for w in x["wires"] if w["from"][0] in inside and w["to"][0] != sid}
        run["taken"][:] = [t for t in run["taken"] if t not in lines]
        run["caught"] = []                  # między błędami był człowiek, więc „Gdy błąd” może złapać następny
        return True

    # --- edycja ---------------------------------------------------------------

    def _graph_of(self, ref: str) -> dict:
        x = self._macro(ref)
        if not is_graph(x):
            raise MacroError("this macro is a list; make a graph from it first")
        return x

    def op_graph(self, by: str, macro: str = "", name: str = "") -> dict:
        """Nowe makro: graf ze zwykłej listy albo pusty. Lista zostaje nietknięta."""
        if macro:
            x = self._macro(macro)
            if is_graph(x):
                raise MacroError("this macro is a graph already")
            made, params, desc = graph.from_list(x, self.blocks), copy.deepcopy(x["params"]), x["desc"]
            if not name:
                used = {y["name"].casefold() for y in self.macros.values()}
                tries = (f"{x['name']} (graf{f' {n}' if n > 1 else ''})" for n in itertools.count(1))
                name = next(t for t in tries if t.casefold() not in used)
        else:
            made, params, desc = {"steps": [m.new_step(self.blocks, {"block": "input"}, True)], "wires": [], "memory": []}, [], ""
        new = self.op_create("user", name, desc)
        new.update(copy.deepcopy(made), params=params)
        self._save_macro(new)
        return new

    def op_link(self, by: str, macro: str, start: list, end: list) -> dict:
        x = self._graph_of(macro)
        start, end = [m.step_id(x, start[0]), str(start[1])], [m.step_id(x, end[0]), str(end[1])]
        if why := graph.refuse(x, self.blocks, start, end):
            raise MacroError(why)
        self._change(x, by, "link")
        if end[1] == graph.NEW:
            end = [end[0], f"var.{self._new_variable(x, start, m.find(x, end[0]))}"]
        graph.link(x, self.blocks, start, end)
        self._save_macro(x)
        return x

    def _new_variable(self, x: dict, start: list, box: dict) -> str:
        """Zmienna dla linii upuszczonej na „nowa zmienna”: nazwa i rodzaj z kropki, z której wychodzi."""
        source, p = m.find(x, start[0]), graph.port(x, self.blocks, start, "out")
        row = next((r for r in source.get("rows", []) if start[1] == f"result.{r['name']}"), None) if source["block"] == "ask" else None
        kind = (row if row else source["args"]).get("answer", "text") if source["block"] == "ask" else ""
        base = name = graph.plain_name(row["name"] if row else {"password": "haslo", "path": "sciezka", "": p.label}.get(kind, "odpowiedz"))
        taken = set(bank(x))
        for n in itertools.count(2):
            if name not in taken:
                break
            name = f"{base}{n}"
        x["memory"] += graph.check_memory([{"name": name, "type": p.type, "mode": "set", "keep": "session" if kind in ("password", "path") else False}])
        if box["args"].get("show"):
            box["args"]["show"] = [*box["args"]["show"], name]
        return name

    def op_unlink(self, by: str, macro: str, wire: str) -> dict:
        x = self._graph_of(macro)
        if not any(w["id"] == wire for w in x["wires"]):
            raise MacroError("there is no such line")
        self._change(x, by, "unlink")
        x["wires"] = [w for w in x["wires"] if w["id"] != wire]
        self._save_macro(x)
        return x

    def _code_changed(self, x: dict, step: dict, code: str) -> None:
        """Nowy kod klocka „Kod Pythona”: linie idą za zmienioną nazwą, a przy błędzie składni zostają kropki z poprzedniego kodu."""
        before = pycode.shape(step)
        if pycode.problem(code):
            step["good"] = before
            return
        step.pop("good", None)
        for prefix, renamed in pycode.moved(before, code):
            _rename(x, renamed, lambda end: end[0] == step["id"], (prefix,))

    def op_place(self, by: str, macro: str, places: list) -> dict:
        """[{step, x, y, w, h, rows, renamed: {stara: nowa}, inside: ramka albo ""}]: miejsce na ekranie i wiersze klocków."""
        x = self._graph_of(macro)
        ready = [(m.step_id(x, p["step"]), m.check_place(self.blocks[m.find(x, m.step_id(x, p["step"]))["block"]], p), p.get("renamed") or {}) for p in places]
        moves = [(m.step_id(x, p["step"]), p["inside"]) for p in places if p.get("inside") is not None]
        moves = [(sid, frame) for sid, frame in moves if next(iter(m.ancestors(x, sid)), "") != frame]
        for sid, _ in moves:
            self._guard(x, sid, moving=True)
        trial = copy.deepcopy(x)            # zły ruch ma niczego nie zmienić
        for sid, frame in moves:
            self._put(trial, sid, frame)
        self._change(x, by, "place")
        x["steps"] = trial["steps"]
        for sid, values, renamed in ready:
            m.find(x, sid).update(values)
            _rename(x, renamed, lambda end, sid=sid: end[0] == sid, ("case.", "row.", "result."))
        self._save_macro(x)
        return x

    def op_memory(self, by: str, macro: str, variables: list, renamed: dict | None = None) -> dict:
        """Cała lista zmiennych. renamed przenosi linie i odwołania {stara} na nową nazwę."""
        x = self._graph_of(macro)
        checked, renamed = graph.check_memory(variables), dict(renamed or {})
        self._change(x, by, "memory")
        x["memory"] = checked
        _rename(x, renamed, lambda end: m.find(x, end[0])["block"] == "memory", ("var.",))
        _rename(x, renamed, lambda end: True, ("name.",))
        for step, _ in m.walk(x["steps"]):
            m.rename_step(step, renamed)
            if step["block"] == "change":
                step["args"].update({"name": renamed.get(step["args"].get("name"), step["args"].get("name"))} if "name" in step["args"] else {})
                for row in step.get("rows", []):
                    row["name"] = renamed.get(row["name"], row["name"])
                _rename(x, renamed, lambda end, sid=step["id"]: end[0] == sid, ("row.",))
            for place in [step["args"], *step.get("rows", [])] if step["block"] == "ask" else []:
                if place.get("remember") in renamed:
                    place["remember"] = renamed[place["remember"]]
            if step["block"] == "memory" and isinstance(step["args"].get("show"), list):
                step["args"]["show"] = [renamed.get(n, n) for n in step["args"]["show"]]
        self._session_changed(x, renamed)
        self._save_macro(x)
        return x

    def _rename_params(self, x: dict, renamed: dict) -> None:
        if not renamed:
            return
        for step, _ in m.walk(x["steps"]):
            m.rename_step(step, renamed)
        for p in x["params"]:
            if "when" in p:
                p["when"] = {renamed.get(k, k): v for k, v in p["when"].items()}
        if is_graph(x):
            _rename(x, renamed, lambda end: m.find(x, end[0])["block"] == "input", ("param.",))
            _rename(x, renamed, lambda end: True, ("name.",))
        for other in self.macros.values():
            users = {s["id"]: s for s, _ in m.walk(other["steps"]) if s["block"] == "macro" and s["args"].get("macro") == x["id"]}
            if users:
                _rename(other, renamed, lambda end, users=users: end[0] in users, ("arg.",))
                for s in users.values():
                    if s["args"].get("values"):
                        s["args"]["values"] = {renamed.get(k, k): v for k, v in s["args"]["values"].items()}

    def _did(self, x: dict, names: dict, sid: str, output: Any) -> None:
        """Klocek wykonany osobno (np. nagrany) też ma już wynik."""
        run = self._any_run(x, names)
        for key, empty in (("outs", {}), ("taken", []), ("history", {})):
            run.setdefault(key, empty)
        self._give(x, run, sid, _outs(self.blocks[m.find(x, sid)["block"]], output))
        self._save_run(run)

    def _make_room(self, x: dict, new: dict, dx: float) -> None:
        for s in m.locate(x["steps"], new["id"])[0]:
            if s is not new and s["block"] != "memory" and s.get("x", 0) >= new["x"] - 60:
                _shift(s, dx)

    def _splice(self, x: dict, old: dict, new: dict, placed: bool) -> None:
        """Klocek dodany za innym wchodzi w jego linię, więc nagrywanie samo łączy kroki."""
        if not placed:
            new.update(x=old.get("x", 0) + (225 if old.get("closed") else old.get("w", 225)) + graph.GAP - 225, y=old.get("y", 0))
            for s in m.locate(x["steps"], new["id"])[0]:       # sąsiedzi po prawej robią miejsce
                if s is not new and s.get("x", 0) > old.get("x", 0) and abs(s.get("y", 0) - new["y"]) < 200 and s["x"] < new["x"] + 240:
                    self._make_room(x, new, new.get("w", 225) + graph.GAP - 225)
                    break
        ways, onward = (exits(self.blocks[s["block"]], s) for s in (old, new))
        if not ways or self.blocks[new["block"]].pure or new["block"] in ("memory", "input", "start"):
            return
        way = main_exit(ways).id
        wire = next((w for w in x["wires"] if w["from"] == [old["id"], way]), None)
        graph.link(x, self.blocks, [old["id"], way], [new["id"], "enter"])
        if wire and onward:
            graph.link(x, self.blocks, [new["id"], main_exit(onward).id], wire["to"])


def _shift(step: dict, dx: float) -> None:
    for s, _ in m.walk([step]):
        s["x"] = s.get("x", 0) + dx


def _run_pure(block: Block, args: dict) -> Any:
    return block.run(Context(), **args)


def _outs(block: Block, output: Any) -> dict:
    out = {"result": output} if block.gives else {}
    if isinstance(output, dict):
        out.update({f"result.{k}": output[k] for k in (output if block.name == "python" else block.outputs) if k in output})
    return out


def _fit(field, value: Any) -> Any:
    if field.type in ("list", "files") and not isinstance(value, (list, str, dict)):
        return [value]
    if field.type in ("text", "page_element", "read_element", "long", "folder", "file", "new_file") and field.takes != "any" and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


def _rename(x: dict, renamed: dict, mine, prefixes: tuple[str, ...]) -> None:
    for w in x["wires"]:
        for end in (w["from"], w["to"]):
            for p in prefixes:
                if end[1].startswith(p) and mine(end) and end[1].removeprefix(p) in renamed:
                    end[1] = p + renamed[end[1].removeprefix(p)]
