"""
modules/db.py — SQLite: cała baza w jednym pliku.

Puste pole „Baza” oznacza bazę domyślną, ustawianą w oknie. Nazwy tabel i
kolumn sprawdzamy z tym, co jest w bazie, a wartości idą zawsze jako
parametry, więc apostrof w tytule niczego nie psuje.
"""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from engine.blocks import Gives, Module, choice, database, filters, flag, items, mapping, number, sql_text, table, text
from engine.macros import get_path

MODULE = Module("db", "Baza danych")
KEEP_BACKUPS = 10
OPS = {"=": "=", "!=": "<>", ">=": ">=", "<=": "<=", ">": ">", "<": "<"}
FILTER_HELP = ("filter: a list of conditions that must all be true, such as [\"year > 1960\", \"author contains Lem\", "
               "\"isbn empty\"]; operators: = != > < >= <= contains, empty, not empty.")


# --- połączenie -----------------------------------------------------------

def db_path(ctx, db: str) -> Path:
    path = Path(str(db).strip() or ctx.settings["db"]).expanduser()
    if not path.is_absolute():
        raise ValueError(f"path must be a full path, got {db}")
    return path


@contextmanager
def _open(ctx, path: Path, create: bool = False, read_only: bool = False):
    if not create and not path.is_file():
        raise ValueError(f"there is no database {path} yet; save_rows creates it")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"{path.as_uri()}?mode={'ro' if read_only else 'rwc'}", uri=True, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.create_function("has_text", 2, lambda a, b: str(b).casefold() in str("" if a is None else a).casefold())
    con.set_progress_handler(lambda: ctx.stopping(), 10_000)    # „Zatrzymaj” przerywa też długie zapytanie
    try:
        yield con
    except sqlite3.OperationalError as e:
        ctx.check_stop()
        raise ValueError(f"database: {e}") from None
    except sqlite3.DatabaseError as e:
        raise ValueError(f"database: {e}") from None
    finally:
        con.close()             # niezatwierdzona transakcja przepada w całości


def tables(con) -> dict[str, list[str]]:
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view') "
                                       "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: [r["name"] for r in con.execute(f"PRAGMA table_info({_q(n)})")] for n in names}


def schema(ctx, db: str = "") -> dict:
    path = db_path(ctx, db)
    if not path.is_file():
        return {"path": str(path), "tables": {}}
    with _open(ctx, path, read_only=True) as con:
        return {"path": str(path), "tables": tables(con)}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _known(name: str, names, what: str) -> str:
    """Nazwa z bazy, bez względu na wielkość liter."""
    found = next((n for n in names if n.casefold() == str(name).strip().casefold()), None)
    if found is None:
        raise ValueError(f"there is no {what} {str(name).strip()!r}; there are: {', '.join(names) or 'none'}")
    return found


def _backup(ctx, con, path: Path) -> None:
    folder = Path(ctx.settings["backups"])
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    prefix = f"{path.stem}-{hashlib.sha1(str(path).encode()).hexdigest()[:6]}-"
    copy = sqlite3.connect(folder / f"{prefix}{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000:03}.db")
    try:
        con.backup(copy)
    finally:
        copy.close()
    for old in sorted(folder.glob(f"{prefix}*.db"))[:-KEEP_BACKUPS]:
        old.unlink()


# --- klocki ---------------------------------------------------------------

@MODULE.block("save_rows", "Zapisz do tabeli", "Saves a list to a database table, all of it or nothing. rows: a saved list, "
              "e.g. {books}, or a single result such as {m}. The table is created when missing. columns: empty to use all "
              "fields under their own names, or a list such as [\"writer = author\", \"status = 'new'\"]. key: the "
              "column(s) that tell whether a row is already there.",
              help="Zapisuje listę do tabeli w bazie: wszystko albo nic. Tabelę utworzy sam, jeśli jej nie ma.\n\n"
                   "W „kolumnach” możesz zmienić nazwy, na przykład autor = author. Klucz mówi, po czym rozpoznać wiersz, "
                   "który już jest.\n\n"
                   "Przykład: zapisz {ksiazki} do tabeli ksiazki z kluczem isbn.",
              gives=Gives("zapisane", "record", "added: 12, skipped: 3", auto=False),
              kind="db",
              rows=items("Lista z wcześniejszego kroku"), table=table("Tabela", new=True),
              columns=mapping("Kolumny (puste = wszystkie pola)"),
              key=text("Po czym poznać, że wiersz już jest (kolumna, puste = zawsze dodaj)", ""),
              if_exists=choice("Gdy wiersz już jest", {"skip": "pomiń", "update": "zaktualizuj"}, "skip"),
              db=database("Baza"),
              outputs={"added": ("dodane", "number"), "updated": ("zaktualizowane", "number"), "skipped": ("pominięte", "number")})
