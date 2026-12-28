"""
modules/done.py — „Już było?”: trwała lista tego, co makro już przerobiło.

Lista leży w done.db w folderze silnika, więc przetrwa restart. Zamiast wartości trzymamy
ich skróty: do porównania wystarczą, a na dysk nie trafia treść, która miała zostać w pamięci.
"""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from engine.blocks import Field, Gives, Module, choice, text

MODULE = Module("done", "Logika")
VALUE = "Co sprawdzić, np. ścieżka albo adres"
LIST = "Nazwa listy (puste = własna tego makra)"


def _any(label: str, **more) -> Field:
    return replace(text(label), takes="any", **more)


def _open(ctx) -> closing:
    con = sqlite3.connect(Path(ctx.settings["home"]) / "done.db", timeout=10, isolation_level=None)
    con.execute("CREATE TABLE IF NOT EXISTS done (list TEXT, item TEXT, at REAL, PRIMARY KEY (list, item)) WITHOUT ROWID")
    return closing(con)


def _list(ctx, name: str) -> str:
    return f"name:{name.strip().casefold()}" if name.strip() else f"macro:{ctx.within}"


def _item(value) -> str:
    said = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str) if isinstance(value, (dict, list)) else str(value).strip()
    if said in ("", "[]", "{}"):
        raise ValueError("there is no value to look for on the list")
    return hashlib.sha256(said.encode()).hexdigest()


def _count(con, where: str) -> int:
    return con.execute("SELECT count(*) FROM done WHERE list = ?", (where,)).fetchone()[0]


@MODULE.block("seen_before", "Już było?", "Has this value been here before, in any earlier run too? Answers new or known. remember=now puts it on the list at once; "
              "later leaves that to mark_done, so work broken off halfway is done again next time. list: a shared name, empty for the macro's own list.",
              help="Sprawdza, czy ta wartość była już przerabiana, także w poprzednich uruchomieniach i przed restartem komputera. Wychodzi przez „nowe” albo „już było”.\n\n"
                   "Zwykle zapamiętuje wartość od razu. Gdy praca bywa przerywana, wybierz „dopiero klockiem Zrobione” i wstaw „Zrobione” na koniec pracy: "
                   "niedokończona pozycja wróci wtedy następnym razem. Dwa makra z tą samą nazwą listy pamiętają wspólnie.\n\n"
                   "Przykład: w pętli po plikach „nowe” prowadzi do pracy, a „już było” do kropki „następny” na ramce.",
              kind="logic", exits={"new": "nowe", "known": "już było"}, gives=Gives("bylo", "text", "new"),
              value=_any(VALUE), remember=choice("Kiedy zapamiętać", {"now": "od razu", "later": "dopiero klockiem „Zrobione”"}, "now"),
              list=text(LIST, ""))
def seen_before(ctx, value, remember, list):
    item, where = _item(value), _list(ctx, list)
    with _open(ctx) as con:
        if remember == "now":
            new = con.execute("INSERT OR IGNORE INTO done VALUES (?, ?, ?)", (where, item, time.time())).rowcount == 1
        else:
            new = con.execute("SELECT 1 FROM done WHERE list = ? AND item = ?", (where, item)).fetchone() is None
        ctx.show(f"{'Nowe' if new else 'Już było'}. Na liście: {_count(con, where)}.")
    return "new" if new else "known"


@MODULE.block("mark_done", "Zrobione", "Puts a value on the list of seen_before (done), takes it off (forget) or empties the whole list (clear). list: the same as in seen_before.",
              help="Zapisuje na liście klocka „Już było?”, że ta wartość jest gotowa.\n\n"
                   "Wstaw go na koniec pracy, gdy „Już było?” ma ustawione „dopiero klockiem Zrobione”. Nazwa listy musi być w obu taka sama. "
                   "Może też zapomnieć jedną wartość albo wyczyścić całą listę, żeby zacząć od nowa.\n\n"
                   "Przykład: po „Zapisz plik” podaj tę samą ścieżkę, którą sprawdzało „Już było?”.",
              kind="logic", do=choice("Co zrobić", {"done": "zapamiętaj, że gotowe", "forget": "zapomnij tę wartość", "clear": "wyczyść całą listę"}, "done"),
              value=_any(VALUE, required=False, default="", when={"do": ["done", "forget"]}), list=text(LIST, ""))
def mark_done(ctx, do, value, list):
    where = _list(ctx, list)
    with _open(ctx) as con:
        if do == "clear":
            con.execute("DELETE FROM done WHERE list = ?", (where,))
        elif do == "forget":
            con.execute("DELETE FROM done WHERE list = ? AND item = ?", (where, _item(value)))
        else:
            con.execute("INSERT OR IGNORE INTO done VALUES (?, ?, ?)", (where, _item(value), time.time()))
        ctx.show(f"Na liście: {_count(con, where)}.")
