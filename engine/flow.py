"""
engine/flow.py — co klocki sobie przekazują.

Każdy klocek mówi, co daje (Gives), a pole ma typ, więc jeszcze przed startem
wiadomo, które wyniki pasują do pola i czego w makrze brakuje.
"""

from dataclasses import dataclass, field
from typing import Any

from engine import macros as m
from engine import pycode
from engine.blocks import Block

# rodzaj wyniku -> nazwa dla modelu; polskie nazwy ma okno
KINDS = {"text": "text", "number": "a number", "file": "a path", "files": "a list of paths", "list": "a list",
         "rows": "a list of records", "record": "a record", "yes_no": "yes or no", "pattern": "a pattern", "any": "anything"}
# typ pola -> rodzaje, które przyjmie jako całe {nazwa}; pola spoza listy to tekst i przyjmą wszystko
FITS = {"number": ("number", "text"), "list": ("list", "files", "rows", "text", "file", "record"), "files": ("files", "file", "list", "text"),
        "folder": ("file", "text"), "file": ("file", "text"), "new_file": ("file", "text"), "flag": ("text",), "choice": ("text",),
        "chapters": ("text", "number"), "database": ("file", "text"), "table": ("text",), "new_table": ("text",), "model": ("text",),
        "window": ("text",), "pattern": ("pattern",)}
# które z nich pokazać w oknie na górze
BEST = {"number": ("number",), "list": ("files", "list", "rows"), "files": ("files", "file"), "folder": ("file",), "file": ("file",),
        "new_file": ("file",), "text": ("text", "number"), "page_element": ("text",), "read_element": ("text",), "long": ("text",), "database": ("file",), "pattern": ("pattern",)}
NEEDS = {"number": "a number", "list": "a list", "files": "a list of paths", "folder": "a path", "file": "a path", "new_file": "a path",
         "database": "a path", "chapters": "chapter numbers", "pattern": "a pattern"}


@dataclass(frozen=True)
class Known:
    kind: str = "any"
    fields: dict[str, tuple[str, str]] | None = field(default=None)     # nazwa -> (etykieta, rodzaj); None = nie wiadomo jakie

    def view(self) -> dict:
        return {"kind": self.kind, "fields": [[k, label, kind] for k, (label, kind) in (self.fields or {}).items()]}


def result(block: Block, args: dict, names: dict[str, Known]) -> Known | None:
    """Co da ten krok z takimi ustawieniami."""
    if block.gives is None:
        return None
    if block.name == "set":
        value = args.get("value")
        ref = m.whole_ref(value)
        return _dig(ref, names)[0] if ref else _of(value)
    if args.get("answer") == "fields":
        options = args.get("options") or []
        wanted = options if isinstance(options, list) else str(options).splitlines()
        return Known("record", None if m.has_ref(options) else {str(o).strip(): (str(o).strip(), "text") for o in wanted if str(o).strip()})
    return Known(block.result_kind(args), dict(block.outputs) or None)


def _of(value: Any) -> Known:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Known("number")
    if isinstance(value, dict):
        return Known("record", {str(k): (str(k), _of(v).kind) for k, v in value.items()})
    if isinstance(value, list):
        return Known("rows" if value and all(isinstance(v, dict) for v in value) else "list")
    return Known("text")


def _item(source: Any, names: dict[str, Known]) -> Known:
    """{item} w pętli po takiej liście."""
    ref = m.whole_ref(source)
    known = _dig(ref, names)[0] if ref else _of(source)
    return Known({"files": "file", "rows": "record", "text": "text"}.get(known.kind, "any"))


def _dig(ref: str, names: dict[str, Known]) -> tuple[Known, str | None]:
    """{nazwa.pole} -> (co to jest, problem)."""
    name, *rest = ref.split(".")
    known = names.get(name, Known())
    if not rest or known.kind == "any":
        return (known if not rest else Known()), None
    if known.kind in ("list", "files", "rows"):
        return Known(), None if rest[0].isdigit() else f"{{{name}}} is {KINDS[known.kind]}; use an each block and {{item.{rest[0]}}}"
    if known.kind != "record":
        return Known(), f"{{{name}}} is {KINDS[known.kind]}, it has no fields"
    if known.fields is None:
        return Known(), None
    if rest[0] not in known.fields:
        return Known(), f"{{{name}}} has no field {rest[0]!r}; it has: {', '.join(known.fields)}"
    return Known(known.fields[rest[0]][1]) if len(rest) == 1 else Known(), None


