"""
engine/graph.py — makro jako graf: klocki, linie i Pamięć.

Graf to zwykłe makro z dodatkami, więc edycja, cofanie, numery kroków i historia
zmian działają tak samo:

    steps   klocki; to, co w ramce pętli, siedzi w jej "steps". Klocek ma też x, y (ramka w, h)
    wires   [{"id", "from": [klocek, kropka], "to": [klocek, kropka], "type"}]
    groups  [{"id", "name", "steps", "closed", "gap"?}] klocki schowane pod jednym nagłówkiem; tylko wygląd, praca się nie zmienia
    memory  [{"name", "type", "value"?, "mode": set | append, "keep": false | true | "session"}]   session: engine/session.py

Dwa rodzaje linii: kolejność (co po czym) i dane (skąd wartość). Kółko z linii jest
niedozwolone, od powtarzania są ramki: dzięki temu zawsze wiadomo, który to obrót
i skąd wznowić.
"""

import difflib
import json
import secrets
from typing import Any

from engine import flow, macros as m
from engine.blocks import Block
from engine.macros import MacroError
from engine.ports import FRAMES, TYPES, Port, bank, exits, fits, known_type, ports

GAP = 285           # odstęp między klockami w zamienionym makrze


def new_id(kind: str = "w") -> str:
    return kind + secrets.token_hex(4)


def plain_name(label: str) -> str:
    name = "_".join(m.re.findall(r"\w+", label)).strip("_") or "wartosc"
    return f"w_{name}" if not m.NAME.fullmatch(name) or name in ("i", "item") else name


def port(x: dict, blocks: dict[str, Block], end: list, side: str) -> Port:
    step = m.find(x, end[0]) if m.locate(x["steps"], end[0]) else None
    if step is None:
        raise MacroError(f"no block {end[0]}")
    if step["block"] not in blocks:
        raise MacroError(f"block {step['block']} is not installed")
    found = ports(x, blocks[step["block"]], step)
    hit = next((p for p in found if p.id == end[1] and p.side == side), None)
    if hit is None:
        there = ", ".join(p.id for p in found if p.side == side) or "none"
        raise MacroError(f"{step['block']} has no {'input' if side == 'in' else 'output'} {end[1]!r}; it has: {there}")
    return hit


WAITING = ("ask", "ask_way", "message")      # zawsze czekają na odpowiedź, gdy makro wróci do nich drugi raz
NEW = "var.+"           # wejście „nowa zmienna” na klocku „Pamięć”


def onward(x: dict, sid: str) -> set[str]:
    """Klocki, do których makro może dojść z tego klocka, bez wchodzenia w ramki."""
    seen, todo = set(), [sid]
    while todo:
        here = todo.pop()
        fresh = {w["to"][0] for w in x["wires"] if w["from"][0] == here and not w.get("type") and w["from"][1] != "each" and w["to"][1] == "enter"} - seen
        seen |= fresh
        todo += fresh
    return seen


def scope(x: dict, end: list, p: Port) -> str | None:
    """Ramka, w której leży kropka."""
    return end[0] if p.inner else next(iter(m.ancestors(x, end[0])), None)


def refuse(x: dict, blocks: dict[str, Block], start: list, end: list) -> str | None:
    """Czemu tej linii nie można narysować; None, gdy można."""
    if (why := _refuse_line(x, blocks, start, end)) or port(x, blocks, start, "out").type:
        return why
    rest = [w for w in x["wires"] if w["from"] != list(start)]
    crossed = crossing(x, blocks, [*rest, {"from": list(start), "to": list(end)}])
    return crossed[1] if crossed and not crossing(x, blocks, rest) else None


