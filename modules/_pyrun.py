"""
modules/_pyrun.py — uruchamia kod klocka „Kod Pythona”. Działa osobno, w środowisku tego kodu, więc tylko z tym, co jest w Pythonie.

python _pyrun.py kod.py wejścia.json wynik.json
wejścia.json: {names, outputs, exits}. Wynikiem jest wartość ostatniego wiersza, a gdy jej nie ma, to, co wypisał print.
Przy zadeklarowanych wyjściach: wartości zmiennych z outputs i pierwsza z exits, w której jest prawda.
"""

import ast
import datetime
import enum
import io
import json
import math
import os
import re
import sys
import types

NAME, LAST = "kod", "__wynik__"


class Tee(io.TextIOBase):
    def __init__(self, out):
        self.out, self.parts = out, []

    def write(self, text):
        self.parts.append(text)
        self.out.write(text)
        return len(text)

    def flush(self):
        self.out.flush()


def plain(value, deep=0):
    if isinstance(value, enum.Enum):
        return plain(value.value, deep + 1)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, int):
        return int(value)
    if deep > 60:
        raise TypeError("the result is nested too deep, or contains itself")
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(plain(k, deep + 1)): plain(v, deep + 1) for k, v in value.items()}
    if isinstance(value, re.Match):
        return value[0]
    if isinstance(value, os.PathLike):
        return os.fspath(value)
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, bytes):
        raise TypeError("the result is bytes; decode it to text or save it to a file and give its path")
    if type(value).__module__.split(".")[0] == "pandas" and hasattr(value, "to_dict"):
        return plain(value.to_dict("records") if hasattr(value, "columns") else value.tolist(), deep + 1)
    for name in ("tolist", "item"):         # numpy i podobne
        if callable(getattr(value, name, None)):
            return plain(getattr(value, name)(), deep + 1)
    if hasattr(value, "__iter__") and not isinstance(value, (type, io.IOBase)) and type(value).__module__.split(".")[0] != "PIL":
        return [plain(v, deep + 1) for v in value]
    raise TypeError(f"the result is {type(value).__name__}, which other blocks can't take; turn it into text, a number, a list or a path")


def with_result(source):
    tree = ast.parse(source, NAME)
    last = tree.body[-1] if tree.body else None
    if isinstance(last, ast.Expr):
        tree.body[-1] = ast.copy_location(ast.Assign([ast.copy_location(ast.Name(LAST, ast.Store()), last)], last.value), last)
    elif isinstance(last, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
        target = last.targets[0] if isinstance(last, ast.Assign) else last.target
        if isinstance(target, ast.Name):
            tree.body.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(LAST, ast.Store()), last)], ast.copy_location(ast.Name(target.id, ast.Load()), last)), last))
    return tree


def main(code, given, answer):
    with open(code, encoding="utf-8") as f:
        source = f.read()
    with open(given, encoding="utf-8") as f:
        told = json.load(f)
    outputs, exits = told["outputs"], told["exits"]
    module = types.ModuleType("__main__")
    space = module.__dict__
    space.update({name: False for name in exits})
    space.update(told["names"])
    sys.modules["__main__"] = module
    sys.argv = [NAME]
    sys.stdout = tee = Tee(sys.stdout)
    out = {}
    try:
        try:
            exec(compile(with_result(source), NAME, "exec"), space)
        except SystemExit as e:
            if e.code not in (None, 0):
                raise
        out["exit"] = next((name for name in exits if space.get(name)), "")
        if outputs:
            out["result"] = {name: plain(space[name]) for name in outputs if name in space}
        elif exits:
            out["result"] = out["exit"]
        else:
            value = plain(space.get(LAST))
            out["result"] = "".join(tee.parts).rstrip("\n") if value is None else value
        json.dumps(out["result"])
    except BaseException as e:
        line, at = None, e.__traceback__
        while at:
            if at.tb_frame.f_code.co_filename == NAME:
                line = at.tb_lineno
            at = at.tb_next
        text = source.splitlines()[line - 1].strip() if line else ""
        out = {"error": f"{type(e).__name__}: {e}" if str(e) else type(e).__name__, "line": line, "text": text}
    sys.stdout.flush()
    with open(answer, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:4])
