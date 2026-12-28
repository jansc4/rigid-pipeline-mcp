"""
engine/graph_edit.py — większe zmiany grafu: przenoszenie między ramkami, powielanie,
zwijanie zaznaczonych klocków w jeden blok i podpowiedzi, co z czym można połączyć.

Zwinięcie robi nowe makro i wstawia je jako klocek „Makro”. Zachowanie zostaje to samo:
    {nazwa} i linie z zewnątrz    -> parametry nowego makra
    zmienne zmieniane w środku    -> Pamięć nowego makra, a po nim zapis do starej
    linie danych na zewnątrz      -> wiersze klocka „Wynik”
    kilka różnych dróg na zewnątrz -> wynik „droga” i klocek „Wybierz drogę” za blokiem
"""

import copy
from typing import Any

from engine import graph, macros as m
from engine.macros import MacroError
from engine.ports import FRAMES, bank, exits, fits, ports

WIDTH = 225         # szerokość klocka w oknie
WAY = "droga"


class GraphEdit:
    def op_targets(self, by: str, macro: str, step, port: str | None = None) -> dict:
        """{kropka: [[klocek, kropka], …]}: z czym można połączyć kropki tego klocka. Z port także rodzaje klocków,
        które dałoby się do niej dodać."""
        x = self._graph_of(macro)
        sid = m.step_id(x, step)
        mine = ports(x, self.blocks[m.find(x, sid)["block"]], m.find(x, sid))
        others = [(s["id"], p) for s, _ in m.walk(x["steps"]) if s["block"] in self.blocks for p in ports(x, self.blocks[s["block"]], s)]
        out: dict[str, Any] = {}
        for p in mine:
            if port in (None, p.id):
                out[f"{p.side}:{p.id}"] = [[o, q.id] for o, q in others if q.side != p.side and bool(q.type) == bool(p.type) and not
                                           graph.refuse(x, self.blocks, *(([sid, p.id], [o, q.id]) if p.side == "out" else ([o, q.id], [sid, p.id])))]
        if port:
            p = next((p for p in mine if p.id == port), None)
            out["blocks"] = [b.name for b in self.blocks.values() if p and b.name not in ("input", "start", "break") and self._partner(x, p, b, _blank(b))]
        return out

    def _partner(self, x: dict, p, block, step: dict):
        """Kropka nowego klocka, która pasuje do p; główne wejście i wyjście mają pierwszeństwo."""
        found = [q for q in ports(x, block, step) if q.side != p.side and bool(q.type) == bool(p.type) and not q.inner
                 and (not p.type or (fits(p.type, q.type) if p.side == "out" else fits(q.type, p.type)))]
        exact = [q for q in found if q.type == p.type]
        ways = [q for q in found if q.id == "all"]
        return next(iter(ways or exact or found), None)

    def _free_spot(self, x: dict, new: dict, parent) -> None:
        """Bez podanego miejsca: za ostatnim klockiem tej samej ramki."""
        others = [s for s in m.locate(x["steps"], new["id"])[0] if s is not new and s["block"] != "memory"]
        if others:
            last = max(others, key=lambda s: s.get("x", 0) + s.get("w", WIDTH))
            new.update(x=last.get("x", 0) + last.get("w", WIDTH) + graph.GAP - WIDTH, y=last.get("y", 0))
        elif parent:
            frame = m.find(x, parent[0])
            new.update(x=frame.get("x", 0) + 130, y=frame.get("y", 0) + 80)

    def _join(self, x: dict, end: list, new: dict) -> None:
        """Łączy świeżo dodany klocek z kropką, z której człowiek wyciągnął linię."""
        sid = m.step_id(x, end[0])
        step = m.find(x, sid)
        p = next((p for p in ports(x, self.blocks[step["block"]], step) if p.id == end[1] and p.side == (end[2] if len(end) > 2 else "out")), None)
        q = p and self._partner(x, p, self.blocks[new["block"]], new)
        if not q:
            raise MacroError("this block has no dot that fits this line")
        a, b = [sid, p.id], [new["id"], q.id]
        graph.link(x, self.blocks, *((a, b) if p.side == "out" else (b, a)))

    def _put(self, x: dict, sid: str, frame: str) -> None:
        """Przenosi klocek do ramki albo (frame = "") na wierzch."""
        if frame:
            frame = m.step_id(x, frame)
            if m.find(x, frame)["block"] not in FRAMES:
                raise MacroError("blocks can only go into a loop")
            if sid in (frame, *m.ancestors(x, frame)):
                raise MacroError("a step can't be moved into itself")
        if next(iter(m.ancestors(x, sid)), "") == frame:
            return
        if (kind := m.find(x, sid)["block"]) in ("input", "start"):
            raise MacroError(f"the {kind} block stays outside of loops")
        step = self._take(x, sid)
        (m.find(x, frame)["steps"] if frame else x["steps"]).append(step)

    def op_duplicate(self, by: str, macro: str, steps: list, dx: float = 40, dy: float = 60) -> dict:
        """Kopie klocków razem z liniami między nimi."""
        x = self._graph_of(macro)
        chosen = [s for s in self._several(x, steps) if m.find(x, s)["block"] not in ("input", "start")]
        if not chosen:
            raise MacroError("no steps given")
        self._change(x, by, "duplicate")
        ids: dict[str, str] = {}
        for sid in chosen:
            here, _, _ = m.locate(x["steps"], sid)
            here.append(_fresh(m.find(x, sid), ids, dx, dy))
        for w in list(x["wires"]):
            if w["to"][0] in ids and (w["from"][0] in ids or w.get("type")):
                x["wires"].append({**w, "id": graph.new_id(), "from": [ids.get(w["from"][0], w["from"][0]), w["from"][1]], "to": [ids[w["to"][0]], w["to"][1]]})
        for g in list(x.get("groups", [])):
            if set(g["steps"]) <= set(ids):
                x["groups"].append({**g, "id": graph.new_id("g"), "steps": [ids[s] for s in g["steps"]]})
        self._save_macro(x)
        return x

    # --- grupy ----------------------------------------------------------------

    def op_group(self, by: str, macro: str, steps: list | None = None, group: str = "", name: str | None = None,
                 closed: bool | None = None, add: list | None = None, take: list | None = None) -> dict:
        """Nowa grupa z podanych klocków albo zmiana istniejącej: nazwa, zamknięcie, dołożone i wyjęte klocki."""
        x = self._graph_of(macro)
        g = _group(x, group) if group else {"id": graph.new_id("g"), "name": "Grupa", "steps": self._several(x, steps), "closed": False}
        joining = self._several(x, add) if add else []
        leaving = {m.step_id(x, s) for s in take or []}
        homes = {next(iter(m.ancestors(x, s)), None) for s in [*g["steps"], *joining]}
        if len(homes) > 1:
            raise MacroError("the selected blocks must be in the same loop or all outside of loops")
        if name is not None and not str(name).strip():
            raise MacroError("a group needs a name")
        self._change(x, by, "group")
        groups = x.setdefault("groups", [])
        if group:
            g = _group(x, group)
        else:
            joining = g["steps"]
            groups.append(g)
        for other in groups:
            other["steps"] = [s for s in other["steps"] if s not in leaving and not (other is not g and s in joining)]
        g["steps"] += [s for s in joining if s not in g["steps"]]
        if name is not None:
            g["name"] = str(name).strip()
        if closed is not None and bool(closed) != g["closed"]:
            self._close(x, g, bool(closed))
        self._save_macro(x)
        return x

    def op_ungroup(self, by: str, macro: str, group: str) -> dict:
        """Znika sama grupa, klocki zostają."""
        x = self._graph_of(macro)
        g = _group(x, group)
        self._change(x, by, "ungroup")
        g = _group(x, group)
        if g["closed"]:
            self._close(x, g, False)
        x["groups"].remove(g)
        self._save_macro(x)
        return x

    def _close(self, x: dict, g: dict, closed: bool) -> None:
        """Po zamknięciu klocki stojące dalej w tym samym rzędzie podsuwają się bliżej, a po otwarciu wracają."""
        inside = [m.find(x, s) for s in g["steps"]]
        left, top = min(s.get("x", 0) for s in inside), min(s.get("y", 0) for s in inside)
        right = max(s.get("x", 0) + s.get("w", WIDTH) for s in inside)
        bottom = max(s.get("y", 0) + s.get("h", 220) for s in inside)
        gap = max(0, right - left - WIDTH) if closed else g.pop("gap", 0)
        for s in m.locate(x["steps"], g["steps"][0])[0]:
            beyond = s.get("x", 0) >= (right if closed else left + WIDTH) - 20
            if s not in inside and s["block"] != "memory" and beyond and top - 200 < s.get("y", 0) < bottom:
                for one, _ in m.walk([s]):
                    one["x"] = one.get("x", 0) + (-gap if closed else gap)
        g["closed"] = closed
        if closed:
            g["gap"] = gap

    def _join_group(self, x: dict, old: dict, new: dict) -> None:
        """Klocek dodany za klockiem z otwartej grupy należy do niej. Za zamkniętą staje obok."""
        g = next((g for g in x.get("groups", []) if old["id"] in g["steps"]), None)
        if g and not g["closed"]:
            g["steps"].append(new["id"])
        elif g:
            new["x"] = min(m.find(x, s).get("x", 0) for s in g["steps"]) + graph.GAP

    # --- zwijanie -------------------------------------------------------------

    def op_fold(self, by: str, macro: str, steps: list, name: str) -> dict:
        x = self._graph_of(macro)
        chosen = [s for s in self._several(x, steps) if m.find(x, s)["block"] not in ("input", "start", "memory", "result", "on_error")]
        if not chosen:
            raise MacroError("select the blocks to fold first")
        homes = {next(iter(m.ancestors(x, s)), None) for s in chosen}
        if len(homes) > 1:
            raise MacroError("the selected blocks must be in the same loop or all outside of loops")
        for sid in chosen:
            self._guard(x, sid, moving=True)
        if not str(name).strip():
            raise MacroError("a macro needs a name")
        trial = copy.deepcopy(x)
        made, block = _Fold(self, trial, chosen, homes.pop()).run()
        if crossed := graph.crossing(made, self.blocks, made["wires"]) or graph.crossing(trial, self.blocks, trial["wires"]):
            raise MacroError(crossed[1])
        new = self.op_create("user", str(name).strip(), "")
        new.update(made)
        self._save_macro(new)
        block["args"]["macro"] = new["id"]
        self._change(x, by, "fold")
        x.update(steps=trial["steps"], wires=trial["wires"])
        self._save_macro(x)
        return x