def _refuse_line(x: dict, blocks: dict[str, Block], start: list, end: list) -> str | None:
    """Zasady dla samej linii, bez patrzenia na drogi klocka „Naraz”."""
    a, b = port(x, blocks, start, "out"), port(x, blocks, end, "in")
    if bool(a.type) != bool(b.type):
        return "an order line and a data line can't be joined"
    if start[0] == end[0] and not (a.inner and b.inner):
        return "a block can't be joined with itself"
    here, there = scope(x, start, a), scope(x, end, b)
    if not a.type:
        if here != there:
            return "an order line can't cross the edge of a loop; use the dots on the edge"
        if not b.inner and _reaches(x, end[0], start[0], past=WAITING):
            return "this would run in circles; put the blocks in a loop instead"
        return None
    memory = "memory" in (m.find(x, start[0])["block"], m.find(x, end[0])["block"])
    watched = m.find(x, end[0])["block"] == "preview"       # „Podgląd” bierze wartość od razu, z każdego obrotu
    if not memory and not watched and here is not None and here != there and here not in m.ancestors(x, end[0]):
        return "a value leaves a loop through memory, because it is different in each round"
    if blocks[m.find(x, start[0])["block"]].pure and _reaches(x, end[0], start[0], data=True):
        return "these calculations would need each other's result"
    wanted = b.type
    new = end[1] == NEW
    source = blocks[m.find(x, start[0])["block"]]
    if end[1].startswith("var.") and (source.pure or source.name == "memory"):
        return "a calculation has no moment of its own; save it with the change block"
    if not new and m.find(x, end[0])["block"] == "memory" and variable(x, end[1])["mode"] == "append" and not a.type.endswith("[]"):
        wanted = b.type.removesuffix("[]")
    return None if fits(a.type, wanted) else f"{a.type} doesn't fit {wanted}"


def crossing(x: dict, blocks: dict[str, Block], wires: list[dict]) -> tuple[str, str] | None:
    """(klocek „Naraz”, co jest nie tak): drogi nie mogą się spotkać ani skończyć obrotu lub makra,
    bo makro idzie dalej dopiero wyjściem all, gdy skończą wszystkie."""
    splits = [s for s, _ in m.walk(x["steps"]) if s["block"] == "together" and "together" in blocks]
    if not splits:
        return None
    steps = {s["id"]: s for s, _ in m.walk(x["steps"])}
    onward: dict[str, list[dict]] = {}
    for w in wires:
        if not w.get("type") and w["to"][0] in steps:
            onward.setdefault(w["from"][0], []).append(w)
    for split in splits:
        owner: dict[str, str] = {}
        for way in (p.id for p in exits(blocks["together"], split)):
            seen, todo = set(), [w for w in onward.get(split["id"], []) if w["from"][1] == way]
            while todo:
                w = todo.pop()
                sid = w["to"][0]
                if w["to"][1] != "enter":
                    if way != "all":
                        return split["id"], "one of the parallel ways can't end the round; lead this line from the all dot"
                    continue
                if sid in seen:
                    continue
                if sid in owner:
                    return split["id"], "parallel ways can't meet in one block; lead a line from the all dot, it waits for every way"
                if way != "all" and any(s["block"] == "result" for s, _ in m.walk([steps[sid]])):
                    return split["id"], "one of the parallel ways can't end the macro; put the result behind the all dot"
                seen.add(sid)
                todo += [e for e in onward.get(sid, []) if e["from"][1] != "each"]
            owner.update(dict.fromkeys(seen, way))
    return None


def _reaches(x: dict, source: str, target: str, data: bool = False, past: tuple[str, ...] = ()) -> bool:
    """past: klocki, na których droga się zatrzymuje. Koło przez pytanie jest dozwolone, bo każdy obrót czeka na człowieka."""
    seen, todo = {s["id"] for s, _ in m.walk(x["steps"]) if s["block"] in past}, [source]
    if source in seen or target in seen:
        return False
    while todo:
        if (sid := todo.pop()) == target:
            return True
        if sid in seen:
            continue
        seen.add(sid)
        todo += [w["to"][0] for w in x["wires"] if w["from"][0] == sid and bool(w.get("type")) == data
                 and w["from"][1] != "each" and w["to"][1] not in ("next", "break") and not w["to"][1].startswith("var.")]
    return False


def variable(x: dict, port_id: str) -> dict:
    name = port_id.removeprefix("var.")
    found = next((v for v in x["memory"] if v["name"] == name), None)
    if found is None:
        raise MacroError(f"there is no {name!r} in memory; it has: {', '.join(v['name'] for v in x['memory']) or 'nothing yet'}")
    return found


def link(x: dict, blocks: dict[str, Block], start: list, end: list) -> dict:
    """Rysuje linię. Wyjście kolejności i wejście danych mają po jednej, więc stara znika."""
    start, end = list(start), list(end)
    if why := refuse(x, blocks, start, end):
        raise MacroError(why)
    a = port(x, blocks, start, "out")
    to_memory = end[1].startswith("var.")
    x["wires"] = [w for w in x["wires"] if not (w["from"] == start if not a.type else w["to"] == end and not to_memory)
                  and not (w["from"] == start and w["to"] == end)]
    wire = {"id": new_id(), "from": start, "to": end, **({"type": a.type} if a.type else {})}
    x["wires"].append(wire)
    if end[1].startswith("field."):
        m.find(x, end[0])["args"].pop(end[1].removeprefix("field."), None)
    if end[1].startswith("arg."):
        m.find(x, end[0])["args"].get("values", {}).pop(end[1].removeprefix("arg."), None)
    return wire


