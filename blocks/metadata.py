"""
blocks/metadata.py — sub-serwer FastMCP: uniwersalne metadane plików
(epub, audio, PDF, DOCX). Montowany w gateway.py z prefiksem "meta".

Logika ekstrakcji 1:1 z oryginalnego server.py — zmienia się tylko
warstwa podłączenia do MCP i sygnatura get_metadata (path: str,
nie Path — jak w file_ops.py, żeby dało się to wołać z REGISTRY
tak samo jak file_hash).
"""

from datetime import datetime
from pathlib import Path

from fastmcp import FastMCP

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

mcp = FastMCP("metadata")


def _resolve(path_str: str) -> Path:
    return Path(path_str).expanduser().resolve()


def _epub_metadata(path: Path) -> dict:
    """Port z pipeline/epub_metadata.py — DC/calibre, zero LLM."""
    empty = {"title": None, "author": None, "language": None, "publisher": None,
              "isbn": None, "series": None, "cover_path": None}
    if not HAS_EBOOKLIB:
        return {"error": "ebooklib not installed"}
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
        return {"error": "mutagen not installed"}
    try:
        audio = MutagenFile(str(path), easy=True)
        if audio is None:  # nie `not audio`: plik bez tagów też jest falsy
            return {"error": "unrecognized audio format"}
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
        return {"error": "pypdf not installed"}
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
        return {"error": "python-docx not installed"}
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


@mcp.tool(annotations={
    "title": "File metadata",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def get_metadata(path: str) -> dict:
    """Universal file metadata: epub (DC/calibre), audio/m4b (tags +
    duration), PDF, DOCX. Always includes path/name/size/type; the rest
    of the fields depend on the type and are flattened (no nesting)."""
    p = _resolve(path)
    if not p.is_file():
        return {"error": f"file does not exist: {p}"}
    ext = p.suffix.lower()
    s = p.stat()
    out = {"path": str(p), "name": p.name, "size": s.st_size,
           "modified": datetime.fromtimestamp(s.st_mtime).isoformat()}
    if ext == ".epub":
        out["type"] = "epub"
        out.update(_epub_metadata(p))
    elif ext in AUDIO_EXTS:
        out["type"] = "audio"
        out.update(_audio_metadata(p))
    elif ext == ".pdf":
        out["type"] = "pdf"
        out.update(_pdf_metadata(p))
    elif ext == ".docx":
        out["type"] = "docx"
        out.update(_docx_metadata(p))
    else:
        out["type"] = "unknown"
    return out