def save_rows(ctx, rows, table, columns, key, if_exists, db):
    result = {"added": 0, "updated": 0, "skipped": 0}
    if not rows:
        return result
    rows = _shape(rows, columns)
    names = list(rows[0])
    keys = [_known(k, names, "column") for k in str(key).split(",") if k.strip()]
    path = db_path(ctx, db)
    with _open(ctx, path, create=True) as con:
        con.execute("BEGIN IMMEDIATE")
        existing = tables(con)
        target = next((t for t in existing if t.casefold() == str(table).strip().casefold()), None)
        if target is None:
            target = _new_name(table)
            types = {n: _type([r[n] for r in rows]) for n in names}
            con.execute(f"CREATE TABLE {_q(target)} ({', '.join(f'{_q(_new_name(n))} {types[n]}' for n in names)})")
            if keys:
                con.execute(f"CREATE UNIQUE INDEX {_q(f'{target}_key')} ON {_q(target)} ({', '.join(map(_q, keys))})")
            cols = {n: n for n in names}
        else:
            cols = {n: _known(n, existing[target], "column") for n in names}
        t = _q(target)
        same = " AND ".join(f"{_q(cols[k])} IS ?" for k in keys)
        insert = f"INSERT INTO {t} ({', '.join(_q(cols[n]) for n in names)}) VALUES ({', '.join('?' * len(names))})"
        others = [n for n in names if n not in keys]
        update = f"UPDATE {t} SET {', '.join(f'{_q(cols[n])} = ?' for n in others)} WHERE {same}"
        for row in rows:
            ctx.check_stop()
            wanted = [row[k] for k in keys]
            if not keys or not con.execute(f"SELECT 1 FROM {t} WHERE {same} LIMIT 1", wanted).fetchone():
                con.execute(insert, [row[n] for n in names])
                result["added"] += 1
            elif if_exists == "update" and others:
                con.execute(update, [row[n] for n in others] + wanted)
                result["updated"] += 1
            else:
                result["skipped"] += 1
        con.execute("COMMIT")
    if result["added"] or result["updated"]:
        ctx.journal(f"save_rows {target}: +{result['added']}, changed {result['updated']}", str(path))
    return result


@MODULE.block("get_rows", "Pobierz z tabeli", f"Reads rows from a database table as a list; use it in an each block, where "
              f"{{item.title}} is a column. {FILTER_HELP}",
              help="Czyta wiersze z tabeli jako listę. Możesz je filtrować, sortować i ograniczyć ich liczbę.\n\n"
                   "Listę podłącz do ramki „Dla każdego”, a w niej {item.kolumna} to wartość z wiersza.\n\n"
                   "Przykład: tabela ksiazki, warunek rok > 1960.",
              gives=Gives("wiersze", "rows", '[{"title": "Solaris", "year": 1961}, …]'),
              kind="db", can_try=True,
              table=table("Tabela"), filter=filters("Filtr"), sort=text("Sortuj według kolumny", ""),
              descending=flag("Od największych", False), limit=number("Najwięcej wierszy (0 = wszystkie)", 0),
              db=database("Baza"))