def prune(x: dict, blocks: dict[str, Block]) -> None:
    """Po zmianie: znikają linie do kropek, których już nie ma albo do których już nie pasują.
    Linie klocka z niezainstalowanego modułu zostają."""
    known = {s["id"]: s["block"] in blocks for s, _ in m.walk(x["steps"])}
    x["wires"] = [w for w in x["wires"] if w["from"][0] in known and w["to"][0] in known]
    while True:                         # typ {item} zależy od linii do listy
        before = json.dumps(x["wires"])
        kept = []
        for w in x["wires"]:
            if all(known[e[0]] for e in (w["from"], w["to"])):
                try:
                    if _refuse_line(x, blocks, w["from"], w["to"]):
                        continue
                    if w.get("type"):
                        w["type"] = port(x, blocks, w["from"], "out").type
                except MacroError:
                    continue
            kept.append(w)
        x["wires"] = kept
        if json.dumps(kept) == before:
            break
    for g in x.get("groups", []):       # grupa trzyma klocki z jednego miejsca
        homes = {s["id"]: parent for s, parent in _homes(x)}
        g["steps"] = [s for s in g["steps"] if s in homes]
        g["steps"] = [s for s in g["steps"] if homes[s] == homes[g["steps"][0]]]
    if "groups" in x:
        x["groups"] = [g for g in x["groups"] if g["steps"]]


def _homes(x: dict) -> list[tuple[dict, str | None]]:
    return [(s, next(iter(m.ancestors(x, s["id"])), None)) for s, _ in m.walk(x["steps"])]


ASK_AGAIN = "-"          # w polu remember: pytaj za każdym razem, mimo linii do zmiennej


def dots(step: dict) -> list[str]:
    """Kropki z odpowiedziami: główne pytanie i dodatkowe."""
    return ["result", *(f"result.{r['name']}" for r in step.get("rows", []))] if step["block"] == "ask" else []


def _chosen(step: dict, dot: str) -> str:
    row = next((r for r in step.get("rows", []) if f"result.{r['name']}" == dot), None)
    return (step["args"] if row is None else row).get("remember") or ""


def saved_in(x: dict, step: dict, dot: str = "result") -> list[str]:
    """Zmienne, do których „Zapytaj” oddaje odpowiedź: z pola i z linii."""
    chosen = _chosen(step, dot)
    return [*([chosen] if chosen and chosen != ASK_AGAIN else []),
            *(w["to"][1].removeprefix("var.") for w in x["wires"] if w["from"] == [step["id"], dot] and w["to"][1].startswith("var."))]


def remembers(x: dict, step: dict, dot: str = "result") -> str | None:
    """Zmienna, przez którą „Zapytaj” nie pyta drugi raz: wskazana w polu albo do wyłączenia silnika na końcu linii."""
    chosen = _chosen(step, dot)
    if step["block"] != "ask" or chosen == ASK_AGAIN:
        return None
    if chosen:
        return chosen
    lasting = {v["name"] for v in x["memory"] if v["keep"] == "session" and not v["type"].endswith("[]")}      # do listy zbiera się kolejne odpowiedzi
    return next((n for n in saved_in(x, step, dot) if n in lasting), None)


def check_memory(variables: Any) -> list[dict]:
    out: list[dict] = []
    for v in variables or []:
        if not isinstance(v, dict) or "name" not in v:
            raise MacroError('memory looks like [{"name": "count", "type": "number", "value": 0}]')
        name, kind = m.check_name(str(v["name"])), str(v.get("type") or "any")
        if kind.removesuffix("[]") not in TYPES:
            raise MacroError(f"unknown type {kind!r}; known: {', '.join(TYPES)}, with [] at the end for a list")
        if any(o["name"] == name for o in out):
            raise MacroError(f"{name} is in memory twice")
        mode = v.get("mode") or ("append" if kind.endswith("[]") else "set")
        if mode not in ("set", "append") or mode == "append" and not kind.endswith("[]"):
            raise MacroError(f"mode of {name} must be set" + (" or append" if kind.endswith("[]") else "; append needs a list"))
        keep = "session" if v.get("keep") == "session" else bool(v.get("keep"))
        if keep == "session" and v.get("value") not in (None, ""):
            raise MacroError(f"{name} lives only until the engine is closed, so it can't have a starting value: that one is saved on disk")
        out.append({"name": name, "type": kind, "mode": mode, "keep": keep,
                    **({"value": v["value"]} if v.get("value") not in (None, "") else {})})
    return out


