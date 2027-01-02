"""
engine/macros.py — makro jako drzewo kroków: szukanie, numeracja,
podstawianie {nazw}, sprawdzanie i zapis na dysku.

Krok: {"id", "block", "title"?, "args", "save_as"?, "steps"?, "else"?, "mark"?}
Numery kroków (1, 2, 3…) liczymy z góry na dół razem z zagnieżdżonymi;
widzą je i człowiek, i model. id jest stałe, numer zmienia się po edycji.
"""

import json
import re
import secrets
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from engine import pycode
from engine.blocks import Block

NAME = re.compile(r"[^\W\d]\w*")
_REF = re.compile(r"\{\{|\}\}|\{([^\W\d]\w*(?:\.[\w-]+)*)\}")


class MacroError(ValueError):
    """Błąd, który można poprawić: treść trafia do modelu i do okna."""


# --- drzewo ---------------------------------------------------------------

def walk(steps: list[dict], depth: int = 0) -> Iterator[tuple[dict, int]]:
    for step in steps:
        yield step, depth
        for branch in ("steps", "else"):
            yield from walk(step.get(branch, []), depth + 1)


def locate(steps: list[dict], sid: str, parent: tuple[str, str] | None = None):
    """(lista, indeks, (id rodzica, gałąź) albo None) dla kroku o tym id."""
    for i, step in enumerate(steps):
        if step["id"] == sid:
            return steps, i, parent
        for branch in ("steps", "else"):
            if branch in step and (found := locate(step[branch], sid, (step["id"], branch))):
                return found
    return None


def find(macro: dict, sid: str) -> dict:
    where = locate(macro["steps"], sid)
    return where[0][where[1]]


def container(macro: dict, inside: tuple[str, str] | list | None) -> list[dict]:
    return macro["steps"] if inside is None else find(macro, inside[0])[inside[1]]


def ancestors(macro: dict, sid: str) -> list[str]:
    out = []
    where = locate(macro["steps"], sid)
    while where and where[2]:
        out.append(where[2][0])
        where = locate(macro["steps"], where[2][0])
    return out


def number_of(macro: dict, sid: str) -> int:
    return next((n for n, (s, _) in enumerate(walk(macro["steps"]), 1) if s["id"] == sid), 0)


def step_id(macro: dict, ref: Any) -> str:
    """Numer kroku (3 albo "3") lub jego id -> id."""
    every = [s["id"] for s, _ in walk(macro["steps"])]
    if str(ref) in every:
        return str(ref)
    if str(ref).isdigit() and 1 <= int(ref) <= len(every):
        return every[int(ref) - 1]
    raise MacroError(f"no step {ref}; this macro has {len(every)} steps" if every else "this macro has no steps yet")


# --- podstawianie {nazw} --------------------------------------------------

class _Unknown(MacroError):
    def __init__(self, name: str, names: dict):
        super().__init__(f"nothing is saved as {{{name}}} (known: {', '.join(sorted(names)) or 'none yet'}); "
                         "for a literal brace write {{")
        self.name = name


class _Any(dict):
    """Udaje wynik z dowolnymi polami, gdy sprawdzamy same nazwy."""

    def __contains__(self, key) -> bool:
        return True

    def __missing__(self, key):
        return _Any()


def get_path(value: Any, path: list[str]) -> Any:
    for part in path:
        try:
            value = value[int(part)] if isinstance(value, (list, tuple)) else value[part]
        except (KeyError, IndexError, TypeError, ValueError):
            raise MacroError(f"there is no '{part}' in {json.dumps(value, ensure_ascii=False, default=str)[:120]}") from None
    return value


def fill(value: Any, names: dict[str, Any]) -> Any:
    """'{nazwa}' albo '{nazwa.pole}' -> wartość. Samo '{nazwa}' zachowuje typ,
    '{{' i '}}' to zwykłe nawiasy."""
    if isinstance(value, dict):
        return {k: fill(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, names) for v in value]
    if not isinstance(value, str):
        return value

    def lookup(path: str) -> Any:
        name, *rest = path.split(".")
        if name not in names:
            raise _Unknown(name, names)
        return get_path(names[name], rest)

    if (whole := _REF.fullmatch(value)) and whole[1]:
        return lookup(whole[1])

    def one(match: re.Match) -> str:
        if not match[1]:
            return match[0][0]
        found = lookup(match[1])
        return found if isinstance(found, str) else json.dumps(found, ensure_ascii=False, default=str)

    return _REF.sub(one, value)


