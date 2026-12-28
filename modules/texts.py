"""modules/texts.py — „Obróbka tekstu”: zmiany w tekście bez modelu."""

import json
import re
from dataclasses import replace

from engine.blocks import Gives, Module, choice, text

MODULE = Module("texts", "Dane i drogi")
DO = {"replace": "zamień albo usuń tekst", "take": "weź fragment od … do …", "drop": "usuń fragmenty od … do …", "drop_lines": "usuń wiersze z tekstem",
      "tidy": "usuń zbędne odstępy", "split": "podziel na listę", "join": "połącz listę"}


def _on(label: str, *do: str):
    return replace(text(label, ""), when={"do": list(do)})


@MODULE.block("edit_text", "Obróbka tekstu", "Changes a text without a model. do: replace (find, put; empty put removes it), take (only what is between start and end), "
              "drop (every part from start to end, with both), drop_lines (lines that contain find), tidy (extra spaces and empty lines), split (gives a list) or "
              "join (a list into one text). An empty start or end means the beginning or the end. \\n is a new line, \\t a tab.",
              help="Zmienia tekst bez modelu: zamienia, wycina, dzieli na listę albo łączy listę w całość.\n\n"
                   "Nie musi stać na głównej drodze, wystarczy poprowadzić przez niego wartość. Puste „Od” to początek, a puste „Do” to koniec tekstu. "
                   "Gdy przy „weź fragment” nie ma któregoś z nich, wynik jest pusty, a pozostałe zmiany zostawiają wtedy tekst bez zmian. "
                   "Nowy wiersz zapisz jako \\n. Kilka zmian zrobisz, łącząc kilka takich klocków.\n\n"
                   "Przykład: z „Zdjęcie - Anna Nowak - Opera” weź fragment od „ - ” do „ - ”, a dostaniesz samą nazwę autora.",
              kind="logic", pure=True, gives=Gives("tekst", "text", "Anna Nowak"),
              content=replace(text("Tekst albo lista", ""), type="long", takes="any"), do=choice("Co zrobić", DO, "replace"),
              find=_on("Szukany tekst", "replace", "drop_lines"), put=_on("Wstaw zamiast niego (puste = usuń)", "replace"),
              start=_on("Od (puste = od początku)", "take", "drop"), end=_on("Do (puste = do końca)", "take", "drop"),
              between=replace(text("Czym rozdzielić", "\\n"), when={"do": ["split", "join"]}),
              case=choice("Wielkość liter", {"any": "bez znaczenia", "same": "musi się zgadzać"}, "any"))
def edit_text(ctx, content, do, find, put, start, end, between, case):
    find, put, start, end, between = (str(t).replace("\\n", "\n").replace("\\t", "\t") for t in (find, put, start, end, between))
    how = 0 if case == "same" else re.IGNORECASE
    if do == "join":
        return between.join(_line(v) for v in content) if isinstance(content, list) else _line(content)
    said = "\n".join(_line(v) for v in content) if isinstance(content, list) else _line(content)
    if do in ("replace", "drop_lines") and not find:
        raise ValueError("write what text to look for")
    if do == "drop" and not (start or end):
        raise ValueError("write where the part to remove starts or ends")
    if do == "replace":
        return re.sub(re.escape(find), lambda _: put, said, flags=how)
    if do == "drop_lines":
        return "\n".join(line for line in said.split("\n") if not re.search(re.escape(find), line, how))
    if do == "tidy":
        lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in said.replace("\r\n", "\n").split("\n")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if do == "split":
        return [part.strip() for part in (re.split(re.escape(between), said, flags=how) if between else list(said)) if part.strip()]
    if do == "take":
        first = re.search(re.escape(start), said, how)
        rest = said[first.end():] if first else ""
        last = re.search(re.escape(end), rest, how) if end else None
        return (rest[:last.start()] if last else "" if end else rest).strip()
    out, at = [], 0                 # drop: szukanie po kolei, bo wzorzec „od.*?do” na długim tekście bez „do” trwałby bardzo długo
    while first := re.compile(re.escape(start), how).search(said, at):
        last = re.compile(re.escape(end), how).search(said, first.end()) if end else None
        if end and not last:
            break
        out.append(said[at:first.start()])
        at = last.end() if last else len(said)
        if not start or not end:
            break
    return "".join(out) + said[at:]


def _line(value) -> str:
    return value if isinstance(value, str) else "" if value is None else json.dumps(value, ensure_ascii=False, default=str)
