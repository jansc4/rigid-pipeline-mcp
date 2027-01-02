"""
engine/ahead.py — zgody z góry: klocek „Zgody z góry”, czyli „-y” dla makra.

Włącza je człowiek w oknie. ahead.json pamięta podpis makra (i makr w nim wstawionych),
na które się zgodził. Po zmianie człowieka podpis się odnawia, a po zmianie modelu już nie
pasuje, więc makro znowu pyta. Zgoda działa tylko w tym makrze i w tym, co ono wstawia,
nigdy w krokach, które model wykonuje osobno (macro_do).
"""

import hashlib
import json

from engine import macros as m
from engine.macros import MacroError

COVERS = {"screen": ("screen",), "browser": ("browser",), "clipboard": ("clipboard",), "bash": ("bash",), "python": ("python",),
          "files": ("move", "copy"), "overwrite": ("overwrite",), "delete": ("delete",), "rows": ("delete_rows", "sql"), "values": ("bash_values",)}
# gdy model sam podał wartości parametrów, może zmienić, czego dotyczy krok, więc o pliki i bazę makro wtedy pyta
MODEL_VALUES = ("screen", "browser", "clipboard", "bash", "python")
USED_BY = {"read_clipboard": "clipboard", "python": "python", "move_files": "files", "copy_files": "files", "write_file": "overwrite",
           "delete_files": "delete", "delete_rows": "rows", "sql": "rows"}
MODULES = {"screen": "screen", "sight": "screen", "browser": "browser", "my_browser": "browser"}
LOOKS = ("x", "y", "w", "h", "title", "mark", "face", "closed", "gap", "room")         # nie zmieniają tego, co makro robi


class Ahead:
    def __init__(self, engine):
        self.engine, self.file = engine, engine.folder / "ahead.json"
        self.keep: list[str] = []       # co zostaje włączone po trwającej zmianie człowieka
        try:
            self.signed: dict[str, str] = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            self.signed = {}

    @staticmethod
    def step(x: dict) -> dict | None:
        return next((s for s in x["steps"] if s["block"] == "allow_ahead"), None)

    def _inside(self, x: dict) -> list[dict]:
        """To makro i wszystkie wstawione w nie makra."""
        found, todo = {}, [x]
        while todo:
            here = todo.pop()
            if here["id"] not in found:
                found[here["id"]] = here
                todo += [inner for s, _ in m.walk(here["steps"]) if s["block"] == "macro" and (inner := self.engine.macros.get(s["args"].get("macro", "")))]
        return list(found.values())

    def _sign(self, x: dict) -> str:
        def plain(value):
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items() if not ("block" in value and k in LOOKS)}
            return [plain(v) for v in value] if isinstance(value, list) else value
        every = sorted(([y["id"], plain(y["steps"]), y["params"], sorted([w["from"], w["to"]] for w in y.get("wires") or []), y.get("memory")]
                        for y in self._inside(x)), key=lambda part: part[0])
        return hashlib.sha256(json.dumps(every, sort_keys=True, default=str).encode()).hexdigest()

    def is_on(self, x: dict) -> bool:
        signed = self.signed.get(x["id"])
        return bool(signed and self.step(x)) and signed == self._sign(x)

    def _save(self) -> None:
        m.write_json(self.file, self.signed)
        self.engine._touch()

    def switch(self, x: dict, on: bool) -> None:
        if not self.step(x):
            raise MacroError("this macro has no block with permissions")
        if on:
            self.signed[x["id"]] = self._sign(x)
        else:
            self.signed.pop(x["id"], None)
        self._save()

    def before(self, by: str) -> None:
        """Przed każdą zmianą makra."""
        self.keep = [mid for mid in self.signed if (x := self.engine.macros.get(mid)) and self.is_on(x)] if by == "user" else []

    def after(self) -> None:
        keep, self.keep = self.keep, []
        new = {mid: self._sign(x) for mid in keep if (x := self.engine.macros.get(mid))}
        if any(self.signed.get(mid) != sign for mid, sign in new.items()):
            self.signed.update(new)
            self._save()

    def forget(self, mid: str) -> None:
        if self.signed.pop(mid, None):
            self._save()

    def _ticked(self, x: dict) -> list[str]:
        args = self.engine._arguments(self.engine.blocks["allow_ahead"], self.step(x), {})
        return [kind for kind in COVERS if args[kind]]

    def allowed(self, mid: str, run: dict | None = None) -> tuple[str, ...]:
        """O co to makro teraz nie pyta: nazwy zgód z Context.need_consent."""
        x = self.engine.macros.get(mid)
        if not x or not self.is_on(x):
            return ()
        return tuple(what for kind in self._ticked(x) if not (run or {}).get("model_values") or kind in MODEL_VALUES for what in COVERS[kind])

    def _kinds(self, s: dict) -> list[str]:
        block = self.engine.blocks.get(s["block"])
        if s["block"] in ("bash", "start_program"):
            command = s["args"].get("command") or ""
            for path in m.refs(command):            # liczy się tylko to, gdzie wartość stoi
                command = command.replace("{" + path + "}", "{" + path.split(".")[0] + "}")
            return ["bash" if m.bind_bash(command, {name: "x" for name in m.refs(command)}).fixed else "values"]
        if s["block"] == "write_file" and s["args"].get("mode") != "overwrite":
            return []
        kind = USED_BY.get(s["block"]) or (MODULES.get(block.module) if block else None)
        return [kind] * bool(kind) + ["overwrite"] * bool(s["block"] == "copy" and s["args"].get("image_file"))

    def view(self, x: dict) -> dict | None:
        """Czego to makro używa i o co mimo zgód zapyta."""
        if not self.step(x):
            return None
        uses: dict[str, dict] = {}
        for y in self._inside(x):
            for s, _ in m.walk(y["steps"]):
                for kind in self._kinds(s):
                    row = uses.setdefault(kind, {"kind": kind, "steps": [], "macros": [], "commands": []})
                    if y is x:
                        row["steps"].append(m.number_of(x, s["id"]))
                    elif y["name"] not in row["macros"]:
                        row["macros"].append(y["name"])
                    if kind in ("bash", "values"):
                        row["commands"].append(str(s["args"].get("command", ""))[:300])
        ticked = self._ticked(x)
        return {"on": self.is_on(x), "changed": x["id"] in self.signed and not self.is_on(x),
                "uses": [{**uses[k], "ticked": k in ticked} for k in COVERS if k in uses]}