def scan(x: dict, blocks: dict[str, Block]) -> dict:
    """To samo co flow.scan, ale dla grafu: nazwy, {item} każdej pętli i to, czego brakuje."""
    problems = []
    wired = {tuple(w["to"]) for w in x["wires"]}
    starts = [s for s, _ in m.walk(x["steps"]) if s["block"] == "input"]
    if len(starts) != 1:
        problems.append({"step": starts[1]["id"] if starts else None, "field": None, "text": "a graph needs exactly one input block"})
    if crossed := crossing(x, blocks, x["wires"]):
        problems.append({"step": crossed[0], "field": None, "text": crossed[1]})
    caught = set()
    for step, home in _homes(x):
        if step["block"] == "on_error" and step["args"].get("which", "all") == "all":
            if home in caught:
                problems.append({"step": step["id"], "field": None, "text": "another on_error block already catches these errors"})
            caught.add(home)
    for step, _ in m.walk(x["steps"]):
        block = blocks.get(step["block"])
        if block is None:
            problems.append({"step": step["id"], "field": None, "text": f"block {step['block']} is not installed"})
            continue
        for name, f in block.fields.items():
            if f.required and step["args"].get(name) in (None, "") and (step["id"], f"field.{name}") not in wired:
                problems.append({"step": step["id"], "field": name, "text": f"{name} is empty"})
        for kept in {k for dot in dots(step) if (k := remembers(x, step, dot)) and all(v["name"] != k for v in x["memory"])}:
            problems.append({"step": step["id"], "field": "remember", "text": f"there is no {kept!r} in memory"})
        for name in (p.id.removeprefix("name.") for p in ports(x, block, step) if p.id.startswith("name.") and not p.source):
            if (step["id"], f"name.{name}") not in wired:
                close = difflib.get_close_matches(name, bank(x), 1, 0.8)
                problems.append({"step": step["id"], "field": None, "text": f"{{{name}}} is not in memory and has no line" + (f"; did you mean {{{close[0]}}}?" if close else "")})
        if block.name == "python" and isinstance(step["args"].get("code"), str):
            problems += [{"step": step["id"], "field": "code", "text": text} for text in flow.code_problems(step["args"]["code"])]
        if block.name == "change":
            for name in [step["args"].get("name"), *(r["name"] for r in step.get("rows", []))]:
                if name and all(v["name"] != name for v in x["memory"]):
                    problems.append({"step": step["id"], "field": "name", "text": f"there is no {name!r} in memory"})
        if block.name in ("if", "switch"):
            for w in x["wires"]:
                if w["to"][0] == step["id"] and w["from"][1] == "result.code" and step["id"] in onward(x, w["from"][0]) and not _after_error(x, w["from"][0], step["id"]):
                    problems.append({"step": step["id"], "field": None, "text": "the exit code is always 0 here; lead the error dot of the command to this block"})
    problems += _same_place(x)
    kinds = {v: k for k, v in {"files": "file[]", "rows": "record[]", "list": "any[]"}.items()}
    names = {n: flow.Known(kinds.get(t, "list" if t.endswith("[]") else t if t in flow.KINDS else "any")) for n, t in bank(x).items()}
    return {"names": names, "items": {}, "problems": problems}


def _after_error(x: dict, sid: str, target: str) -> bool:
    return any(w["to"][0] == target or target in onward(x, w["to"][0]) for w in x["wires"] if w["from"] == [sid, "error"]) \
        or any(target in onward(x, s["id"]) for s, _ in m.walk(x["steps"]) if s["block"] == "on_error")


def _same_place(x: dict) -> list[dict]:
    """Dwa pytania, które zapisują się w jednej zmiennej: druga odpowiedź zastąpi pierwszą. Na osobnych drogach to nie przeszkadza."""
    problems, lists = [], {v["name"] for v in x["memory"] if v["type"].endswith("[]")}
    asks = [(s["id"], dot, name) for s, _ in m.walk(x["steps"]) for dot in dots(s) for name in dict.fromkeys(saved_in(x, s, dot)) if name not in lists]
    for i, (sid, _, name) in enumerate(asks):
        if any(other == name and (first == sid or sid in onward(x, first) or first in onward(x, sid)) for first, _, other in asks[:i]):
            problems.append({"step": sid, "field": None, "text": f"two questions save their answers in {name}, so one replaces the other; give each its own variable"})
    return problems


# --- zwykłe makro -> graf --------------------------------------------------

