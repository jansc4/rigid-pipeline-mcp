"""
engine/polish.py — błąd silnika po polsku, gdy czyta go człowiek poza oknem (np. w powiadomieniu).

Silnik pisze błędy po angielsku, bo czyta je też model. Tłumaczenia są w jednym miejscu, w tabeli
ERRORS okna (engine/web/window.js). Stąd bierzemy te wiersze, które tylko wstawiają kawałki tekstu;
te, które coś liczą, okno tłumaczy samo, a najczęstsze z nich są niżej w OWN.
"""

import re
from functools import cache
from pathlib import Path

ROW = re.compile(r"^\s*\[/(?P<find>.+)/(?P<flags>[a-z]*), \((?P<names>[\w, ]*)\) => (?P<quote>['`])(?P<text>.*)(?P=quote)\],\s*(?://.*)?$")
HOLE = re.compile(r"\$\{(\w+)\}")
WAITED = {"the element did not appear": "element się nie pojawił", "the element is still there": "element nie zniknął",
          "the element did not become active": "element się nie uaktywnił"}
OWN = [
    (re.compile(r"^can't find the element: .*", re.S), lambda f: "Nie widzę tego elementu."),
    (re.compile(r"^waited (.*?) s, but (.*)", re.S), lambda f: f"Minęło {f[1]} s, a {WAITED.get(f[2], 'obraz dalej się zmienia')}."),
    (re.compile(r"^there is no window '(.*?)'.*", re.S), lambda f: f"Nie ma okna „{f[1]}”."),
    (re.compile(r"^\d+ windows match '(.*?)'.*", re.S), lambda f: f"Do „{f[1]}” pasuje kilka okien."),
    (re.compile(r"^the code failed in line (\d+) \((.*?)\): (.*)", re.S), lambda f: f"Błąd w wierszu {f[1]} ({f[2]}): {f[3]}"),
    (re.compile(r"^exit code (\S+): the command wrote nothing", re.S), lambda f: f"Komenda skończyła się błędem (kod {f[1]}) i nic nie napisała."),
    (re.compile(r"^exit code (\S+): (.*)", re.S), lambda f: f"Komenda skończyła się błędem (kod {f[1]}): {f[2]}"),
]


@cache
def _table() -> list:
    out = list(OWN)
    for line in (Path(__file__).parent / "web" / "window.js").read_text("utf-8").splitlines():
        row = ROW.match(line)
        if not row:
            continue
        names = [n.strip() for n in row["names"].split(",") if n.strip()]
        holes = HOLE.findall(row["text"])
        if row["text"].count("${") != len(holes) or not set(holes) <= set(names):
            continue
        try:
            find = re.compile(row["find"].replace(r"\/", "/"), re.S if "s" in row["flags"] else 0)
        except re.error:
            continue
        out.append((find, lambda f, text=row["text"], names=names: HOLE.sub(lambda h: f[names.index(h[1]) + 1] or "", text)))
    return out


def polish(text: str) -> str:
    for find, say in _table():
        if found := find.match(text):
            return say(found)
    return text
