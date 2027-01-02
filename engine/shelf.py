"""
engine/shelf.py — półka: zapisane klocki z kodem, do wstawiania w innych makrach.

Na półce leży kopia ustawień klocka z nazwą i opisem, a wstawiony klocek jest kopią tej kopii.
Dzięki temu późniejsza zmiana na półce nie psuje makr, które już działają. Zgoda na kod nie
przechodzi z półki: każde makro pyta o nią samo.
"""

import copy
import json
import time
import uuid

from engine import macros as m
from engine.macros import MacroError

CODE = ("python", "bash", "sql")      # typy pól, po których poznajemy klocek z kodem


class Shelf:
    def shelf(self) -> list[dict]:
        """Własne klocki i gotowe przykłady, tak jak pokazuje je okno."""
        from modules._code_examples import EXAMPLES
        ready = [{"id": f"ready-{n}", "name": name, "desc": desc, "block": "python", "args": {"code": code}, "ready": True}
                 for n, (name, desc, code) in enumerate(EXAMPLES)]
        return [x for x in [*sorted(self._shelf(), key=lambda x: x["name"].casefold()), *ready] if x["block"] in self.blocks]

    def shelf_do(self, do: str, **args) -> str:
        """save, change albo remove; oddaje id zapisanego klocka."""
        if do not in ("save", "change", "remove"):
            raise MacroError(f"unknown shelf operation {do!r}")
        with self.lock:
            return getattr(self, f"_shelf_{do}")(**args)

    def _shelf_save(self, macro: str, step: str, name: str, desc: str = "", replace: bool = False) -> str:
        x = self._macro(macro)
        found = m.find(x, m.step_id(x, step))
        block = self.blocks.get(found["block"])
        code = next((n for n, f in block.fields.items() if f.type in CODE), None) if block else None
        if not code:
            raise MacroError("only a block with code can be saved on the shelf")
        if not str(found["args"].get(code) or "").strip():
            raise MacroError("there is no code to save yet")
        items = self._shelf()
        name = _name(name)
        old = _same(items, name)
        if old and not replace:
            raise MacroError(f"the shelf already has a block named {old['name']!r}")
        new = {"id": old["id"] if old else uuid.uuid4().hex[:8], "name": name, "desc": str(desc).strip(), "block": found["block"],
               "args": copy.deepcopy(found["args"]), "saved": time.time()}
        if old:
            self._shelf_trash(old)
        self._shelf_write([*(i for i in items if i is not old), new])
        return new["id"]

    def _shelf_change(self, id: str, name: str | None = None, desc: str | None = None) -> str:
        items = self._shelf()
        item = _find(items, id)
        if name is not None:
            other = _same(items, _name(name))
            if other and other is not item:
                raise MacroError(f"the shelf already has a block named {other['name']!r}")
            item["name"] = _name(name)
        if desc is not None:
            item["desc"] = str(desc).strip()
        self._shelf_write(items)
        return id

    def _shelf_remove(self, id: str) -> str:
        items = self._shelf()
        item = _find(items, id)
        self._shelf_trash(item)
        self._shelf_write([i for i in items if i is not item])
        return id

    def _shelf(self) -> list[dict]:
        path = self.folder / "shelf.json"
        try:
            return json.loads(path.read_text("utf-8"))["items"]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError):
            path.replace(path.with_suffix(".broken"))       # nie kasujemy, ale okno ma działać
            return []

    def _shelf_write(self, items: list[dict]) -> None:
        m.write_json(self.folder / "shelf.json", {"items": items})
        self._touch()

    def _shelf_trash(self, item: dict) -> None:
        """Usunięty albo zastąpiony klocek zostaje w trash/, jak usunięte makra."""
        m.write_json(self.folder / "trash" / f"shelf-{item['id']}-{time.time_ns()}.json", item)


def _name(name: str) -> str:
    name = " ".join(str(name or "").split())
    if not name or len(name) > 80:
        raise MacroError("a block on the shelf needs a name of up to 80 characters")
    return name


def _same(items: list[dict], name: str) -> dict | None:
    return next((i for i in items if i["name"].casefold() == name.casefold()), None)


def _find(items: list[dict], id: str) -> dict:
    found = next((i for i in items if i["id"] == id), None)
    if not found:
        raise MacroError("this block is no longer on the shelf")
    return found
