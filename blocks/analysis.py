"""
blocks/analysis.py — sub-serwer FastMCP: rozeznanie w folderze
(skład wg rozszerzeń + drzewo struktury). Montowany w gateway.py
z prefiksem "fs". Logika 1:1 z oryginalnego server.py.
"""

from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("analysis")

DEPENDENCY_DIRS = {
    "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".tox", ".ipynb_checkpoints", ".parcel-cache", ".next", ".nuxt", ".turbo",
    "bower_components", ".gradle", ".dart_tool", ".terraform", "Pods",
    ".sass-cache", ".eslintcache", "__pypackages__", ".venv", "venv",
}


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()


def _fmt_size(n: int) -> str:
    x = float(n)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if x < 1024:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} PB"


def _extension_breakdown(folder: Path, skip_dirs: set[str]) -> tuple[list[dict], int, int]:
    stats: dict[str, list[int]] = {}
    total_size = 0
    total_count = 0
    for f in folder.rglob("*"):
        if skip_dirs and any(part in skip_dirs for part in f.relative_to(folder).parts[:-1]):
            continue
        if f.is_file():
            ext = f.suffix.lower() if f.suffix else "(no extension)"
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
        node["error"] = "access denied"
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


@mcp.tool(annotations={
    "title": "Folder analysis",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def analyze_folder(path: str, max_depth: int = 3, max_items: int = 25,
                    skip_dependency_dirs: bool = True) -> dict:
    """Breakdown of a folder by file extension (count/size/%) + a
    structure tree. Skips dependency folders (node_modules, .venv,
    etc.) by default."""
    p = _resolve(path)
    if not p.is_dir():
        return {"error": f"not a folder: {p}"}
    skip_dirs = DEPENDENCY_DIRS if skip_dependency_dirs else set()
    breakdown, count, size = _extension_breakdown(p, skip_dirs)
    return {
        "path": str(p), "total_files": count, "total_size": size,
        "total_size_human": _fmt_size(size), "extensions": breakdown,
        "tree": _build_tree(p, 1, max_depth, max_items, skip_dirs),
    }
