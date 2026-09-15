"""
rigid-pipeline-mcp — biblioteka klocków MCP dla agentów.

Zamiast agent za każdym razem pisze jednorazowy skrypt "żeby zobaczyć co
jest w folderze" (metadane, hash, bezpieczne kasowanie/przenoszenie,
zapytanie SQL) — dzwoni tu. Zwraca strukturalny JSON, nie tekst do
czytania przez człowieka (to różni ten serwer od cleaning-tool-windows,
którego get_metadata zwraca sformatowany tekst).

Kod źródłowy, z którego portowano logikę (bez modyfikacji tam gdzie się dało):
- hashowanie:        /home/jan/projects/rigid-pipeline/pipeline/file_id.py
- metadane epub:      /home/jan/projects/rigid-pipeline/pipeline/epub_metadata.py
- bezpieczne kasowanie: /home/jan/projects/rigid-pipeline/experiments/cleanup_sidecars.py
  (tu: uogólnione na dowolne operacje move/delete, nie tylko martwe sidecary)
- metadane audio/pdf/docx: /home/jan/projects/mcp_cleaning_tool/server.py::_get_metadata
  (tu: bez win32, zwraca dict zamiast tekstu)

Zob. też: [[pipeline-blocks]] w Obsidianie — plan i lista kandydatów na klocki.
"""

import asyncio
import hashlib
import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import mcp.server.stdio
import mcp.types as types
from mcp.server import Server

# ── opcjonalne zależności ────────────────────────────────────────────────
try:
    from mutagen import File as MutagenFile
    HAS_MUTAGEN = True
except ImportError:
    HAS_MUTAGEN = False

try:
    from ebooklib import epub
    HAS_EBOOKLIB = True
except ImportError:
    HAS_EBOOKLIB = False

try:
    from pypdf import PdfReader
    HAS_PYPDF = True
except ImportError:
    HAS_PYPDF = False

try:
    import docx
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False

AUDIO_EXTS = {".mp3", ".m4a", ".m4b", ".flac", ".ogg", ".wav", ".aac", ".opus", ".wma"}


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()


def _fmt_size(n: int) -> str:
    x = float(n)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if x < 1024:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} PB"

# ── klocek: file_hash ─────────────────────────────────────────────────────
# Verbatim z pipeline/file_id.py — pełny SHA1 zawartości, nie ścieżki/rozmiaru,
# żeby wynik przetrwał przenoszenie/reorganizację plików.