class _Fold:
    """Jedno zwinięcie: x to robocza kopia, z której znikają klocki, a pojawia się blok."""

    def __init__(self, engine, x: dict, chosen: list[str], home: str | None):
        self.e, self.x, self.chosen, self.home = engine, x, chosen, home
        self.inside = {s["id"] for c in chosen for s, _ in m.walk([m.find(x, c)])}
        self.steps = [copy.deepcopy(m.find(x, c)) for c in chosen]
        self.params: dict[str, dict] = {}
        self.values: dict[str, str] = {}        # parametr -> {nazwa} na zewnątrz
        self.lines: dict[str, list] = {}        # parametr -> kropka na zewnątrz
        self.block = {"id": graph.new_id("s"), "block": "macro", "args": {"values": {}}}
        self.box = graph.new_id("s")
        self.start = {"id": graph.new_id("s"), "block": "input", "args": {}}
        self.wires: list[dict] = []

    def wire(self, start: list, end: list, kind: str = "", where: list | None = None) -> None:
        (self.wires if where is None else where).append({"id": graph.new_id(), "from": start, "to": end, **({"type": kind} if kind else {})})

    def kind(self, end: list) -> str:
        return graph.port(self.x, self.e.blocks, end, "out").type

    def run(self) -> tuple[dict, dict]:
        x = self.x
        self.known = bank(x)
        cut = {side: [w for w in x["wires"] if (w["from"][0] in self.inside) == (side == "out") and (w["to"][0] in self.inside) == (side == "in")]
               for side in ("in", "out")}
        kept = [copy.deepcopy(w) for w in x["wires"] if w["from"][0] in self.inside and w["to"][0] in self.inside]
        memory = {s["id"] for s, _ in m.walk(x["steps"]) if s["block"] == "memory"}
        for s, _ in m.walk(self.steps):         # w środku zmienna nie jest już do wyłączenia silnika, więc sama linia by nie wystarczyła
            for dot in graph.dots(s):
                if name := graph.remembers(x, s, dot):
                    (s["args"] if dot == "result" else next(r for r in s["rows"] if dot == f"result.{r['name']}"))["remember"] = name
        self.changed = list(dict.fromkeys([s["args"].get("name") for s, _ in m.walk(self.steps) if s["block"] == "change" and s["args"].get("name")]
                                          + [r["name"] for s, _ in m.walk(self.steps) if s["block"] == "change" for r in s.get("rows", [])]
                                          + [name for s, _ in m.walk(self.steps) for dot in graph.dots(s) if (name := graph.remembers(x, s, dot))]
                                          + [w["to"][1].removeprefix("var.") for w in cut["out"] if w["to"][0] in memory]))
        self.wires = kept
        self._names()
        for w in cut["in"]:
            if w.get("type"):
                self._data_in(w, memory)
        entry = self._entry(cut["in"], kept)
        self.wire([self.start["id"], "start"], [entry, "enter"])
        ends = self._ways_out(cut["out"], kept)
        rows, outward = [], []
        for w in cut["out"]:
            if not w.get("type"):
                continue
            if w["to"][0] in memory:
                self.wire(w["from"], [self.box, w["to"][1]], w["type"])
                continue
            same = next((r for r in rows if r["from"] == w["from"]), None)
            if same is None:
                same = {"name": self._free(graph.plain_name(graph.port(x, self.e.blocks, w["from"], "out").label), {r["name"] for r in rows} | set(self.changed) | {WAY}), "from": w["from"]}
                rows.append(same)
            outward.append((same["name"], w))
        return self._inner(ends, rows), self._outer(cut, ends, outward, entry)

    # --- do środka ---

    def _param(self, name: str, kind: str, value: Any = "") -> str:
        name = self._free(name, set(self.params))
        self.params[name] = {"name": name, "value": value, "type": kind}
        return name

    @staticmethod
    def _free(name: str, taken: set) -> str:
        base, n = name, 2
        while name in taken:
            name, n = f"{base}{n}", n + 1
        return name

    def _names(self) -> None:
        """Zmienne i parametry z zewnątrz wchodzą pod tą samą nazwą, a {item} i {i} pętli dookoła pod nowymi."""
        used = [r.split(".")[0] for s, _ in m.walk(self.steps) for r in m.refs([s["args"], s.get("rows", [])])]
        starts = {p["name"]: p["value"] for p in self.x["params"]}
        for name in dict.fromkeys([*self.changed, *used]):
            if name in self.known:
                self._param(name, self.known[name], starts.get(name, ""))
                self.values[name] = "{" + name + "}"
        around = [m.find(self.x, a) for a in ([self.home, *m.ancestors(self.x, self.home)] if self.home else [])]
        for name, new, there in (("item", "element", any(s["block"] == "each" for s in around)), ("i", "numer", bool(around))):
            if there and _uses_loop(self.steps, name):
                given = self._param(new, "any")
                self.values[given] = "{" + name + "}"
                _rename_loop(self.steps, name, given)

    def _data_in(self, w: dict, memory: set) -> None:
        name = w["from"][1].removeprefix("var.")
        if w["from"][0] in memory:
            if name in self.changed:
                return self.wire([self.box, f"var.{name}"], w["to"], w["type"])
            if name not in self.params:
                self._param(name, self.known.get(name, "any"))
                self.values[name] = "{" + name + "}"
            return self.wire([self.start["id"], f"param.{name}"], w["to"], w["type"])
        param = next((p for p, end in self.lines.items() if end == w["from"]), None)
        if param is None:
            param = self._param(graph.plain_name(graph.port(self.x, self.e.blocks, w["from"], "out").label), w["type"])
            self.lines[param] = w["from"]
        self.wire([self.start["id"], f"param.{param}"], w["to"], w["type"])

    def _entry(self, cut: list[dict], kept: list[dict]) -> str:
        entries = {w["to"][0] for w in cut if not w.get("type")}
        if not entries:
            reached = {w["to"][0] for w in kept if not w.get("type") and w["to"][1] == "enter"}
            entries = {s["id"] for s in self.steps if not self.e.blocks[s["block"]].pure and s["id"] not in reached}
        if len(entries) != 1:
            raise MacroError("the selected blocks start in more than one place; select blocks that follow one another" if entries else
                             "select at least one block that does something, not only calculations")
        return entries.pop()

    # --- na zewnątrz ---

    def _ways_out(self, cut: list[dict], kept: list[dict]) -> dict[tuple | None, list]:
        """{cel na zewnątrz: [wyjścia]}; None to wyjście bez linii, czyli koniec obrotu albo makra."""
        ends: dict[tuple | None, list] = {}
        wired = {tuple(w["from"]): w for w in [*cut, *kept] if not w.get("type")}
        for step in self.steps:
            for p in exits(self.e.blocks[step["block"]], step):
                w = wired.get((step["id"], p.id))
                if w and w in cut:
                    ends.setdefault(tuple(w["to"]), []).append(w["from"])
                elif not w and p.id != "error" and not (p.id == "broken" and not any(k["to"] == [step["id"], "break"] for k in kept)) \
                        and not self._way_of_split(step["id"], p.id, kept):
                    ends.setdefault(None, []).append([step["id"], p.id])
        return ends

    def _way_of_split(self, sid: str, exit_id: str, kept: list[dict]) -> bool:
        """Czy to wyjście kończy tylko jedną z dróg klocka „Naraz”, a nie całość."""
        seen, todo = set(), [(sid, exit_id)]
        while todo:
            at, way = todo.pop()
            step = next((s for s in self.steps if s["id"] == at), None)
            if step and step["block"] == "together" and way != "all":
                return True
            for w in kept:
                if w["to"] == [at, "enter"] and not w.get("type") and w["from"][0] not in seen:
                    seen.add(w["from"][0])
                    todo.append(tuple(w["from"]))
        return False

    def _case(self, target: tuple | None, taken: set) -> str:
        if target is None:
            return self._free("koniec", taken)
        step = m.find(self.x, target[0])
        label = {"next": "następny obrót", "break": "przerwij"}.get(target[1]) or step.get("title") or self.e.blocks[step["block"]].title
        n, base = 2, label
        while label in taken:
            label, n = f"{base} {n}", n + 1
        return label

    def _inner(self, ends: dict, rows: list[dict]) -> dict:
        left, top = min(s.get("x", 0) for s in self.steps), min(s.get("y", 0) for s in self.steps)
        right = max(s.get("x", 0) + s.get("w", WIDTH) for s in self.steps)
        self.start.update(x=left - graph.GAP, y=top)
        steps = [self.start, *self.steps]
        self.cases: dict[tuple | None, str] = {}
        for n, (target, starts) in enumerate((ends or {None: []}).items()):
            end = {"id": graph.new_id("s"), "block": "result", "args": {}, "x": right + 60, "y": top + 190 * n,
                   "rows": [*({"name": r["name"]} for r in rows), *({"name": v, "value": "{" + v + "}"} for v in self.changed)]}
            if len(ends) > 1:
                self.cases[target] = self._case(target, set(self.cases.values()))
                end["rows"].append({"name": WAY, "value": self.cases[target]})
            steps.append(end)
            for start in starts:
                self.wire(start, [end["id"], "enter"])
            for r in rows:
                self.wire(r["from"], [end["id"], f"row.{r['name']}"], self.kind(r["from"]))
        memory = [{**copy.deepcopy(v), "keep": False} for v in self.x["memory"] if v["name"] in self.changed]
        if memory:
            low = max(s.get("y", 0) + s.get("h", 220) for s in self.steps)
            steps.append({"id": self.box, "block": "memory", "args": {}, "x": left, "y": low + 60})
        return {"steps": steps, "wires": self.wires, "memory": memory, "params": list(self.params.values())}

    def _outer(self, cut: dict, ends: dict, outward: list, entry: str) -> dict:
        x, sid = self.x, self.block["id"]
        first = m.find(x, entry)
        self.block.update(x=first.get("x", 0), y=first.get("y", 0))
        self.block["args"]["values"] = self.values
        self.block["face"] = {"name": "", "params": list(self.params.values()), "results": [{"name": n, "type": "any"} for n in
                              dict.fromkeys([*(name for name, _ in outward), *self.changed, *([WAY] if len(ends) > 1 else [])])]}
        here = m.locate(x["steps"], self.chosen[0])[0]
        for c in self.chosen:
            self.e._take(x, c)
        here.append(self.block)
        x["wires"] = [w for w in x["wires"] if w["from"][0] not in self.inside and w["to"][0] not in self.inside]
        for w in cut["in"]:
            if not w.get("type"):
                self.wire(w["from"], [sid, "enter"], where=x["wires"])
        for param, start in self.lines.items():
            self.wire(start, [sid, f"arg.{param}"], self.kind(start), x["wires"])
        for name, w in outward:
            self.wire([sid, f"result.{name}"], w["to"], "any", x["wires"])
        last = [sid, "ok"]
        at = self.block["x"]
        for name in self.changed:
            variable = graph.variable(x, name)
            shown = next((s["id"] for s, _ in m.walk(x["steps"]) if s["block"] == "memory" and name in (s["args"].get("show") or [name])), None)
            if shown and variable["mode"] == "set":
                self.wire([sid, f"result.{name}"], [shown, f"var.{name}"], "any", x["wires"])
                continue
            at += graph.GAP
            keep = {"id": graph.new_id("s"), "block": "change", "args": {"name": name, "how": "set"}, "x": at, "y": self.block["y"]}
            here.append(keep)
            self.wire([sid, f"result.{name}"], [keep["id"], "field.value"], "any", x["wires"])
            self.wire(last, [keep["id"], "enter"], where=x["wires"])
            last = [keep["id"], "ok"]
        if len(ends) > 1:
            at += graph.GAP
            fork = {"id": graph.new_id("s"), "block": "switch", "args": {}, "x": at, "y": self.block["y"], "rows": [{"name": c} for c in self.cases.values()]}
            here.append(fork)
            self.wire([sid, f"result.{WAY}"], [fork["id"], "field.value"], "any", x["wires"])
            self.wire(last, [fork["id"], "enter"], where=x["wires"])
            for target, case in self.cases.items():
                if target:
                    self.wire([fork["id"], f"case.{case}"], list(target), where=x["wires"])
        elif target := next(iter(ends), None):
            self.wire(last, list(target), where=x["wires"])
        return self.block


