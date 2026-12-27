"""modules/_metadata.py — dane z epub, audio, PDF i DOCX pod wspólnymi nazwami."""

import re
from pathlib import Path

from modules._documents import epub_chapters, open_epub

AUDIO = {".mp3", ".m4a", ".m4b", ".flac", ".ogg", ".wav", ".aac", ".opus", ".wma"}


def describe(ctx, path: Path) -> dict:
    """Tylko pola, które udało się odczytać; resztę uzupełnia klocek."""
    ext = path.suffix.lower()
    if ext in AUDIO:
        return _audio(path)
    read = {".epub": _epub, ".pdf": _pdf, ".docx": _docx}.get(ext)
    return read(ctx, path) if read else {}


def _year(value) -> str:
    found = re.search(r"(?<!\d)(1[4-9]|20)\d\d", str(value or ""))
    return found[0] if found else ""


def _epub(ctx, path: Path) -> dict:
    book = open_epub(path)

    def every(name: str) -> list[str]:
        return [str(value).strip() for value, _ in book.get_metadata("DC", name) if value]

    def isbn() -> str:
        for value, attrs in book.get_metadata("DC", "identifier"):
            scheme = " ".join(str(v) for k, v in attrs.items() if k.endswith("scheme"))
            if "isbn" in f"{scheme} {value}".lower():
                return re.sub(r"(?i)^(urn:)?isbn:?\s*", "", value or "")
        return ""

    series = next((attrs.get("content") for _, attrs in book.get_metadata("OPF", "meta")
                   if attrs.get("name") == "calibre:series"), "")
    return {"type": "epub", "title": "".join(every("title")[:1]), "author": ", ".join(every("creator")),
            "language": "".join(every("language")[:1]), "publisher": "".join(every("publisher")[:1]),
            "year": _year("".join(every("date")[:1])), "genre": ", ".join(every("subject")), "series": series,
            "isbn": isbn(), "chapters": [title for title, _ in epub_chapters(ctx, book)]}


def _audio(path: Path) -> dict:
    from mutagen import File
    audio = File(str(path), easy=True)
    if audio is None:                               # nie `not audio`: plik bez tagów też jest falsy
        raise ValueError(f"{path.name} is not a readable audio file")

    def tag(name: str) -> str:
        return ", ".join(str(v) for v in (audio.get(name) or []))

    seconds = getattr(audio.info, "length", 0) or 0
    return {"type": "audio", "title": tag("title"), "author": tag("artist") or tag("albumartist"), "album": tag("album"),
            "track": tag("tracknumber").split("/")[0], "genre": tag("genre"), "year": _year(tag("date")),
            "seconds": round(seconds, 1)}


def _pdf(ctx, path: Path) -> dict:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    meta = reader.metadata or {}
    return {"type": "pdf", "title": str(meta.get("/Title") or ""), "author": str(meta.get("/Author") or ""),
            "year": _year(meta.get("/CreationDate")), "pages": len(reader.pages)}


def _docx(ctx, path: Path) -> dict:
    import docx
    about = docx.Document(str(path)).core_properties
    return {"type": "docx", "title": about.title or "", "author": about.author or "",
            "year": str(about.created.year) if about.created else "", "language": about.language or "",
            "genre": about.category or ""}
