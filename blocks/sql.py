"""
blocks/sql.py — sub-serwer FastMCP: CRUD na pliku SQLite.

Montowany w gateway.py BEZ namespace (nazwy funkcji już mają prefiks
db_, więc namespace dublowałby się: db_db_query). Ten sam wzorzec co
orchestrator.mcp — FastMCP pozwala mountować wiele serwerów bez
namespace naraz, próbuje po kolei, dopóki nazwy się nie gryzą.

Bezpieczeństwo: db_execute wykonuje JEDNO zdanie na wywołanie przez
sqlite3.Cursor.execute() (nie executescript()) — sterowniki sqlite3
same odrzucają wiele zdań oddzielonych średnikiem w jednym execute(),
co blokuje klasyczny stacked-statement injection. Nie ma jeszcze
allowlisty katalogów dla db_path (ten sam brak co w file_ops.py) ani
blokady ATTACH DATABASE/PRAGMA w db_execute — świadomy kompromis,
nie przeoczenie.
"""

import re
import sqlite3
from datetime import datetime
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("sql")

CONFIRM_TOKEN = "EXECUTE"


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()


def _rows_as_dicts(cursor: sqlite3.Cursor) -> list[dict]:
    return [dict(row) for row in cursor.fetchall()]


@mcp.tool(annotations={
    "title": "Database schema",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def db_schema(db_path: str) -> dict:
    """Lists tables and their columns in a SQLite database — orientation
    before writing queries. Does not create the file if it's missing."""
    p = _resolve(db_path)
    if not p.exists():
        return {"error": f"database does not exist: {p}"}
    conn = sqlite3.connect(str(p))
    try:
        tables = []
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ):
            columns = [
                {"name": col[1], "type": col[2], "pk": bool(col[5])}
                for col in conn.execute(f"PRAGMA table_info({name})")
            ]
            tables.append({"name": name, "columns": columns})
        return {"path": str(p), "tables": tables}
    finally:
        conn.close()


@mcp.tool(annotations={
    "title": "Query database",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def db_query(db_path: str, sql: str, params: list | dict | None = None) -> dict:
    """Runs a single read-only SELECT query. Use params instead of
    formatting values into the sql string — a list for '?' positional
    placeholders, or a dict for ':name' named placeholders. The dict
    form is what makes for_each useful here: a for_each step with
    item_arg='params' over a list of row-dicts (e.g. from get_metadata)
    binds each dict directly — extra keys not referenced by the sql
    are simply ignored."""
    stmt = sql.strip().rstrip(";")
    if not re.match(r"^\s*SELECT\b", stmt, re.IGNORECASE):
        return {"error": "Only SELECT statements are allowed (read-only guard)."}
    p = _resolve(db_path)
    if not p.exists():
        return {"error": f"database does not exist: {p}"}
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(stmt, params or [])
        rows = _rows_as_dicts(cur)
        return {"rows": rows, "count": len(rows)}
    except Exception as e:
        return {"error": str(e)}
    finally:
        conn.close()


@mcp.tool(annotations={
    "title": "Execute database statement",
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": False,
})
def db_execute(db_path: str, sql: str, confirm: str, log_path: str, params: list | dict | None = None) -> dict:
    """Runs a single SQL statement that isn't SELECT — CREATE TABLE,
    INSERT, UPDATE, DELETE, ALTER, DROP. Requires confirm='EXECUTE'.
    Creates the database file (and its parent folder) if it doesn't
    exist yet — this is how you create a new database: CREATE TABLE
    against a path that doesn't exist yet. One statement per call.
    params: a list for '?' positional placeholders, or a dict for
    ':name' named placeholders — write a whole row with one call by
    pairing a for_each step (item_arg='params') over a list of
    row-dicts with an INSERT using ':name' placeholders matching the
    dict's keys. confirm/log_path go in args, shared across every
    item in for_each — one 'EXECUTE' in the step still gates the whole
    series. Logs every statement to log_path."""
    if confirm != CONFIRM_TOKEN:
        return {"error": f"confirm='{CONFIRM_TOKEN}' is required — nothing was executed."}
    stmt = sql.strip().rstrip(";")
    if re.match(r"^\s*SELECT\b", stmt, re.IGNORECASE):
        return {"error": "db_execute is for writes — use db_query for SELECT."}
    p = _resolve(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    log_file = Path(log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    try:
        cur = conn.execute(stmt, params or [])
        conn.commit()
        with log_file.open("a", encoding="utf-8") as log:
            log.write(f"{datetime.now().isoformat()} {p} :: {stmt} :: params={params}\n")
        return {"ok": True, "rows_affected": cur.rowcount, "last_insert_id": cur.lastrowid}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
