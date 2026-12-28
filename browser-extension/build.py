"""Składa page.js z modules/_page.js i modules/_text.js, a w manifeście ustawia wersję: `uv run python browser-extension/build.py`.

Przeglądarka nie pozwala wtyczce wykonywać kodu przysłanego z zewnątrz, więc musi go mieć u siebie.
Wersja zależy od treści plików, bo po niej działająca wtyczka poznaje, że ma się wczytać od nowa.
"""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
MODULES = HERE.parent / "modules"


def files() -> dict[str, str]:
    page = "// Plik składany przez build.py z modules/_page.js i modules/_text.js. Nie zmieniaj go ręcznie.\n" \
           f"globalThis.__rigidFind =\n{(MODULES / '_page.js').read_text('utf-8').rstrip()};\n" \
           f"globalThis.__rigidText =\n{(MODULES / '_text.js').read_text('utf-8').rstrip()};\n"
    manifest = json.loads((HERE / "manifest.json").read_text("utf-8")) | {"version": "1.0"}
    parts = [page, json.dumps(manifest), *((HERE / name).read_text("utf-8") for name in ("background.js", "mouse.js"))]
    number = int(hashlib.sha256("".join(parts).encode()).hexdigest()[:8], 16)
    manifest["version"] = f"1.0.{number >> 16}.{number & 0xffff}"
    return {"page.js": page, "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"}


if __name__ == "__main__":
    for name, text in files().items():
        (HERE / name).write_text(text, "utf-8")
