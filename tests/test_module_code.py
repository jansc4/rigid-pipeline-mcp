"""Klocek „Kod Pythona”: prawdziwy uv i prawdziwy Python, ale bez sieci (paczka robi się na miejscu)."""

import re
import time

import pytest

from engine import flow, pycode
from engine.macros import find
from engine.ports import ports
from modules import _pyrun
from test_engine import until
from test_graph import Draw, engine  # noqa: F401
from test_session import WORD


@pytest.mark.parametrize("source, inputs", [
    ('import re\nre.findall(r"\\d{2}", tekst)', ["tekst"]), ("tekst = tekst.strip()\ntekst", ["tekst"]), ("x += 1", ["x"]),
    ("def a():\n    return b() + q\ndef b():\n    return 1\na()", ["q"]), ("[w for w in lista if len(w) > n]", ["lista", "n"]), ("x = [x for x in x]", ["x"]),
    ('f"{imie} {wiek:.2f}"', ["imie", "wiek"]), ("sorted(xs, key=lambda x: x[k])", ["xs", "k"]), ("if (m := len(s)) > 3:\n    m", ["s"]),
    ("match a:\n    case {'b': c, **r}:\n        c + r + d", ["a", "d"]), ("try:\n    int(a)\nexcept ValueError as e:\n    str(e)", ["a"]),
    ("class A:\n    def f(self):\n        return v\nA()", ["v"]), ("with open(p) as f:\n    f.read()", ["p"]), ("a b", []), ('email.split("@")', ["email"])])
def test_names_the_code_needs(source, inputs):
    assert list(pycode.inputs(source)) == inputs


def test_what_else_is_seen_in_the_code():
    assert pycode.lost_imports('re.sub("a", "b", t)') == ("re",)
    assert pycode.packages("import os, numpy as np\nfrom PIL import Image\nimport foo.bar", ["pillow==11.3.0", "foo: bar-pkg", "openpyxl"]) == ["bar-pkg", "numpy", "openpyxl", "pillow==11.3.0"]
    with pytest.raises(ValueError, match="not a package name"):
        pycode.packages("1", ["--index-url=http://zle"])
    assert pycode.keys('{"a": 1, "b": x}') == ("a", "b") and pycode.keys('{"a": 1, **x}') == ()
    assert "line 2" in pycode.problem("a = 1\nb c") and "instead of *" in pycode.problem("from os import *")
    assert pycode.rename('żó = 1\nf"{tekst} é" + tekst.strip()  # tekst', {"tekst": "opis"}) == 'żó = 1\nf"{opis} é" + opis.strip()  # tekst'


def go(e, source, params=None, allow=True, name="z", **args):
    if name not in e.macros:
        e.op_create("user", name, params=params or {}, steps=[{"block": "python", "args": {"code": source, **args}, "save_as": "w"}, {"block": "log", "args": {"text": "{w}"}}])
    else:
        e.op_change("user", name, 1, args={"code": source, **args})
    e.op_run("user", name)
    run = until(e, name, seconds=30)
    if allow and run["status"] == "waiting":
        e.op_allow("user", name)
        run = until(e, name, status=lambda r: r["status"] in ("done", "failed", "stopped"), seconds=60)
    return run


@pytest.mark.parametrize("source, result", [
    ('import re\nre.findall(r"\\d+", tekst)', ["12", "7"]), ("len(tekst)", 14), ("print('ą')\nprint(tekst[:2])", "ą\nma"), ("x = {'a': (1, 2)}", {"a": [1, 2]}),
    ('import re\nre.search(r"\\d+", tekst)', "12"), ('import re\nre.search("nie ma", tekst)', ""), ("from pathlib import Path\nPath('/a/b')", "/a/b"),
    ("(n * n for n in range(3))", [0, 1, 4]), ("float('nan')", ""), ("import datetime\ndatetime.date(2026, 12, 29)", "2026-12-29"),
    ("from dataclasses import dataclass\n@dataclass\nclass A:\n    x: int\nA(len(tekst)).x", 14), ("raise SystemExit", ""), ("import sys\nsys.prefix != sys.base_prefix", True)])
def test_results(engine, source, result):  # noqa: F811
    run = go(engine, source, {"tekst": "ma 12 lat i 7…"})
    assert run["status"] == "done", run["error"]
    assert run["values"]["w"] == result


@pytest.mark.parametrize("source, error", [
    ("a = 1\nint('x')", r"failed in line 2 \(int\('x'\)\): ValueError"), ("def f():\n    return 1 / 0\nf()", r"line 2 \(return 1 / 0\): ZeroDivisionError"),
    ("b'abc'", "result is bytes"), ("object()", "result is object"), ("import os\nos._exit(3)", "exit code 3"), ("a = []\na.append(a)\na", "contains itself"),
    ("input()", "EOFError")])
def test_errors_say_where(engine, source, error):  # noqa: F811
    assert re.search(error, go(engine, source)["error"]), engine.runs["z"]["error"]


def test_problems_are_seen_before_the_start(engine):  # noqa: F811
    engine.op_create("user", "z", steps=[{"block": "python", "args": {"code": "nic + 1"}}, {"block": "python", "args": {"code": "a b"}}, {"block": "python", "args": {"code": "re.sub('a', 'b', 'c')"}}])
    texts = [p["text"] for p in flow.scan(engine.macros["z"], engine.blocks)["problems"]]
    assert "gives {nic}" in texts[0] and "line 1" in texts[1] and "import re" in texts[2]


