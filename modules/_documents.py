"""modules/_documents.py — tekst z epub, PDF i DOCX dla klocków read_file i get_metadata."""

import re
from pathlib import Path
from urllib.parse import unquote


def _need_text(content: str, path: Path) -> str:
    if not content.strip():
        raise ValueError(f"there is no text in {path.name}; it may contain only pictures or scans")
    return content


def open_epub(path: Path):
    from ebooklib import epub
    try:
        return epub.read_epub(str(path), options={"ignore_ncx": False})
    except Exception:                               # zepsuty spis treści nie przeszkadza w czytaniu
        return epub.read_epub(str(path), options={"ignore_ncx": True})


def epub_chapters(ctx, book) -> list[tuple[str, str]]:
    """(tytuł, tekst) w kolejności czytania. Rozdział to jeden plik wewnątrz epuba;
    pliki bez tekstu (np. okładka) pomijamy, więc numery są takie same wszędzie."""
    from ebooklib import epub
    titles: dict[str, list[str]] = {}

    def collect(entries) -> None:
        for entry in entries:
            if isinstance(entry, (tuple, list)):
                collect(entry[:1])
                collect(entry[1])
            elif getattr(entry, "href", None) and entry.title:
                titles.setdefault(unquote(entry.href).split("#")[0].rsplit("/", 1)[-1], []).append(entry.title.strip())

    toc = book.toc or []
    collect(toc if isinstance(toc, (list, tuple)) else [toc])     # jeden wpis bywa podany bez listy
    chapters = []
    for item_id, _ in book.spine:
        ctx.check_stop()
        item = book.get_item_with_id(item_id)
        if item is None or isinstance(item, epub.EpubNav):
            continue
        content = _html_text(item.get_content())
        if content:
            named = titles.get(item.get_name().rsplit("/", 1)[-1], [])
            chapters.append((" / ".join(named[:3]) or content.split("\n", 1)[0][:80], content))
    return chapters


def read_epub(ctx, path: Path, wanted: str = "") -> str:
    """Wybrane rozdziały (albo wszystkie), oddzielone pustą linią."""
    chapters = epub_chapters(ctx, open_epub(path))
    _need_text("".join(c for _, c in chapters), path)
    return "\n\n".join(chapters[n - 1][1] for n in pick_numbers(wanted, len(chapters)))


def pick_numbers(wanted: str, count: int) -> list[int]:
    """'1, 3-5' -> [1, 3, 4, 5]; puste -> wszystkie."""
    if not wanted.strip():
        return list(range(1, count + 1))
    found: list[int] = []
    for part in wanted.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:[-–]\s*(\d+)\s*)?", part)
        if not match:
            raise ValueError(f"chapters must look like 1,3-5, got {wanted!r}")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= count:
            raise ValueError(f"this book has chapters 1-{count}, got {part.strip()}")
        found += [n for n in range(first, last + 1) if n not in found]
    return found


BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "blockquote", "section", "article", "pre", "hr", "dt", "dd"}


def _html_text(html: bytes) -> str:
    """Tekst strony: każdy akapit w osobnej linii."""
    from lxml import etree
    root = etree.fromstring(html, etree.HTMLParser(encoding="utf-8"))
    body = root.find(".//body") if root is not None else None
    if body is None:
        return ""
    parts: list[str] = []

    def walk(node) -> None:
        skip = not isinstance(node.tag, str) or node.tag in ("script", "style")     # komentarz albo kod
        line = not skip and node.tag in BLOCKS
        if line:
            parts.append("\n")
        if not skip:
            parts.append("\n" if node.tag == "br" else re.sub(r"\s+", " ", node.text or ""))
            for child in node:
                walk(child)
        if line:
            parts.append("\n")
        parts.append(re.sub(r"\s+", " ", node.tail or ""))

    walk(body)
    return "\n".join(line.strip() for line in "".join(parts).split("\n") if line.strip())


def read_pdf(ctx, path: Path) -> str:
    from pypdf import PdfReader
    pages = []
    for page in PdfReader(str(path)).pages:
        ctx.check_stop()
        pages.append(page.extract_text().strip())
    return _need_text("\n\n".join(p for p in pages if p), path)


def read_docx(ctx, path: Path) -> str:
    import docx
    from docx.table import Table
    lines = []
    for part in docx.Document(str(path)).iter_inner_content():
        if isinstance(part, Table):
            lines += ["\t".join(cell.text for cell in row.cells) for row in part.rows]
        else:
            lines.append(part.text)
    return _need_text("\n".join(lines), path)
