"""
engine/pycode.py — co widać w kodzie Pythona bez uruchamiania go.

W kodzie nie ma {nazw}, bo nawiasy klamrowe znaczą w Pythonie co innego (f-napisy, wyrażenia
regularne, słowniki). Zamiast tego nazwa, której kod używa, a sam jej nie ustawia, jest wejściem
klocka: `re.findall(r"\\d+", tekst)` dostaje „tekst”.
"""

import ast
import builtins
import importlib
import re
import sys
from functools import lru_cache

KNOWN = {*dir(builtins), "__file__", "__doc__", "__annotations__"}
# przy tych modułach podpowiadamy brakujący import, zamiast szukać takiego wejścia
COMMON = ("re", "json", "math", "os", "sys", "random", "datetime", "time", "csv", "string", "collections", "itertools", "functools", "pathlib", "shutil",
          "subprocess", "statistics", "textwrap", "hashlib", "base64", "html", "unicodedata", "difflib", "uuid", "sqlite3", "zipfile", "calendar", "decimal")
# import -> paczka w PyPI, gdy nazywa się inaczej
PACKAGES = {"PIL": "pillow", "cv2": "opencv-python-headless", "bs4": "beautifulsoup4", "yaml": "pyyaml", "sklearn": "scikit-learn", "skimage": "scikit-image",
            "dateutil": "python-dateutil", "docx": "python-docx", "pptx": "python-pptx", "fitz": "pymupdf", "dotenv": "python-dotenv", "magic": "python-magic",
            "serial": "pyserial", "Crypto": "pycryptodome", "OpenSSL": "pyopenssl", "jwt": "pyjwt", "git": "gitpython", "MySQLdb": "mysqlclient", "psycopg2": "psycopg2-binary",
            "attr": "attrs", "websocket": "websocket-client", "slugify": "python-slugify", "Levenshtein": "levenshtein", "ebooklib": "ebooklib", "mutagen": "mutagen",
            "win32api": "pywin32", "gi": "pygobject", "usb": "pyusb", "zmq": "pyzmq", "pkg_resources": "setuptools", "markdown": "markdown", "dbus": "dbus-python"}


class _Flow:
    """Idzie po wierszach z góry na dół i zbiera nazwy użyte, zanim kod je ustawił."""

    def __init__(self, tree: ast.Module):
        self.free: dict[str, None] = {}
        self.later: dict[str, None] = {}        # użyte w środku funkcji: liczy się to, co jest ustawione gdziekolwiek
        self.set: set[str] = set()
        self.block(tree.body)
        self.free.update((n, None) for n in self.later if n not in self.set)

    def use(self, node: ast.AST | None, own: frozenset = frozenset()) -> None:
        """Nazwy czytane w wyrażeniu; own: zmienne wyrażenia listowego albo lambdy, w których jesteśmy."""
        match node:
            case None:
                return
            case ast.Name():
                if isinstance(node.ctx, ast.Load) and node.id not in own | self.set | KNOWN:
                    self.free[node.id] = None
            case ast.NamedExpr():
                self.use(node.value, own)
                self.set.add(node.target.id)
            case ast.ListComp() | ast.SetComp() | ast.GeneratorExp() | ast.DictComp():
                for g in node.generators:
                    self.use(g.iter, own)
                    own |= _stored(g.target)
                    for test in g.ifs:
                        self.use(test, own)
                for part in (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,):
                    self.use(part, own)
            case ast.Lambda():
                self.use(node.args, own)
                self.use(node.body, own | {a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg)})
            case _:
                for part in ast.iter_child_nodes(node):
                    self.use(part, own)

    def inside(self, node: ast.stmt) -> None:
        """Funkcja albo klasa: jej własne nazwy zostają w środku, a reszta musi być ustawiona gdziekolwiek w kodzie."""
        shared = {n for g in ast.walk(node) if isinstance(g, ast.Global) for n in g.names}
        self.set |= shared
        own = _stored(node) - shared
        self.later.update((n.id, None) for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in own | KNOWN)

    def make(self, target: ast.AST | None) -> None:
        for node in ast.walk(target) if target else ():
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                self.set.add(node.id)
            elif isinstance(node, (ast.Attribute, ast.Subscript)):
                self.use(node.value)
                if isinstance(node, ast.Subscript):
                    self.use(node.slice)
            elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
                self.set.add(node.name)
            elif isinstance(node, ast.MatchMapping) and node.rest:
                self.set.add(node.rest)

    def block(self, body: list[ast.stmt]) -> None:
        for s in body:
            self.one(s)

    def one(self, s: ast.stmt) -> None:
        match s:
            case ast.Import() | ast.ImportFrom():
                self.set |= {a.asname or a.name.split(".")[0] for a in s.names}
            case ast.Assign():
                self.use(s.value)
                for t in s.targets:
                    self.make(t)
            case ast.AugAssign():
                self.use(s.value)
                if isinstance(s.target, ast.Name):
                    self.use(ast.Name(s.target.id, ast.Load()))
                self.make(s.target)
            case ast.AnnAssign():
                self.use(s.value)
                if s.value:
                    self.make(s.target)
            case ast.For():
                self.use(s.iter)
                self.make(s.target)
                self.block(s.body + s.orelse)
            case ast.While() | ast.If():
                self.use(s.test)
                self.block(s.body + s.orelse)
            case ast.With():
                for item in s.items:
                    self.use(item.context_expr)
                    self.make(item.optional_vars)
                self.block(s.body)
            case ast.Try() | ast.TryStar():
                self.block(s.body)
                for h in s.handlers:
                    self.use(h.type)
                    if h.name:
                        self.set.add(h.name)
                    self.block(h.body)
                self.block(s.orelse + s.finalbody)
            case ast.Match():
                self.use(s.subject)
                for c in s.cases:
                    self.make(c.pattern)
                    self.use(c.guard)
                    self.block(c.body)
            case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef():
                self.set.add(s.name)
                self.inside(s)
            case ast.Delete():
                pass
            case _:
                self.use(s)