def from_list(x: dict, blocks: dict[str, Block]) -> dict:
    """{steps, wires, memory} tego samego makra. Wyniki trafiają do Pamięci pod dawną nazwą,
    więc {nazwa} w ustawieniach działa bez zmian."""
    kinds = {n: known_type(k.kind) for n, k in flow.scan(x, blocks)["names"].items()}
    wires: list[dict] = []
    names: dict[str, None] = {}
    box = new_id("s")
    asked = "{answer" in json.dumps(x["steps"]) or any("answer" in m.step_refs(s) for s, _ in m.walk(x["steps"]))

    def wire(start: list, end: list) -> None:
        wires.append({"id": new_id(), "from": start, "to": end})

    def keep(sid: str, name: str) -> None:
        names[name] = None
        wires.append({"id": new_id(), "from": [sid, "result"], "to": [box, f"var.{name}"], "type": "any"})

    def chain(steps: list[dict], loose: list[list], frame: str | None, left: int, top: int):
        """Klocki jeden po drugim. Zwraca (klocki, wolne wyjścia, prawy brzeg, dolny brzeg)."""
        out, x0, low = [], left, top + 200
        for old in steps:
            if old["block"] == "break":
                if frame is None:
                    raise MacroError("break works only inside repeat or each")
                for start in loose:
                    wire(start, [frame, "break"])
                loose = []
                continue
            block = blocks.get(old["block"])
            if block is None:
                raise MacroError(f"block {old['block']} is not installed")
            new = {k: json.loads(json.dumps(v)) for k, v in old.items() if k not in ("steps", "else", "save_as", "mark")}
            new.update(x=x0, y=top)
            sid = new["id"]
            out.append(new)
            if old["block"] in ("start", "allow_ahead"):        # stoją obok
                new.update(x=0 if old["block"] == "start" else GAP, y=top - 400)
                if old.get("save_as"):
                    keep(sid, old["save_as"])
                continue
            for start in loose:
                wire(start, [sid, "enter"])
            if old["block"] == "if":
                yes, a, right, bottom = chain(old["steps"], [[sid, "yes"]], frame, x0 + GAP, top)
                no, b, right2, bottom2 = chain(old["else"], [[sid, "no"]], frame, x0 + GAP, bottom + 40 if yes else top)
                out += yes + no
                loose, x0, low = a + b, max(right, right2, x0 + GAP), max(low, bottom, bottom2 if no else 0)
                continue
            if old["block"] in FRAMES:
                new["steps"], ends, right, bottom = chain(old["steps"], [[sid, "each"]], sid, x0 + 130, top + 80)
                for start in ends if new["steps"] else []:
                    wire(start, [sid, "next"])
                new.update(w=max(380, right - x0 + 80), h=bottom - top + 60)
                loose, x0, low = [[sid, "done"], [sid, "broken"]], x0 + new["w"] + 60, max(low, top + new["h"])
                continue
            loose = [[sid, p.id] for p in ports({"params": [], "steps": [new], "wires": [], "memory": []}, block, new)
                     if p.side == "out" and not p.type and p.id != "error"]
            if old.get("save_as"):
                keep(sid, old["save_as"])
            if asked and old["block"] in ("ask", "note"):
                keep(sid, "answer")
            x0 += GAP
        return out, loose, x0, low

    start = {"id": new_id("s"), "block": "input", "args": {}, "x": 0, "y": 0}
    steps, _, _, bottom = chain(x["steps"], [[start["id"], "start"]], None, GAP, 0)
    steps.insert(0, start)
    if names:
        steps.append({"id": box, "block": "memory", "args": {}, "x": 0, "y": bottom + 60})
    params = {p["name"] for p in x["params"]}
    memory = [{"name": n, "type": "any" if n in params else kinds.get(n, "any"), "mode": "set", "keep": False} for n in names]
    return {"steps": steps, "wires": wires, "memory": memory}


def outline_wires(x: dict, step: dict) -> list[str]:
    """Linie klocka dla modelu: „yes->4”, „pattern<-3.result”."""
    out = []
    for w in x["wires"]:
        if w["from"][0] == step["id"] and not w.get("type"):
            out.append(f"{w['from'][1]}->" + (w["to"][1] if w["to"][1] in ("next", "break") else str(m.number_of(x, w["to"][0]))))
        elif w["to"][0] == step["id"] and w.get("type"):
            out.append(f"{w['to'][1].split('.', 1)[-1]}<-{m.number_of(x, w['from'][0])}.{w['from'][1]}")
    return out