def file_hash(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


# ── klocek: get_metadata ─────────────────────────────────────────────────

def _epub_metadata(path: Path) -> dict:
    """Port z pipeline/epub_metadata.py — DC/calibre, zero LLM."""
    empty = {"title": None, "author": None, "language": None, "publisher": None,
              "isbn": None, "series": None, "cover_path": None}
    if not HAS_EBOOKLIB:
        return {"error": "ebooklib niezainstalowany"}
    try:
        book = epub.read_epub(str(path), options={"ignore_ncx": True})
    except Exception as e:
        return {**empty, "error": str(e)}

    def first(ns: str, name: str):
        values = book.get_metadata(ns, name)
        return values[0][0] if values else None

    def isbn():
        for value, attrs in book.get_metadata("DC", "identifier"):
            scheme = (attrs.get("scheme") or attrs.get("opf:scheme") or "").lower()
            if "isbn" in scheme or "isbn" in (value or "").lower():
                return value
        return None

    def calibre_series():
        for value, attrs in book.get_metadata("OPF", "meta"):
            if attrs.get("name") == "calibre:series":
                return attrs.get("content")
        return None

    try:
        return {
            "title": first("DC", "title"), "author": first("DC", "creator"),
            "language": first("DC", "language"), "publisher": first("DC", "publisher"),
            "isbn": isbn(), "series": calibre_series(),
        }
    except Exception as e:
        return {**empty, "error": str(e)}


def _audio_metadata(path: Path) -> dict:
    if not HAS_MUTAGEN:
        return {"error": "mutagen niezainstalowany"}
    try:
        audio = MutagenFile(str(path), easy=True)
        if not audio:
            return {"error": "nie rozpoznano formatu audio"}
        tags = {t: ", ".join(str(v) for v in audio.get(t))
                for t in ["title", "artist", "album", "date", "genre", "tracknumber"]
                if audio.get(t)}
        info = getattr(audio, "info", None)
        if info is not None:
            if hasattr(info, "length"):
                tags["duration_sec"] = round(info.length, 1)
            if hasattr(info, "bitrate"):
                tags["bitrate_kbps"] = info.bitrate // 1000 if info.bitrate > 1000 else info.bitrate
        return tags
    except Exception as e:
        return {"error": str(e)}


def _pdf_metadata(path: Path) -> dict:
    if not HAS_PYPDF:
        return {"error": "pypdf niezainstalowany"}
    try:
        reader = PdfReader(str(path))
        out = {"pages": len(reader.pages)}
        meta = reader.metadata or {}
        for k, key in [("/Title", "title"), ("/Author", "author"),
                        ("/Creator", "creator"), ("/CreationDate", "created")]:
            if meta.get(k):
                out[key] = meta.get(k)
        return out
    except Exception as e:
        return {"error": str(e)}


def _docx_metadata(path: Path) -> dict:
    if not HAS_DOCX:
        return {"error": "python-docx niezainstalowany"}
    try:
        doc = docx.Document(str(path))
        props = doc.core_properties
        out = {"paragraphs": len(doc.paragraphs)}
        if props.title: out["title"] = props.title
        if props.author: out["author"] = props.author
        if props.created: out["created"] = str(props.created)
        return out
    except Exception as e:
        return {"error": str(e)}


def get_metadata(path: Path) -> dict:
    """Uniwersalny ekstraktor: jeden ustandaryzowany dict niezależnie od
    typu pliku. Zawsze zawiera path/name/size/type; reszta pól zależy od
    typu i jest spłaszczona (bez zagnieżdżania)."""
    if not path.is_file():
        return {"error": f"plik nie istnieje: {path}"}
    ext = path.suffix.lower()
    s = path.stat()
    out = {"path": str(path), "name": path.name, "size": s.st_size,
           "modified": datetime.fromtimestamp(s.st_mtime).isoformat()}
    if ext == ".epub":
        out["type"] = "epub"
        out.update(_epub_metadata(path))
    elif ext in AUDIO_EXTS:
        out["type"] = "audio"
        out.update(_audio_metadata(path))
    elif ext == ".pdf":
        out["type"] = "pdf"
        out.update(_pdf_metadata(path))
    elif ext == ".docx":
        out["type"] = "docx"
        out.update(_docx_metadata(path))
    else:
        out["type"] = "unknown"
    return out

# ── klocek: safe_file_op (preview / execute) ─────────────────────────────
# Uogólnienie wzorca z experiments/cleanup_sidecars.py: dry-run domyślnie,
# execute wymaga tokenu potwierdzenia, KAŻDA operacja jest logowana (to był
# brak w usun_trwale.py, który spowodował wcześniejszą utratę danych bez
# możliwości ustalenia co się stało).

CONFIRM_TOKEN = "WYKONAJ"


def _op_size(op: dict) -> int:
    p = Path(op["src"])
    if op["action"] == "delete" and p.is_dir():
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    return p.stat().st_size if p.exists() and p.is_file() else 0


def preview_file_op(operations: list[dict]) -> dict:
    """operations: [{"action": "delete"|"move", "src": str, "dst": str?}]
    Nic nie zmienia na dysku — tylko podgląd + rozmiar."""
    results = []
    total_size = 0
    for op in operations:
        src = Path(op["src"])
        exists = src.exists()
        size = _op_size(op) if exists else 0
        total_size += size
        results.append({**op, "exists": exists, "size": size})
    return {"operations": results, "count": len(results),
            "total_size": total_size, "total_size_human": _fmt_size(total_size)}


def execute_file_op(operations: list[dict], confirm: str, log_path: str) -> dict:
    if confirm != CONFIRM_TOKEN:
        return {"error": f"Wymagany confirm='{CONFIRM_TOKEN}' — nic nie wykonano."}

    log_file = Path(log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    done, errors = [], []
    with log_file.open("a", encoding="utf-8") as log:
        log.write(f"\n=== {datetime.now().isoformat()} ===\n")
        for op in operations:
            src = Path(op["src"])
            try:
                if op["action"] == "delete":
                    if src.is_dir():
                        shutil.rmtree(src)
                    else:
                        src.unlink()
                    log.write(f"USUNIETO {src}\n")
                elif op["action"] == "move":
                    dst = Path(op["dst"])
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
                    log.write(f"PRZENIESIONO {src} -> {dst}\n")
                else:
                    raise ValueError(f"nieznana akcja: {op['action']}")
                done.append(op)
            except Exception as e:
                log.write(f"BLAD {src}: {e}\n")
                errors.append({**op, "error": str(e)})
    return {"done": len(done), "errors": errors, "log_path": str(log_file)}


# ── klocek: sql_query (read-only guard) ──────────────────────────────────

def sql_query(db_path: str, sql: str) -> dict:
    stmt = sql.strip().rstrip(";")
    if not re.match(r"^\s*SELECT\b", stmt, re.IGNORECASE):
        return {"error": "Dozwolone są tylko zapytania SELECT (read-only guard)."}
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(stmt).fetchall()]
        conn.close()
        return {"rows": rows, "count": len(rows)}
    except Exception as e:
        return {"error": str(e)}

# ── MCP server ────────────────────────────────────────────────────────────

server = Server("rigid-pipeline-mcp")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="get_metadata",
            description="Uniwersalne metadane pliku: epub (DC/calibre), audio/m4b (tagi+długość), PDF, DOCX. Zwraca JSON.",
            inputSchema={"type": "object",
                "properties": {"path": {"type": "string"}}, "required": ["path"]},
        ),
        types.Tool(
            name="file_hash",
            description="Pełny SHA1 zawartości pliku — stabilny identyfikator niezależny od ścieżki.",
            inputSchema={"type": "object",
                "properties": {"path": {"type": "string"}}, "required": ["path"]},
        ),
        types.Tool(
            name="preview_file_op",
            description="Podgląd batcha operacji delete/move (bez zmian na dysku) — rozmiar, czy pliki istnieją.",
            inputSchema={"type": "object", "properties": {
                "operations": {"type": "array", "items": {"type": "object",
                    "properties": {"action": {"enum": ["delete", "move"]},
                                    "src": {"type": "string"}, "dst": {"type": "string"}},
                    "required": ["action", "src"]}}},
                "required": ["operations"]},
        ),
        types.Tool(
            name="execute_file_op",
            description=f"Wykonuje batch delete/move. Wymaga confirm='{CONFIRM_TOKEN}'. Loguje każdą operację do log_path.",
            inputSchema={"type": "object", "properties": {
                "operations": {"type": "array", "items": {"type": "object",
                    "properties": {"action": {"enum": ["delete", "move"]},
                                    "src": {"type": "string"}, "dst": {"type": "string"}},
                    "required": ["action", "src"]}},
                "confirm": {"type": "string"},
                "log_path": {"type": "string"}},
                "required": ["operations", "confirm", "log_path"]},
        ),
        types.Tool(
            name="analyze_folder",
            description="Skład folderu wg rozszerzeń (liczba/rozmiar/%) + drzewo struktury. Domyślnie pomija foldery-zależności (node_modules, .venv itd.).",
            inputSchema={"type": "object", "properties": {
                "path": {"type": "string"},
                "max_depth": {"type": "integer", "default": 3},
                "max_items": {"type": "integer", "default": 25},
                "skip_dependency_dirs": {"type": "boolean", "default": True}},
                "required": ["path"]},
        ),
        types.Tool(
            name="sql_query",
            description="Zapytanie SELECT (read-only) do lokalnej bazy SQLite. Zwraca JSON z wierszami.",
            inputSchema={"type": "object",
                "properties": {"db_path": {"type": "string"}, "sql": {"type": "string"}},
                "required": ["db_path", "sql"]},
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[types.TextContent]:
    try:
        result = _dispatch(name, arguments)
    except Exception as e:
        result = {"error": str(e)}
    return [types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]


def _dispatch(name: str, args: dict) -> Any:
    if name == "get_metadata":
        return get_metadata(_resolve(args["path"]))
    if name == "file_hash":
        return {"hash": file_hash(_resolve(args["path"]))}
    if name == "preview_file_op":
        return preview_file_op(args["operations"])
    if name == "execute_file_op":
        return execute_file_op(args["operations"], args["confirm"], args["log_path"])
    if name == "analyze_folder":
        return analyze_folder(_resolve(args["path"]), args.get("max_depth", 3),
                               args.get("max_items", 25), args.get("skip_dependency_dirs", True))
    if name == "sql_query":
        return sql_query(args["db_path"], args["sql"])
    raise ValueError(f"nieznane narzedzie: {name}")


async def main():
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


# ── klocek: analyze_folder ────────────────────────────────────────────────
# Port z /home/jan/projects/utils/analiza_folderu.py — skład wg rozszerzeń +
# drzewo. Zamiast ładnego tekstu (rich) zwraca JSON, do dalszego przetwarzania.
# DEPENDENCY_DIRS: lista bezwarunkowa z usun_zaleznosci.py (tylko do
# oznaczania/pomijania w analizie — to narzędzie niczego nie usuwa).

DEPENDENCY_DIRS = {
    "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".tox", ".ipynb_checkpoints", ".parcel-cache", ".next", ".nuxt", ".turbo",
    "bower_components", ".gradle", ".dart_tool", ".terraform", "Pods",
    ".sass-cache", ".eslintcache", "__pypackages__", ".venv", "venv",
}


def _extension_breakdown(folder: Path, skip_dirs: set[str]) -> tuple[list[dict], int, int]:
    stats: dict[str, list[int]] = {}
    total_size = 0
    total_count = 0
    for f in folder.rglob("*"):
        if skip_dirs and any(part in skip_dirs for part in f.relative_to(folder).parts[:-1]):
            continue
        if f.is_file():
            ext = f.suffix.lower() if f.suffix else "(brak rozszerzenia)"
            size = f.stat().st_size
            c, s = stats.get(ext, [0, 0])
            stats[ext] = [c + 1, s + size]
            total_size += size
            total_count += 1
    breakdown = [{"ext": ext, "count": c, "size": s, "size_human": _fmt_size(s),
                  "pct": round(s / total_size * 100, 1) if total_size else 0.0}
                 for ext, (c, s) in sorted(stats.items(), key=lambda kv: kv[1][1], reverse=True)]
    return breakdown, total_count, total_size


def _build_tree(path: Path, depth: int, max_depth: int, max_items: int, skip_dirs: set[str]) -> dict:
    node = {"name": path.name, "type": "dir", "children": []}
    if depth > max_depth:
        node["truncated"] = "max_depth"
        return node
    try:
        entries = sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except PermissionError:
        node["error"] = "brak dostepu"
        return node

    shown, hidden = entries[:max_items], entries[max_items:]
    for e in shown:
        if e.is_dir():
            if e.name in skip_dirs:
                node["children"].append({"name": e.name, "type": "dir", "dependency_dir": True})
            else:
                node["children"].append(_build_tree(e, depth + 1, max_depth, max_items, skip_dirs))
        else:
            node["children"].append({"name": e.name, "type": "file", "size": e.stat().st_size})
    if hidden:
        node["more"] = len(hidden)
    return node


def analyze_folder(path: Path, max_depth: int = 3, max_items: int = 25,
                    skip_dependency_dirs: bool = True) -> dict:
    if not path.is_dir():
        return {"error": f"nie jest folderem: {path}"}
    skip_dirs = DEPENDENCY_DIRS if skip_dependency_dirs else set()
    breakdown, count, size = _extension_breakdown(path, skip_dirs)
    return {
        "path": str(path), "total_files": count, "total_size": size,
        "total_size_human": _fmt_size(size), "extensions": breakdown,
        "tree": _build_tree(path, 1, max_depth, max_items, skip_dirs),
    }


if __name__ == "__main__":
    asyncio.run(main())