def _stored(node: ast.AST) -> set[str]:
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {a.asname or a.name.split(".")[0] for a in n.names}
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
            out.add(n.name)
    return out


def problem(code: str) -> str | None:
    """Błąd składni po ludzku albo None."""
    try:
        compile(code, "kod", "exec", dont_inherit=True)
        star = next((n for n in ast.walk(ast.parse(code)) if isinstance(n, ast.ImportFrom) and n.names[0].name == "*"), None)
        return f"the code has a mistake in line {star.lineno}: name what you import from {star.module} instead of *" if star else None
    except (SyntaxError, ValueError) as e:
        line = getattr(e, "lineno", None)
        return f"the code has a mistake in line {line}: {e.msg}" if line else f"the code has a mistake: {e}"


@lru_cache(512)
def _look(code: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """(wejścia, brakujące importy, importowane moduły spoza Pythona, klucze słownika z ostatniego wiersza)"""
    if problem(code):
        return (), (), (), ()
    tree = ast.parse(code)
    free = list(_Flow(tree).free)
    used = [(n.value.id, n.attr) for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)]
    lost = tuple(n for n in free if n in COMMON and all(hasattr(importlib.import_module(n), a) for name, a in used if name == n) and any(name == n for name, _ in used))
    outside: dict[str, None] = {}
    for n in ast.walk(tree):
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
        outside.update((name.split(".")[0], None) for name in names if name.split(".")[0] not in sys.stdlib_module_names)
    last = tree.body[-1] if tree.body else None
    value = last.value if isinstance(last, (ast.Expr, ast.Assign)) else None
    keys = [k.value if isinstance(k, ast.Constant) else None for k in value.keys] if isinstance(value, ast.Dict) else []
    known = tuple(dict.fromkeys(keys)) if keys and all(isinstance(k, str) and re.fullmatch(r"[\w-]+", k) for k in keys) else ()
    return tuple(n for n in free if n not in lost), lost, tuple(outside), known


def inputs(code) -> tuple[str, ...]:
    return _look(code)[0] if isinstance(code, str) else ()


def lost_imports(code) -> tuple[str, ...]:
    return _look(code)[1] if isinstance(code, str) else ()


def keys(code) -> tuple[str, ...]:
    return _look(code)[3] if isinstance(code, str) else ()


def packages(code: str, wanted: list[str]) -> list[str]:
    """Paczki do pobrania: odgadnięte z importów i dopisane ręcznie. „moduł: paczka” poprawia odgadniętą nazwę."""
    own = dict(re.split(r"\s*:\s+", w.strip(), maxsplit=1) for w in wanted if re.match(r"\w+\s*:\s+\S", w.strip()))
    extra = [w.strip() for w in wanted if w.strip() and not re.match(r"\w+\s*:\s+\S", w.strip())]
    for w in [*extra, *own.values()]:
        if not re.match(r"[A-Za-z0-9]", w):         # nie przełącznik uv
            raise ValueError(f"{w!r} is not a package name")
    given = {_plain(w) for w in extra}
    guessed = [own.get(name) or PACKAGES.get(name, name) for name in _look(code)[2]]
    return sorted({*extra, *(g for g in guessed if _plain(g) not in given)}, key=str.lower)


def _plain(package: str) -> str:
    return re.sub(r"[-_.]+", "-", re.match(r"[\w.-]+", package)[0]).lower()


def rename(code: str, renamed: dict[str, str]) -> str:
    """Wejście kodu dostaje nową nazwę razem ze wszystkimi miejscami, w których występuje."""
    wanted = {n: renamed[n] for n in inputs(code) if n in renamed}
    if not wanted:
        return code
    lines = [line.encode() for line in code.splitlines(keepends=True)]
    places = [(n.lineno, n.col_offset, n.id if isinstance(n, ast.Name) else n.arg) for n in ast.walk(ast.parse(code)) if isinstance(n, (ast.Name, ast.arg))]
    for line, at, name in sorted(set(places), reverse=True):
        if name in wanted and lines[line - 1][at:at + len(name.encode())] == name.encode():
            lines[line - 1] = lines[line - 1][:at] + wanted[name].encode() + lines[line - 1][at + len(name.encode()):]
    return b"".join(lines).decode()
