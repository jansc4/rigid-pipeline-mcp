"""modules/_documents.py — tekst z epub, PDF i DOCX dla klocka read_file."""

import re
from pathlib import Path


def _need_text(content: str, path: Path) -> str:
    if not content.strip():
        raise ValueError(f"there is no text in {path.name}; it may contain only pictures or scans")
    return content


def read_epub(ctx, path: Path) -> str:
    """Rozdziały w kolejności czytania, oddzielone pustą linią."""
    from ebooklib import epub
    book = epub.read_epub(str(path), options={"ignore_ncx": True})
    chapters = []
    for item_id, _ in book.spine:
        ctx.check_stop()
        item = book.get_item_with_id(item_id)
        if item is not None and not isinstance(item, epub.EpubNav):
            chapters.append(_html_text(item.get_content()))
    return _need_text("\n\n".join(c for c in chapters if c), path)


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
