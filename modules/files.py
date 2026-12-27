"""modules/files.py — klocki do plików. Dochodzą po jednym, po przeglądzie starych z blocks/."""

from pathlib import Path

from engine.blocks import Module, flag, folder, text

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