def _blank(block) -> dict:
    return {"id": "new", "block": block.name, "args": {}, **({"steps": []} if block.name in FRAMES else {}),
            **({"rows": [{"name": "1"}]} if block.own_rows in ("cases", "values") else {})}


def _group(x: dict, gid: str) -> dict:
    found = next((g for g in x.get("groups", []) if g["id"] == gid), None)
    if found is None:
        raise MacroError("there is no such group")
    return found


def _fresh(step: dict, ids: dict[str, str], dx: float, dy: float) -> dict:
    new = copy.deepcopy({k: v for k, v in step.items() if k not in ("steps", "mark")})
    new.update(id=graph.new_id("s"), x=round(step.get("x", 0) + dx), y=round(step.get("y", 0) + dy))
    ids[step["id"]] = new["id"]
    if "steps" in step:
        new["steps"] = [_fresh(s, ids, dx, dy) for s in step["steps"]]
    return new


def _own_loop(step: dict, name: str) -> bool:
    """Czy pętla nadaje {name} własną wartość w swoim środku."""
    return step["block"] == "each" or step["block"] == "repeat" and name == "i"


def _uses_loop(steps: list[dict], name: str) -> bool:
    return any(name in [r.split(".")[0] for r in m.refs([s["args"], s.get("rows", [])])]
               or not _own_loop(s, name) and _uses_loop(s.get("steps", []), name) for s in steps)


def _rename_loop(steps: list[dict], old: str, new: str) -> None:
    for s in steps:
        s["args"] = m.rename_refs(s["args"], {old: new})
        for row in s.get("rows", []):
            if "value" in row:
                row["value"] = m.rename_refs(row["value"], {old: new})
        if not _own_loop(s, old):
            _rename_loop(s.get("steps", []), old, new)


def grow(x: dict, blocks: dict) -> None:
    """Ramka rośnie, żeby zmieściły się w niej klocki; sama nigdy się nie zmniejsza."""
    def size(step: dict) -> tuple[float, float]:
        if step["block"] in FRAMES:
            for s in step.get("steps", []):
                w, h = size(s)
                step["w"] = max(step.get("w", 620), round(s.get("x", 0) + w - step.get("x", 0) + 120))
                step["h"] = max(step.get("h", 320), round(s.get("y", 0) + h - step.get("y", 0) + 70))
            return step.get("w", 620), step.get("h", 320)
        block = blocks.get(step["block"])
        return WIDTH, 60 + 26 * len(ports(x, block, step)) if block else 120
    for step in x["steps"]:
        size(step)