def test_consent_for_the_exact_code(engine, tmp_path):  # noqa: F811
    source = f"open({str(tmp_path / 'x')!r}, 'a').write('1')"
    run = go(engine, source, allow=False)
    assert run["ask"]["consent"] == "python" and run["ask"]["plan"][0]["text"] == source and not (tmp_path / "x").exists()
    engine.op_allow("user", "z")
    assert until(engine, "z", seconds=30)["status"] == "done"
    assert go(engine, source, allow=False)["status"] == "done"
    assert go(engine, source + "\n2", allow=False)["ask"]["consent"] == "python"


def test_limit_and_stop(engine):  # noqa: F811
    assert "did not finish within 1 s" in go(engine, "while True:\n    pass", timeout=1)["error"]
    engine.op_change("user", "z", 1, args={"code": "import time\ntime.sleep(60)", "timeout": 100})
    engine.op_run("user", "z")
    until(engine, "z")
    engine.op_allow("user", "z")
    time.sleep(1)
    engine.op_stop("user", "z")
    assert until(engine, "z", status=lambda r: r["status"] == "stopped", seconds=5)["status"] == "stopped"


@pytest.fixture
def shop(tmp_path_factory, monkeypatch):
    """Własny „PyPI”: folder z jedną paczką."""
    import zipfile
    folder = tmp_path_factory.mktemp("paczki")
    with zipfile.ZipFile(folder / "rigidproba-1.0-py3-none-any.whl", "w") as z:
        z.writestr("rigidproba.py", "def dwa(x):\n    return x * 2\n")
        z.writestr("rigidproba-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: rigidproba\nVersion: 1.0\n")
        z.writestr("rigidproba-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: t\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr("rigidproba-1.0.dist-info/RECORD", "rigidproba.py,,\nrigidproba-1.0.dist-info/METADATA,,\nrigidproba-1.0.dist-info/WHEEL,,\nrigidproba-1.0.dist-info/RECORD,,\n")
    monkeypatch.setenv("UV_FIND_LINKS", str(folder))
    monkeypatch.setenv("UV_NO_INDEX", "1")
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path_factory.mktemp("uv")))
    return folder


def test_packages_install_themselves_once(engine, shop, monkeypatch):  # noqa: F811
    source = "import rigidproba\nrigidproba.dwa(21)"
    run = go(engine, source, allow=False)
    assert run["ask"]["plan"][1]["text"] == "pobierze z PyPI: rigidproba"
    engine.op_allow("user", "z")
    run = until(engine, "z", seconds=60)
    assert run["values"]["w"] == 42, run["error"]
    monkeypatch.setenv("UV", "/nie/ma")                     # drugi raz uv nie jest już potrzebny
    assert go(engine, source, allow=False)["values"]["w"] == 42
    with pytest.raises(ModuleNotFoundError):
        __import__("rigidproba")


def test_an_unknown_package(engine, shop):  # noqa: F811
    assert "could not get the packages niemataki" in go(engine, "import niemataki")["error"]
    assert not [p for p in (engine.folder / "python").iterdir()]


def test_a_password_is_refused(engine):  # noqa: F811
    engine.op_create("user", "h", steps=[{"block": "ask", "args": {"question": "?", "answer": "password", "popup": False}}, {"block": "python", "args": {"code": "answer[::-1]"}}])
    engine.op_run("user", "h")
    until(engine, "h")
    engine.op_resume("user", "h", answer=WORD)
    assert "can't take a password" in until(engine, "h")["error"]


def test_dots_in_a_graph(engine):  # noqa: F811
    g = Draw(engine, params={"tekst": "Anna: 5"}, memory=[{"name": "suma", "type": "any", "keep": False, "value": 1}])
    g.add("py", "python", code="kto, ile = tekst.split(': ')\n{'kto': kto, 'razem': int(ile) + suma + extra}")
    g.add("end", "result", rows=[{"name": "a"}, {"name": "b"}])
    dots = {p.id for p in ports(g.x, engine.blocks["python"], find(g.x, g.ids["py"]))}
    assert {"name.tekst", "name.suma", "name.extra", "result", "result.kto", "result.razem", "error"} <= dots
    engine.op_change("user", "g", g.ids["py"], args={"code": "kto, ile = tekst.split(': ')\n{'kto': kto, 'razem': int(ile) + suma}"})
    g.link("start.start -> py.enter", "py.ok -> end.enter", "py.result.kto -> end.row.a", "py.result.razem -> end.row.b")
    engine.op_memory("user", "g", [{"name": "total", "type": "any", "keep": False, "value": 1}], renamed={"suma": "total"})
    assert "int(ile) + total}" in find(g.x, g.ids["py"])["args"]["code"]
    g.run()
    engine.op_allow("user", "g")
    run = until(engine, "g", seconds=30)
    assert run["status"] == "done" and run["result"] == {"a": "Anna", "b": 6}, run["error"]


def test_plain_values():
    import enum
    kind = enum.IntEnum("kind", "a b")

    class Text(str):
        pass
    assert _pyrun.plain([kind.b, Text("x"), {1: {2}}]) == [2, "x", {"1": [2]}] and type(_pyrun.plain(Text("x"))) is str
