"""
blocks/file_ops.py — sub-serwer FastMCP: operacje na plikach.

Montowany w gateway.py z prefiksem "files" (np. files_file_hash).
Funkcje zostają zwykłymi, wołalnymi funkcjami Pythona — dekorator
@mcp.tool() rejestruje je jako narzędzia MCP, ale nie zmienia
sygnatury ani sposobu wywołania. To ważne dla orchestratora
(blocks/orchestrator.py), który woła je bezpośrednio, bez MCP.
"""

import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("file-ops")


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()


def _fmt_size(n: int) -> str:
    x = float(n)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if x < 1024:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} PB"


@mcp.tool(annotations={
    "title": "File hash",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def file_hash(path: str) -> dict:
    """Full SHA1 of the file's contents — a stable identifier independent of the file path."""
    p = _resolve(path)
    digest = hashlib.sha1()
    with p.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return {"hash": digest.hexdigest()}


@mcp.tool(annotations={
    "title": "Find files",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def find_files(folder: str, pattern: str = "*", recursive: bool = True) -> dict:
    """Finds files matching a pattern (e.g. '*.epub') in a folder.
    Returns a list of paths — the typical 'producer' for for_each
    steps in run_pipeline: find, then do something with each result."""
    root = _resolve(folder)
    matches = root.rglob(pattern) if recursive else root.glob(pattern)
    paths = [str(p) for p in matches if p.is_file()]
    return {"paths": paths, "count": len(paths)}


@mcp.tool(annotations={
    "title": "Preview file operation",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def preview_op(action: str, src: str, dst: str | None = None) -> dict:
    """Preview of a SINGLE delete/move operation — changes nothing on disk,
    just checks whether the file exists and how big it is. Use with for_each
    to check many files at once before execute_op."""
    p = _resolve(src)
    exists = p.exists()
    if exists and action == "delete" and p.is_dir():
        size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    elif exists and p.is_file():
        size = p.stat().st_size
    else:
        size = 0
    return {"action": action, "src": str(p), "dst": dst,
            "exists": exists, "size": size, "size_human": _fmt_size(size)}


CONFIRM_TOKEN = "EXECUTE"


@mcp.tool(annotations={
    "title": "Execute file operation",
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": False,
})
def execute_op(action: str, src: str, confirm: str, log_path: str, dst: str | None = None) -> dict:
    """Executes a SINGLE delete/move operation. Requires confirm='EXECUTE' —
    without it, nothing happens. Logs every operation to log_path.
    Use with for_each (confirm and log_path shared in args across all
    items) to run on many files in one pipeline step — a single
    'EXECUTE' in the step still gates the whole series, just like it
    used to gate the whole batch."""
    if confirm != CONFIRM_TOKEN:
        return {"error": f"confirm='{CONFIRM_TOKEN}' is required — nothing was executed."}
    p = _resolve(src)
    log_file = Path(log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log_file.open("a", encoding="utf-8") as log:
            if action == "delete":
                if p.is_dir():
                    shutil.rmtree(p)
                else:
                    p.unlink()
                log.write(f"{datetime.now().isoformat()} DELETED {p}\n")
            elif action == "move":
                d = Path(dst)
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(d))
                log.write(f"{datetime.now().isoformat()} MOVED {p} -> {d}\n")
            else:
                raise ValueError(f"unknown action: {action}")
        return {"action": action, "src": str(p), "dst": dst, "ok": True}
    except Exception as e:
        return {"action": action, "src": str(p), "dst": dst, "ok": False, "error": str(e)}


@mcp.tool(annotations={
    "title": "Read file",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def read_file(path: str, start_line: int = 1, max_lines: int | None = None,
               max_chars: int | None = None) -> dict:
    """Reads a text file, optionally windowed by line range (start_line,
    max_lines) and/or capped by max_chars. total_lines tells you how
    big the file is, so you know whether/how to window a large one.
    Errors clearly on non-text files instead of returning garbage.
    Pair with for_each + build_prompts + ask_llm to summarize many
    files with a cheap local model instead of spending the calling
    agent's own context on the raw text."""
    p = _resolve(path)
    if not p.is_file():
        return {"error": f"file does not exist: {p}"}
    try:
        lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
    except UnicodeDecodeError:
        return {"error": "not a text file (failed to decode as UTF-8)"}
    total_lines = len(lines)
    end_line = (start_line - 1 + max_lines) if max_lines else total_lines
    text = "".join(lines[start_line - 1:end_line])
    truncated_by_lines = end_line < total_lines
    truncated_by_chars = False
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars]
        truncated_by_chars = True
    return {
        "path": str(p), "content": text, "total_lines": total_lines,
        "start_line": start_line, "end_line": min(end_line, total_lines),
        "truncated_by_lines": truncated_by_lines, "truncated_by_chars": truncated_by_chars,
    }


@mcp.tool(annotations={
    "title": "Write file",
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def write_file(path: str, content: str, confirm: str, mode: str = "overwrite") -> dict:
    """Writes text to a file. mode='overwrite' replaces the whole file
    (creating it if missing); mode='append' adds to the end. Requires
    confirm='EXECUTE'. Creates the parent folder if missing. path and
    content are separate arguments (not one dict like db_execute's
    params) so a for_each step can omit item_arg and spread a list of
    {"path": ..., "content": ...} dicts directly as calls to this.

    For content longer than ~30 lines, don't pass it all in one call:
    call once with mode='overwrite' for the first chunk, then once
    per remaining chunk with mode='append'. Keeps each generated
    chunk small and a failed call doesn't lose what already landed."""
    if confirm != CONFIRM_TOKEN:
        return {"error": f"confirm='{CONFIRM_TOKEN}' is required — nothing was written."}
    if mode not in ("overwrite", "append"):
        return {"error": f"unknown mode: {mode}"}
    p = _resolve(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        with p.open("a" if mode == "append" else "w", encoding="utf-8") as f:
            f.write(content)
        return {"path": str(p), "ok": True, "bytes_written": len(content.encode("utf-8"))}
    except Exception as e:
        return {"path": str(p), "ok": False, "error": str(e)}