def scan(macro: dict, blocks: dict[str, Block]) -> dict:
    """{names, items, problems}: wyniki po nazwie, {item} każdej pętli i to, co nie zadziała."""
    if "wires" in macro:
        from engine import graph
        return graph.scan(macro, blocks)
    names = {p["name"]: _of(p["value"]) for p in macro["params"]}
    items: dict[str, Known] = {}
    problems: list[dict] = []
    later = {s["save_as"]: n for n, (s, _) in enumerate(m.walk(macro["steps"]), 1) if s.get("save_as")}

    def visit(steps: list[dict], loops: dict[str, Known]) -> None:
        for step in steps:
            block = blocks.get(step["block"])
            if block is None:
                problems.append({"step": step["id"], "field": None, "text": f"block {step['block']} is not installed"})
                continue
            here = {**names, **loops}
            for name, value in step["args"].items():
                if name in block.fields:
                    for text in _check(block.fields[name].type, value, here, later, bool(loops)):
                        problems.append({"step": step["id"], "field": name, "text": text})
            if step["block"] == "if":
                for name in ("left", "right"):
                    ref = m.whole_ref(step["args"].get(name))
                    if ref and ref in here and here[ref].kind == "pattern":
                        problems.append({"step": step["id"], "field": name, "text":
                                         f"{{{ref}}} is a remembered look, not an answer; compare the result of recognize with yes"})
            if step["block"] in ("ask", "note"):
                names["answer"] = Known("text")
            inner = dict(loops)
            if step["block"] in ("each", "repeat"):
                inner["i"] = Known("number")
            if step["block"] == "each":
                items[step["id"]] = inner["item"] = _item(step["args"].get("list"), here)
            for branch in ("steps", "else"):
                visit(step.get(branch) or [], inner)
            if step.get("save_as"):
                names[step["save_as"]] = result(block, step["args"], here) or Known()

    visit(macro["steps"], {})
    return {"names": names, "items": items, "problems": problems}


def _check(kind: str, value: Any, names: dict[str, Known], later: dict[str, int], looped: bool):
    if kind == "bash" and isinstance(value, str):
        for name in m.bash_unknown(value, set(names)):
            yield _missing(name, later)
        return
    if kind == "python" and isinstance(value, str):
        yield from code_problems(value)
        for name in pycode.inputs(value):
            if name not in names and (name not in later or not looped):
                yield _missing(name, later)
        return
    for ref in m.refs(value):
        name = ref.split(".")[0]
        if name not in names:
            if name not in later or not looped:         # w pętli wynik mógł zostać z poprzedniego obrotu
                yield _missing(name, later)
            continue
        if problem := _dig(ref, names)[1]:
            yield problem
    if ref := m.whole_ref(value):
        known = _dig(ref, names)[0]
        if ref.split(".")[0] in names and known.kind != "any" and kind in FITS and known.kind not in FITS[kind]:
            yield f"{{{ref}}} is {KINDS[known.kind]}, but this needs {NEEDS.get(kind, 'text')}"


def code_problems(code: str) -> list[str]:
    wrong = pycode.problem(code)
    return [wrong] if wrong else [f"the code uses {n}, but doesn't import it; add a first line: import {n}" for n in pycode.lost_imports(code)] + \
        [undeclared(n) for n in pycode.undeclared(code)]


def undeclared(name: str) -> str:
    return f"the code uses {name}, but there is no such node_input; put a text in quotes, or add at the top: node_input any {name}"


def _missing(name: str, later: dict[str, int]) -> str:
    return f"{{{name}}} is given only later, in step {later[name]}" if name in later else f"nothing earlier in the macro gives {{{name}}}"


def default_name(block: Block, taken: set[str]) -> str | None:
    if block.gives is None or not block.gives.auto:
        return None
    name, n = block.gives.name, 2
    while name in taken:
        name, n = f"{block.gives.name}{n}", n + 1
    return name
