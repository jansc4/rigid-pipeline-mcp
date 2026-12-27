"""modules/files.py — klocki do plików. Dochodzą po jednym, po przeglądzie starych z blocks/."""

import json
import re
from pathlib import Path

from engine.blocks import Module, choice, file, flag, folder, long_text, new_file, number, text

MODULE = Module("files", "Pliki")


@MODULE.block("find_files", "Znajdź pliki", "Finds files in a folder. Returns a list of full paths: give save_as, "
              "then use it as the list of an each block. pattern: for example *.epub.", kind="files",
              folder=folder("Folder"), pattern=text("Wzorzec nazwy", "*"), recursive=flag("Szukaj też w podfolderach", True))
def find_files(ctx, folder, pattern, recursive):
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise ValueError(f"there is no folder {folder}")
    root = root.resolve()
    found = []
    for path in root.rglob(pattern) if recursive else root.glob(pattern):
        ctx.check_stop()
        if path.is_file():
            found.append(str(path))
    return sorted(found)


@MODULE.block("read_file", "Czytaj plik", "Reads the text of a file: plain text, epub, pdf or docx. lines: empty for the "
              "whole file, or a range such as 10-50. You see only the beginning, but save_as keeps the full text for "
              "later steps.", kind="files",
              path=file("Plik"), lines=text("Linie, np. 10-50 (puste = cały plik)", ""),
              max_chars=number("Najwięcej znaków (0 = bez limitu)", 0, advanced=True))
def read_file(ctx, path, lines, max_chars):
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"there is no file {path}")
    read = {".epub": _epub, ".pdf": _pdf, ".docx": _docx}.get(source.suffix.lower(), _plain)
    content = read(ctx, source)
    if str(lines).strip():
        content = _pick_lines(content, str(lines))
    return content[:int(max_chars)] if max_chars > 0 else content


def _pick_lines(content: str, wanted: str) -> str:
    match = re.fullmatch(r"\s*(\d+)\s*(?:([-–])\s*(\d*))?\s*", wanted)
    first = int(match[1]) if match else 0
    if not first:
        raise ValueError(f"lines must look like 10-50, got {wanted!r}")
    last = int(match[3]) if match[3] else None if match[2] else first
    if last is not None and last < first:
        raise ValueError(f"lines must look like 10-50, got {wanted!r}")
    every = content.splitlines(keepends=True)
    if first > len(every):
        raise ValueError(f"the file has only {len(every)} lines")
    return "".join(every[first - 1:last])


def _plain(ctx, path: Path) -> str:
    data = path.read_bytes()
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        content = data.decode(encoding)
    except UnicodeDecodeError:
        content = "\0"
    if "\0" in content:
        raise ValueError(f"{path.name} is not a text file (or not in UTF-8)")
    return content.replace("\r\n", "\n")


def _need_text(content: str, path: Path) -> str:
    if not content.strip():
        raise ValueError(f"there is no text in {path.name}; it may contain only pictures or scans")
    return content


def _epub(ctx, path: Path) -> str:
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


def _pdf(ctx, path: Path) -> str:
    from pypdf import PdfReader
    pages = []
    for page in PdfReader(str(path)).pages:
        ctx.check_stop()
        pages.append(page.extract_text().strip())
    return _need_text("\n\n".join(p for p in pages if p), path)


def _docx(ctx, path: Path) -> str:
    import docx
    from docx.table import Table
    lines = []
    for part in docx.Document(str(path)).iter_inner_content():
        if isinstance(part, Table):
            lines += ["\t".join(cell.text for cell in row.cells) for row in part.rows]
        else:
            lines.append(part.text)
    return _need_text("\n".join(lines), path)


@MODULE.block("write_file", "Zapisz plik", "Writes text to a file and returns its path. To save an earlier result, "
              "content is just {name}: it is written whole, never retype it. A list gets one line per item. "
              "mode: new stops if the file already exists, append adds at the end, overwrite needs the user's "
              "permission. Only text you write yourself goes in parts of about 30 lines: first new, then append.",
              kind="files", path=new_file("Plik"), content=long_text("Treść"),
              mode=choice("Tryb", {"new": "nowy plik", "append": "dopisz", "overwrite": "nadpisz"}, "new"),
              separator=text("Między elementami listy (\\n to nowa linia)", "\\n", advanced=True))
def write_file(ctx, path, content, mode, separator):
    target = Path(path).expanduser()
    if not target.is_absolute():
        raise ValueError(f"path must be a full path, got {path}")
    if target.is_dir():
        raise ValueError(f"{path} is a folder, not a file")
    if mode == "new" and target.exists():
        raise ValueError(f"the file {path} already exists; use another name, or mode append or overwrite")
    if mode == "overwrite" and target.exists():
        ctx.need_consent("overwrite", str(target))
    body = _to_text(content, separator)
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "append" and _unfinished_line(target):
        body = "\n" + body
    with open(target, {"new": "x", "append": "a", "overwrite": "w"}[mode], encoding="utf-8", newline="") as f:
        f.write(body)
    return str(target)


def _to_text(content, separator: str) -> str:
    def one(value) -> str:
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    if not isinstance(content, list):
        return one(content)
    between = str(separator).replace("\\n", "\n").replace("\\t", "\t")
    end = "\n" if content and between.endswith("\n") else ""
    return between.join(one(v) for v in content) + end


def _unfinished_line(path: Path) -> bool:
    """Czy plik kończy się w środku linii? Wtedy dopisywany tekst zaczyna nową."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with open(path, "rb") as f:
        f.seek(-1, 2)
        return f.read() != b"\n"
