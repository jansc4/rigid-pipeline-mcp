"""
engine/ports.py — wejścia i wyjścia klocka: jeden standard dla wszystkich.

Klocek deklaruje tylko config (engine/blocks.py), a ta funkcja robi z niego
kropki. Okno rysuje je bez własnej wiedzy o klockach, a silnik chodzi po tych samych.

Kolejność (type = ""):  enter, wyjścia z configu (domyślnie ok) i error; w ramce pętli
                        each w środku na początku, next i break w środku na końcu.
Dane wchodzą:           field.<pole>, name.<nazwa> dla nieznanego {nazwa} w treści,
                        row.<wiersz> klocka „Wynik”, var.<zmienna> klocka „Pamięć”,
                        arg.<parametr> klocka „Makro”.
Dane wychodzą:          result i result.<pole>, item oraz i w ramce, param.<nazwa>, var.<zmienna>.

Typy: text, number, yes_no, file, image, element, pattern, record, any; [] na końcu to lista.
"""

from dataclasses import asdict, dataclass

from engine import macros as m
from engine import pycode
from engine.blocks import Block

TYPES = ("text", "number", "yes_no", "file", "image", "element", "pattern", "record", "any")
FROM_KIND = {"files": "file[]", "list": "any[]", "rows": "record[]"}        # rodzaje z Gives
FROM_FIELD = {"number": "number", "flag": "yes_no", "list": "any[]", "files": "file[]", "folder": "file", "file": "file", "new_file": "file",
              "database": "file", "spot": "element", "patch": "image", "pattern": "pattern", "filter": "any[]", "mapping": "any[]"}
SETTINGS = ("choice", "flag", "patch", "model", "filter", "mapping", "sql", "bash", "python", "chapters", "macro", "values", "network", "layouts")     # samo ustawienie, bez kropki
LABELS = {"ok": "dalej", "error": "błąd", "enter": "wejście", "each": "obrót", "next": "następny", "break": "przerwij",
          "item": "element", "i": "numer", "other": "inne", "yes": "tak", "no": "nie"}
FRAMES = ("repeat", "each")


@dataclass(frozen=True)
class Port:
    id: str
    side: str               # in | out
    type: str = ""          # puste = kolejność
    label: str = ""
    inner: bool = False     # kropka po wewnętrznej stronie ramki
    source: str = ""        # skąd {nazwa} ma wartość bez linii: memory | param

    def view(self) -> dict:
        return {**asdict(self), "label": self.label or LABELS.get(self.id, self.id)}


def is_graph(x: dict) -> bool:
    return "wires" in x


def known_type(kind: str) -> str:
    return FROM_KIND.get(kind, kind)


def value_type(value) -> str:
    if isinstance(value, bool):
        return "yes_no"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "record[]" if value and all(isinstance(v, dict) for v in value) else "any[]"
    return "record" if isinstance(value, dict) else "text"


def bank(x: dict) -> dict[str, str]:
    """Nazwy, których można użyć jako {nazwa} w całym makrze: parametry i Pamięć."""
    return {**{p["name"]: p.get("type") or value_type(p["value"]) for p in x["params"]}, **{v["name"]: v["type"] for v in x.get("memory", [])}}


def holes(x: dict, block: Block, step: dict) -> list[str]:
    """{nazwy} użyte w ustawieniach: każda ma własną kropkę. Te z Pamięci i z parametrów mają wartość także bez linii."""
    known = set()
    own = bank(x)
    if any(m.find(x, a)["block"] in FRAMES for a in m.ancestors(x, step["id"])):
        known |= {"i", "item"}
    found: dict[str, None] = {}
    for name, value in step["args"].items():
        if name not in block.fields:
            continue
        used = pycode.inputs(pycode.shape(step)) if block.fields[name].type == "python" else m.bash_unknown(value, known) if block.fields[name].type == "bash" and isinstance(value, str) else \
            [r.split(".")[0] for r in m.refs(value)]
        # klocek „Makro” pokazuje już swoje wartości przy parametrach
        found.update(dict.fromkeys(n for n in used if n not in known and not (n in own and block.fields[name].type == "values")))
    return list(found)


def exits(block: Block, step: dict) -> list[Port]:
    """Którędy makro może wyjść z klocka; nazwa wyjścia to zwykle jego wynik."""
    rows = [Port(f"case.{r['name']}", "out", "", r["name"]) for r in step.get("rows", [])]
    if block.pure or block.name in ("memory", "result", "start"):
        return []
    if block.own_rows == "cases":
        return rows + [Port(name, "out", "", label) for name, label in block.exits.items()]
    answer = step["args"].get("answer", block.fields["answer"].default) if "answer" in block.fields else None
    options = step["args"].get(block.ways or "options") or []
    fixed = isinstance(options, list) and bool(options) and not any(m.has_ref(o) for o in options)
    if answer == "yes_no":
        out = [Port("yes", "out"), Port("no", "out")]
    elif answer == "one_of" and fixed:
        out = _cases(options)
    elif block.ways:                    # lista z linii: nie wiadomo, jakie będą wyjścia, więc jest jedno wspólne
        out = (_cases(options) if fixed else [Port("ok", "out")]) + [Port(name, "out", "", label) for name, label in block.exits.items()]
    else:
        out = [Port(name, "out", "", label) for name, label in (block.exits or {"ok": LABELS["ok"]}).items()]
    if block.name == "python":
        out += [Port(f"case.{n}", "out", "", n) for n in pycode.head(pycode.shape(step)).exits]
    return out + ([Port("error", "out")] if block.run or block.name == "macro" else [])