def get_rows(ctx, table, filter, sort, descending, limit, db):
    with _open(ctx, db_path(ctx, db), read_only=True) as con:
        name, where, values, columns = _where(con, table, filter)
        query = f"SELECT * FROM {_q(name)}{where}"
        if str(sort).strip():
            query += f" ORDER BY {_q(_known(sort, columns, 'column'))}{' DESC' if descending else ''}"
        if limit > 0:
            query += f" LIMIT {int(limit)}"
        rows = _rows(con.execute(query, values))
    ctx.show(_preview(rows))
    return rows


@MODULE.block("delete_rows", "Usuń wiersze", "Deletes the rows that match the filter, after the user allows it in the window. "
              f"A backup of the database is made first. {FILTER_HELP}",
              help="Usuwa z tabeli wiersze, które spełniają warunki. Najpierw pyta Cię o zgodę i robi kopię bazy.\n\n"
                   "Warunki są wymagane, więc nie skasujesz całej tabeli przez przypadek.\n\n"
                   "Przykład: usuń z tabeli zadania wiersze, w których stan = zrobione.",
              gives=Gives("usuniete", "record", "deleted: 4", auto=False),
              kind="db",
              table=table("Tabela"), filter=filters("Które wiersze", required=True), db=database("Baza"),
              outputs={"deleted": ("usunięte", "number")})
def delete_rows(ctx, table, filter, db):
    path = db_path(ctx, db)
    with _open(ctx, path) as con:
        con.execute("BEGIN IMMEDIATE")
        name, where, values, _ = _where(con, table, filter)
        if not where:
            raise ValueError("delete_rows needs a filter")
        rows = _rows(con.execute(f"SELECT * FROM {_q(name)}{where}", values))
        if not rows:
            return {"deleted": 0}
        _allow(ctx, "delete_rows", f"{len(rows)} rows from {name}", [str(path), name, rows],
               [{"text": _line(r)} for r in rows[:200]])
        con.execute("ROLLBACK")             # kopii nie da się zrobić w trakcie zapisu
        _backup(ctx, con, path)
        con.execute("BEGIN IMMEDIATE")
        if _rows(con.execute(f"SELECT * FROM {_q(name)}{where}", values)) != rows:
            raise ValueError("the rows changed in the meantime; nothing was deleted, continue to try again")
        con.execute(f"DELETE FROM {_q(name)}{where}", values)
        con.execute("COMMIT")
    ctx.journal(f"delete_rows {name}: {len(rows)}", str(path))
    return {"deleted": len(rows)}


@MODULE.block("sql", "SQL", "Runs one SQLite statement, for what the other database blocks can't do. {name} is passed as a "
              "value, so don't put quotes around it. Reading works at once and returns a list of rows; any change waits "
              "for the user's permission and is preceded by a backup.",
              help="Wykonuje jedno polecenie SQL na bazie SQLite. Czytanie działa od razu, a zmiany wymagają Twojej zgody i "
                   "robią kopię bazy.\n\n"
                   "Użyj go, gdy inne klocki bazy nie wystarczą. Wartości wstawiaj jako {nazwa}, bez cudzysłowów.\n\n"
                   "Przykład: SELECT autor, count(*) AS ile FROM ksiazki GROUP BY autor.",
              gives=Gives("wiersze", "rows", '[{"title": "Solaris"}, …]'),
              kind="db",
              query=sql_text("Polecenie SQL"), db=database("Baza"))
def sql(ctx, query, db):
    statement, values = query
    path = db_path(ctx, db)
    if re.match(r"\s*(select|with|values|explain|pragma)\b", statement, re.I):
        with _open(ctx, path, read_only=True) as con:
            try:
                rows = _rows(con.execute(statement, values))
                ctx.show(_preview(rows))
                return rows
            except sqlite3.OperationalError as e:
                if "readonly" not in str(e):
                    raise
    if re.match(r"\s*(attach|detach|begin|commit|end|rollback|savepoint|release|vacuum)\b", statement, re.I):
        raise ValueError(f"{statement.split()[0].upper()} is not available here; each block is one complete change")
    with _open(ctx, path) as con:
        shown = f"{statement.strip()}" + (f"\n{json.dumps(values, ensure_ascii=False)}" if values else "")
        _allow(ctx, "sql", f"to run SQL in {path.name}", [str(path), statement, values], [{"text": shown}])
        _backup(ctx, con, path)
        con.execute("BEGIN IMMEDIATE")
        before = con.total_changes
        rows = _rows(con.execute(statement, values))        # wiersze daje np. RETURNING
        changed = con.total_changes - before
        con.execute("COMMIT")
    ctx.journal(f"sql: {statement.strip()[:300]}", str(path))
    return rows or {"changed": changed}