def whole_ref(value: Any) -> str | None:
    """'{pliki}' -> 'pliki'; None, gdy to nie jest samo odwołanie."""
    match = _REF.fullmatch(value.strip()) if isinstance(value, str) else None
    return match[1] if match else None


def refs(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [r for v in value.values() for r in refs(v)]
    if isinstance(value, list):
        return [r for v in value for r in refs(v)]
    return [match[1] for match in _REF.finditer(value) if match[1]] if isinstance(value, str) else []


def rename_refs(value: Any, renamed: dict[str, str]) -> Any:
    """{stara} i {stara.pole} -> {nowa}, {nowa.pole}."""
    if isinstance(value, dict):
        return {k: rename_refs(v, renamed) for k, v in value.items()}
    if isinstance(value, list):
        return [rename_refs(v, renamed) for v in value]
    if not isinstance(value, str):
        return value
    return _REF.sub(lambda t: "{" + ".".join([renamed.get(p[0], p[0]), *p[1:]]) + "}" if t[1] and (p := t[1].split(".")) else t[0], value)


def has_ref(value: Any) -> bool:
    return isinstance(value, str) and any(m[1] for m in _REF.finditer(value))


# --- sprawdzanie ----------------------------------------------------------

LINES = ("filter", "mapping")


def _lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def bind_sql(query: str, names: dict[str, Any]) -> tuple[str, list]:
    """{nazwa} w SQL -> parametr, więc treść nie może zmienić polecenia. W apostrofach
    ('%{x}%') skleja tekst: ('%' || ? || '%')."""
    values: list = []

    def bind(match: re.Match) -> str:
        if not match[1]:
            return match[0][0]
        value = fill(match[0], names)
        values.append(value if value is None or isinstance(value, (str, int, float)) else json.dumps(value, ensure_ascii=False))
        return "?"

    def quoted(literal: str) -> str:
        if not has_ref(literal):
            return _REF.sub(lambda m: m[0][0], literal)
        parts, at = [], 1
        for match in _REF.finditer(literal):
            if match[1]:
                parts += [f"'{literal[at:match.start()]}'"] if match.start() > at else []
                parts.append(bind(match))
                at = match.end()
        parts += [f"'{literal[at:-1]}'"] if at < len(literal) - 1 else []
        return parts[0] if len(parts) == 1 else f"({' || '.join(parts)})"

    pieces = re.split(r"('(?:[^']|'')*')", query)
    return "".join(quoted(p) if n % 2 else _REF.sub(bind, p) for n, p in enumerate(pieces)), values


@dataclass(frozen=True)
class Bash:
    """Komenda po podstawieniu. fixed: wartości są tylko danymi, więc zgoda na samą treść wystarczy."""
    raw: str
    script: str
    env: dict[str, str]
    values: dict[str, str]
    fixed: bool


# miejsca, w których wartość może stać się kodem mimo cudzysłowów: programy, które same coś
# interpretują, przełączniki -c i -e oraz interpreter czytający polecenia z wejścia
_INTERPRETS = re.compile(r"\b(eval|source|exec|[gm]?awk|sed|perl|ssh|xargs|find|sqlite3|psql|parallel|env)\b|\s-\w*[ce]\b|--eval"
                         r"|(^|[\s;&|(/])(ba|z|da|k)?(sh|python[\d.]*|node|ruby|php)\s*($|[\n;&|)<\"'{-])|(^|[;&|]\s*)\.\s", re.M)
_COMMAND_PLACE = re.compile(r"(^|[;&|(\n`{!]|\b(then|do|else|if|while|until|time|nohup|command)\s)\s*(\w+=\S*\s+)*$")
_HEREDOC = re.compile(r"(?<!<)<<-?\s*['\"\\]?[A-Za-z_]")


def bind_bash(raw: str, names: dict[str, Any]) -> Bash:
    """{nazwa} -> zmienna środowiska w cudzysłowie, więc żadna treść nie rozbije komendy.
    ${NAZWA} i inne nawiasy basha zostają bez zmian, {{nazwa}} to zwykłe {nazwa}."""
    env: dict[str, str] = {}
    values: dict[str, str] = {}
    fixed, out, i = not _INTERPRETS.search(raw), "", 0
    inside = [""]                       # "" zwykły tekst, "'" i '"' cytaty, "(" wnętrze $( ) albo ( )
    while i < len(raw):
        c, state = raw[i], inside[-1]
        if literal := re.compile(r"\{(\{[^\W\d][\w.-]*\})\}").match(raw, i):
            out, i = out + literal[1], literal.end()
            continue
        match = _REF.match(raw, i) if c == "{" and not out.endswith("$") else None
        if match and match[1] and (state != "'" or match[1].split(".")[0] in names):
            value = fill(match[0], names)
            value = "" if value is None else value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if "\0" in value or len(value.encode()) > 120_000:
                raise MacroError(f"{match[0]} is too long for a command; put it in input or save it to a file")
            values[match[1]] = value
            name = f"RP_{list(values).index(match[1]) + 1}"
            env[name] = value
            fixed = fixed and state != "'" and not _COMMAND_PLACE.search(out)
            out += f"${{{name}}}" if state == '"' else f"'\"${{{name}}}\"'" if state == "'" else f'"${{{name}}}"'
            i = match.end()
            continue
        if c == "\\" and state != "'":
            out, i = out + raw[i:i + 2], i + 2
            continue
        if state == "'":
            if c == "'":
                inside.pop()
        elif c == '"':
            inside.pop() if state == '"' else inside.append('"')
        elif c == "'" and state != '"':
            inside.append("'")
        elif c == "(" and (state != '"' or out.endswith("$")):
            inside.append("(")
        elif c == ")" and state == "(":
            inside.pop()
        out, i = out + c, i + 1
    if values and _HEREDOC.search(raw):
        raise MacroError("a heredoc can't hold {name}; put the text in input, the command reads it from stdin")
    return Bash(raw, out, env, values, fixed)


def bash_unknown(raw: str, known: set[str]) -> list[str]:
    """Nazwy w komendzie, których nikt nie zapisał. Pola wyników nie są tu sprawdzane."""
    missing: list[str] = []
    while True:
        try:
            bind_bash(raw, {name: _Any() for name in [*known, *missing]})
            return missing
        except _Unknown as e:
            missing.append(e.name)
        except MacroError:
            return missing


@dataclass(frozen=True)
class Code:
    """Kod Pythona z wartościami swoich wejść. lost: moduły użyte bez importu."""
    raw: str
    values: dict[str, Any]
    lost: tuple[str, ...]


def bind_python(raw: str, names: dict[str, Any]) -> Code:
    values = {}
    for name in pycode.inputs(raw):
        if name not in names:
            raise MacroError(f"the code uses {name}, but nothing gives it a value (known: {', '.join(sorted(names)) or 'none yet'})")
        values[name] = names[name]
    return Code(raw, values, pycode.lost_imports(raw))


def step_refs(step: dict) -> list[str]:
    """Wszystkie {nazwy} klocka i jego wierszy, a w kodzie Pythona jego wejścia."""
    if step["block"] == "python":
        return [*pycode.inputs(step["args"].get("code")), *refs({k: v for k, v in step["args"].items() if k != "code"})]
    return refs([step["args"], step.get("rows", [])])


def rename_step(step: dict, renamed: dict[str, str]) -> None:
    code = step["args"].get("code") if step["block"] == "python" else None
    step["args"] = {k: rename_refs(v, renamed) for k, v in step["args"].items()}
    if isinstance(code, str):
        step["args"]["code"] = pycode.rename(code, renamed)
    for row in step.get("rows", []):
        if "value" in row:
            row["value"] = rename_refs(row["value"], renamed)


def convert(name: str, field, value: Any) -> Any:
    """Wartość po podstawieniu -> typ pola."""
    if field.type == "number" and not isinstance(value, (int, float)):
        try:
            number = float(str(value).replace(",", "."))
        except ValueError:
            raise MacroError(f"{name} must be a number, got {str(value)[:60]!r}") from None
        return int(number) if number.is_integer() else number
    if field.type == "flag" and not isinstance(value, bool):
        known = {"true": True, "yes": True, "tak": True, "1": True, "false": False, "no": False, "nie": False, "0": False}
        if str(value).strip().lower() not in known:
            raise MacroError(f"{name} must be true or false, got {str(value)[:60]!r}")
        return known[str(value).strip().lower()]
    if field.type == "spot" and value not in (None, "") and not (isinstance(value, dict) and {"anchor", "place"} & set(value)):
        raise MacroError(f"{name} must point at an element of the last picture, got {str(value)[:60]!r}")
    if field.type == "patch" and (field.required or value not in (None, "")) and not (isinstance(value, dict) and "anchor" in value):
        raise MacroError(f"{name} must be a frame on the last picture, got {str(value)[:60]!r}")
    if field.type == "pattern" and not (isinstance(value, dict) and "pattern" in value):
        raise MacroError(f"{name} must be the result of a pattern block, such as {{wzorzec}}, got {str(value)[:60]!r}")
    if field.type == "values" and not isinstance(value, dict):
        raise MacroError(f"{name} must look like {{\"count\": 10}}, got {str(value)[:60]!r}")
    if field.type == "window" and not (isinstance(value, str) or isinstance(value, dict) and isinstance(value.get("name"), str)):
        raise MacroError(f"{name} must be a part of the window's title, got {str(value)[:60]!r}")
    if field.type in LINES and isinstance(value, str):
        return _lines(value)
    if field.type in ("list", "files") and not isinstance(value, list):
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                parsed = None
            return parsed if isinstance(parsed, list) else [line for line in value.splitlines() if line.strip()]
        if isinstance(value, dict):
            return [value]              # pojedynczy wynik to lista z jedną pozycją
        raise MacroError(f"{name} must be a list, got {type(value).__name__}")
    if field.type == "choice" and value not in (known := [c for c, _ in field.choices]):
        raise MacroError(f"{name} must be one of {', '.join(known)}; got {str(value)[:60]!r}")
    return value


def check_args(block: Block, args: dict, partial: bool = False) -> dict:
    """Błędy widoczne od razu przy edycji. Zwraca args bez pustych braków.
    partial: w grafie puste pole może jeszcze dostać linię, więc sprawdza je dopiero uruchomienie."""
    if not isinstance(args, dict):
        raise MacroError("args must be an object, e.g. {\"seconds\": 2}")
    takes = ", ".join(block.fields) or "nothing"
    if extra := set(args) - set(block.fields):
        raise MacroError(f"{block.name} has no {', '.join(sorted(extra))}; it takes: {takes}")
    if partial:
        args = {n: v for n, v in args.items() if v not in (None, "")}
    elif missing := [n for n, f in block.fields.items() if f.required and args.get(n) in (None, "")]:
        raise MacroError(f"{block.name} needs {', '.join(missing)}; it takes: {takes}")
    # lista warunków dzielona już teraz: podstawiony później tekst nie dopisze własnego warunku
    args = {n: [f"{k} = {v}" for k, v in a.items()] if block.fields[n].type in LINES and isinstance(a, dict)
            else _lines(a) if block.fields[n].type in LINES and isinstance(a, str) else a for n, a in args.items()}
    for name, value in args.items():
        if not has_ref(value) and (block.fields[name].required or value not in (None, "")):
            convert(name, block.fields[name], value)
    return dict(args)


def check_name(name: str) -> str:
    name = name.strip().strip("{}")
    if not NAME.fullmatch(name):
        raise MacroError(f"{name!r} can't be used as a name: use letters, digits and _, starting with a letter")
    if name in ("i", "item"):
        raise MacroError(f"{name!r} is reserved for loops")
    return name


def check_params(params: Any) -> list[dict]:
    """Przyjmuje {"ile": 10} albo [{"name": "ile", "value": 10}]."""
    if isinstance(params, dict):
        params = [{"name": k, "value": v} for k, v in params.items()]
    out = []
    for p in params or []:
        if not isinstance(p, dict) or "name" not in p:
            raise MacroError('params look like {"count": 10}')
        name = check_name(str(p["name"]))
        if any(o["name"] == name for o in out):
            raise MacroError(f"parameter {name} is given twice")
        out.append({"name": name, "value": p.get("value", ""), **_param_extras(p)})
    known = {o["name"]: o for o in out}
    for o in out:
        for other, values in o.get("when", {}).items():
            if other == o["name"] or not known.get(other, {}).get("choices"):
                raise MacroError(f"{o['name']} can depend only on another parameter with choices, not on {other}")
            o["when"][other] = [v for v in values if v in known[other]["choices"]]
    return out


def _param_extras(p: dict) -> dict:
    """Typ, lista do wyboru i warunek pokazania: przydają się, gdy makro jest klockiem w innym makrze."""
    from engine.ports import TYPES
    out: dict[str, Any] = {}
    if p.get("type"):
        if str(p["type"]).removesuffix("[]") not in TYPES:
            raise MacroError(f"unknown type {p['type']!r}; known: {', '.join(TYPES)}, with [] at the end for a list")
        out["type"] = str(p["type"])
    if p.get("choices"):
        if not isinstance(p["choices"], list):
            raise MacroError("choices must be a list")
        out["choices"] = list(dict.fromkeys(str(c).strip() for c in p["choices"] if str(c).strip()))
    if p.get("when"):
        if not isinstance(p["when"], dict) or not all(isinstance(v, list) for v in p["when"].values()):
            raise MacroError('when looks like {"command": ["open", "save"]}')
        out["when"] = {str(k): [str(v) for v in vs] for k, vs in p["when"].items()}
    return out


def needed(param: dict, params: list[dict], values: dict) -> bool:
    """Czy ten parametr dotyczy wybranej komendy. Nie wiadomo, dopóki komenda przychodzi z zewnątrz: wtedy tak."""
    start = {p["name"]: p.get("value") for p in params}
    now = {name: values.get(name, start.get(name)) for name in param.get("when", {})}
    return all(v is None or has_ref(v) or str(v) in param["when"][name] for name, v in now.items())


# wiersze, z którymi klocek zaczyna, żeby od razu miał wyjścia
ROWS = {"together": ["1", "2"], "ask_way": ["Tak", "Nie"]}


def new_step(blocks: dict[str, Block], raw: dict, graph: bool = False) -> dict:
    """Krok od modelu albo z okna -> sprawdzony krok z id (razem z zagnieżdżonymi)."""
    if not isinstance(raw, dict) or not raw.get("block"):
        raise MacroError('a step looks like {"block": "wait", "args": {"seconds": 2}}')
    block = blocks.get(raw["block"])
    if block is None:
        raise MacroError(f"unknown block {raw['block']!r}; known: {', '.join(blocks)}")
    if block.graph_only and not graph or block.name == "break" and graph:
        raise MacroError(f"{block.name} works only in a graph" if block.graph_only else "in a graph draw a line to the break dot of the loop")
    if extra := set(raw) - {"id", "block", "title", "args", "save_as", "steps", "else", "mark", *(PLACE if graph else ())}:
        raise MacroError(f"unknown {', '.join(sorted(extra))} in step {block.name}; "
                         "block settings go in args")
    step = {"id": "s" + secrets.token_hex(4), "block": block.name, "args": check_args(block, raw.get("args") or {}, graph)}
    if graph:
        return _placed(blocks, block, step, raw)
    if raw.get("title"):
        step["title"] = str(raw["title"])
    if raw.get("save_as"):
        step["save_as"] = check_name(str(raw["save_as"]))
    for branch in ("steps", "else"):
        if branch in block.branches:
            step[branch] = [new_step(blocks, s) for s in raw.get(branch) or []]
        elif raw.get(branch):
            raise MacroError(f"{block.name} can't have steps inside" if branch == "steps"
                             else f"{block.name} has no else branch")
    return step


PLACE = ("x", "y", "w", "h", "rows")        # to, co klocek ma tylko w grafie


def _placed(blocks: dict[str, Block], block: Block, step: dict, raw: dict) -> dict:
    """Klocek grafu: miejsce, wiersze, a w ramce pętli klocki w środku."""
    if raw.get("save_as") or raw.get("else"):
        raise MacroError("in a graph draw a line from the result to memory" if raw.get("save_as") else "in a graph draw a line from the no dot")
    if raw.get("title"):
        step["title"] = str(raw["title"])
    frame = block.name in ("repeat", "each")
    step.update(x=0, y=0, **({"w": 620, "h": 320, "steps": [new_step(blocks, s, True) for s in raw.get("steps") or []]} if frame else {}))
    if raw.get("steps") and not frame:
        raise MacroError(f"{block.name} can't have blocks inside")
    step.update(check_place(block, raw if raw.get("rows") is not None or block.name not in ROWS else {**raw, "rows": ROWS[block.name]}))
    return step


def check_place(block: Block, raw: dict) -> dict:
    out: dict[str, Any] = {}
    for key in ("x", "y", "w", "h"):
        if raw.get(key) is not None:
            if isinstance(raw[key], bool) or not isinstance(raw[key], (int, float)) or abs(raw[key]) > 1_000_000:
                raise MacroError(f"{key} must be a number")
            out[key] = round(raw[key])
    if raw.get("rows") is not None:
        if not block.own_rows:
            raise MacroError(f"{block.name} has no rows")
        names = [str(r["name"] if isinstance(r, dict) else r).strip() for r in raw["rows"]]
        if "" in names or len(set(names)) < len(names):
            raise MacroError("every row needs its own name")
        more = {"questions": ("answer", "remember"), "changes": ("how",)}.get(block.own_rows, ())
        out["rows"] = [{"name": n, **({k: r[k] for k in ("value", *more) if r.get(k) not in (None, "")} if isinstance(r, dict) else {})}
                       for n, r in zip(names, raw["rows"])]
        for r in out["rows"]:
            if r.get("answer", "text") not in ("text", "number", "yes_no", "path", "password"):
                raise MacroError(f"answer of {r['name']} must be text, number, yes_no, path or password")
            if r.get("how", "set") not in ("set", "add", "append", "clear"):
                raise MacroError(f"how of {r['name']} must be set, add, append or clear")
    return out


# --- widok tekstowy dla modelu --------------------------------------------

def _shown(value: Any) -> str:
    if isinstance(value, dict) and "anchor" in value:
        return "<element>"
    if isinstance(value, dict) and "place" in value:
        return "<place in the window: {}% {}%>".format(*value["place"])
    if isinstance(value, dict) and {"name", "id", "title"} <= set(value):       # okno wskazane przez człowieka
        return f"{json.dumps(value['name'], ensure_ascii=False)} (window picked by the user)"
    return json.dumps(value, ensure_ascii=False)


def outline(macro: dict, states: dict[str, dict] | None = None) -> str:
    """Makro jako krótka lista: numer, wcięcie, klocek, ustawienia, stan."""
    states = states or {}
    lines: list[str] = []
    n = 0

    def add(steps: list[dict], depth: int) -> None:
        nonlocal n
        for step in steps:
            n += 1
            parts = [step["block"]] + [f"{k}={_shown(v)}" for k, v in step["args"].items()]
            if step.get("save_as"):
                parts.append(f"-> {{{step['save_as']}}}")
            if step.get("title"):
                parts.append(f"# {step['title']}")
            if "wires" in macro:
                from engine.graph import outline_wires
                parts += outline_wires(macro, step)
            state = states.get(step["id"])
            if state:
                parts.append(f"[{state['state']}" + (f": {state['error']}" if state.get("error") else "") + "]")
            lines.append(f"{n:>2} {'  ' * depth}{' '.join(parts)}")
            add(step.get("steps", []), depth + 1)
            if step.get("else"):
                lines.append(f"   {'  ' * depth}else")
                add(step["else"], depth + 1)

    add(macro["steps"], 0)
    return "\n".join(lines) or "(no steps yet)"


# --- biblioteka na dysku --------------------------------------------------

def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40] or "makro"


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), "utf-8")
    tmp.replace(path)