def _cases(options: list) -> list[Port]:
    return [Port(f"case.{o}", "out", "", o) for o in dict.fromkeys(str(o).strip() for o in options) if o]


def main_exit(ways: list[Port]) -> Port:
    """Wyjście, za którym makro idzie dalej, gdy nikt nie wskazał innego."""
    return next((p for p in ways if p.id == "all"), ways[0])


def ports(x: dict, block: Block, step: dict) -> list[Port]:
    args, out = step["args"], []
    if block.name == "memory":
        shown = args.get("show") or [v["name"] for v in x["memory"]]
        return [Port(f"var.{v['name']}", side, v["type"], v["name"]) for v in x["memory"] if v["name"] in shown for side in ("in", "out")] + [Port("var.+", "in", "any", "nowa zmienna")]
    if not block.pure and block.name not in ("input", "start"):
        out.append(Port("enter", "in"))
    out += exits(block, step)
    if block.name == "input":
        out += [Port(f"param.{p['name']}", "out", bank({"params": [p]})[p["name"]], p["name"]) for p in x["params"]]
    if block.name in FRAMES:
        out += [Port("each", "out", inner=True), Port("next", "in", inner=True), Port("break", "in", inner=True), Port("i", "out", "number", inner=True)]
        if block.name == "each":
            out.append(Port("item", "out", item_type(x, step), inner=True))
    for name, f in block.fields.items():
        if f.type not in SETTINGS and not f.advanced and not f.graph_only and block.name != "start":       # „Start” musi znać ustawienia, zanim makro ruszy
            out.append(Port(f"field.{name}", "in", f.takes or FROM_FIELD.get(f.type, "text"), f.label))
    params = {p["name"] for p in x["params"]}
    typed = {n: pycode.TYPES[t] for n, t in pycode.head(pycode.shape(step)).inputs} if block.name == "python" else {}
    out += [Port(f"name.{n}", "in", typed.get(n, "any"), n, source="param" if n in params else "memory" if n in bank(x) else "") for n in holes(x, block, step)]
    if block.own_rows in ("values", "changes"):
        out += [Port(f"row.{r['name']}", "in", "any", r["name"]) for r in step.get("rows", [])]
    if block.name == "macro":
        face = step.get("face") or {"params": [], "results": []}
        wired = {w["to"][1].removeprefix("arg."): None for w in x["wires"] if w["to"][0] == step["id"]}      # wartość z linii poznamy dopiero w pracy
        values = {**{p["name"]: p.get("value") for p in face["params"]}, **args.get("values", {}), **wired}
        out += [Port(f"arg.{p['name']}", "in", p["type"], p["name"]) for p in face["params"] if m.needed(p, [], values)]
        out += [Port(f"result.{r['name']}", "out", r["type"], r["name"]) for r in face["results"]]
    if block.gives:
        out.append(Port("result", "out", known_type(block.result_kind(args)), "komunikat" if block.name == "on_error" else "całość" if any(name == "wynik" for name, _ in block.outputs.values()) else "wynik"))
        out += [Port(f"result.{k}", "out", known_type(kind), label) for k, (label, kind) in block.outputs.items()]
    if block.name == "python":
        out += [Port(f"result.{k}", "out", kind, k) for k, kind in pycode.gives(pycode.shape(step)).items()]
    if block.own_rows == "questions":
        out += [Port(f"result.{r['name']}", "out", {"number": "number", "path": "file"}.get(r.get("answer"), "text"), r["name"]) for r in step.get("rows", [])]
    return out


def item_type(x: dict, step: dict) -> str:
    """Typ {item}: element listy, która wchodzi do ramki. Bez zaglądania w klocki dalej niż o jedną linię."""
    value = step["args"].get("list")
    ref = m.whole_ref(value)
    source = next((w["from"] for w in x["wires"] if w["to"] == [step["id"], "field.list"]), None)
    kind = "any"
    if source:
        kind = next((w["type"] for w in x["wires"] if w["from"] == source and w.get("type")), "any")
    elif ref:
        kind = bank(x).get(ref, "any")
    elif value is not None:
        kind = value_type(value)
    return kind.removesuffix("[]")


def fits(given: str, wanted: str) -> bool:
    if wanted == given or "any" in (given, wanted):
        return True
    if wanted.endswith("[]"):
        one = wanted.removesuffix("[]")
        return one == "any" or given == "any[]" or not given.endswith("[]") and fits(given, one)
    return wanted == "text" and given in ("number", "yes_no", "file")