# --- pomocnicze -----------------------------------------------------------

def _allow(ctx, what: str, subject: str, exact, plan: list[dict]) -> None:
    key = f"{what} {hashlib.sha1(json.dumps(exact, default=str).encode()).hexdigest()}"
    ctx.need_consent(what, subject, key, plan)


def _rows(cursor) -> list[dict]:
    return [{k: (v.hex() if isinstance(v, bytes) else v) for k, v in dict(r).items()} for r in cursor.fetchall()]


def _line(row: dict) -> str:
    return ", ".join(f"{k}: {str(v)[:80]}" for k, v in row.items() if v not in (None, ""))


def _preview(rows: list[dict]) -> str:
    more = f"\n… i jeszcze {len(rows) - 50}" if len(rows) > 50 else ""
    return f"Wierszy: {len(rows)}\n" + "\n".join(_line(r) for r in rows[:50]) + more


def _new_name(name: str) -> str:
    name = str(name).strip()
    if not re.fullmatch(r"[^\W\d][\w ]*", name) or name.lower().startswith("sqlite_"):
        raise ValueError(f"{name!r} can't be a table or column name: use letters, digits, _ and spaces")
    return name


def _type(values: list) -> str:
    kinds = {type(v) for v in values if v is not None}
    return "INTEGER" if kinds == {int} else "REAL" if kinds and kinds <= {int, float} else "TEXT"


def _cell(value):
    if isinstance(value, bool):
        return int(value)
    return value if value is None or isinstance(value, (str, int, float)) else json.dumps(value, ensure_ascii=False)


def _shape(rows: list, columns: list[str]) -> list[dict]:
    """Lista z wcześniejszego kroku -> wiersze o tych samych kolumnach."""
    rows = [r if isinstance(r, dict) else {"value": r} for r in rows]
    if not columns:
        names = list(dict.fromkeys(k for r in rows for k in r))
        return [{n: _cell(r.get(n)) for n in names} for r in rows]
    out: list[dict] = [{} for _ in rows]
    for line in columns:
        column, _, field = (part.strip() for part in str(line).partition("="))
        field = field or column
        if not column:
            raise ValueError(f"columns must look like column = field, got {line!r}")
        if len(field) > 1 and field[0] == field[-1] and field[0] in "'\"":
            for row in out:
                row[column] = field[1:-1]
            continue
        found = 0
        for source, row in zip(rows, out):
            try:
                row[column] = _cell(source[field] if field in source else get_path(source, field.split(".")))
                found += 1
            except ValueError:
                row[column] = None
        if not found:
            raise ValueError(f"the list has no field {field!r}; it has: {', '.join(rows[0])}")
    return out


def _where(con, table: str, conditions: list) -> tuple[str, str, list, list[str]]:
    existing = tables(con)
    name = _known(table, existing, "table")
    parts, values = [], []
    for line in conditions:
        if not str(line).strip():
            continue
        match = re.fullmatch(r"\s*(.+?)\s*(?:(>=|<=|!=|=|>|<)\s*(.*)|\s(contains)\s+(.*)|\s(not empty|empty)\s*)", str(line), re.S)
        if not match:
            raise ValueError(f"a condition must look like year > 1960, got {line!r}")
        column = _q(_known(match[1], existing[name], "column"))
        if match[6]:
            parts.append(f"COALESCE({column}, '') {'=' if match[6] == 'empty' else '<>'} ''")
        elif match[4]:
            parts.append(f"has_text({column}, ?)")
            values.append(match[5])
        else:
            parts.append(f"{column} {OPS[match[2]]} ?")
            values.append(match[3])
    return name, f" WHERE {' AND '.join(parts)}" if parts else "", values, existing[name]
