"""
modules/system.py — dane komputera i komenda bash.

Komenda potrafi wszystko, co człowiek w terminalu, więc wymaga zgody na swoją
dokładną treść. Zgoda zostaje przy makrze, dopóki komenda się nie zmieni.
Wartości z wcześniejszych kroków idą jako zmienne środowiska (bind_bash).
"""

import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import psutil

from engine.blocks import Gives, Module, bash_command, flag, folder, long_text, number, text

MODULE = Module("system", "System")
GB = 1024 ** 3
MAX_OUTPUT = 10_000_000
NO_PASSWORD = re.compile(r"(?:^|[;&|(`\n])\s*(?:\w+=\S*\s+)*(sudo|su|pkexec|doas)\b")


# --- dane systemu ---------------------------------------------------------

@MODULE.block("system_info", "Dane systemu", "Reads this computer's specification and current state. spec: os, cpu, cores, "
              "ram_gb, gpu, vram_gb, monitors, disks. now: ram_free_gb, vram_free_gb, disk_free_gb, cpu_percent, "
              "gpu_percent. programs: names of running programs, one per line. The numbers fit an if block, e.g. "
              "{s.vram_free_gb} less 8. A value that can't be read is null.",
              help="Odczytuje dane komputera: procesor, pamięć, kartę graficzną, dyski i ich bieżące zajęcie.\n\n"
                   "Każda liczba ma własną kropkę, więc łatwo użyć jej w „Jeśli”.\n\n"
                   "Przykład: uruchom model tylko wtedy, gdy wolnej pamięci karty jest więcej niż 8 GB.",
              gives=Gives("system", "record", "vram_free_gb: 14.2"),
              kind="system", can_try=True,
              spec=flag("Specyfikacja: procesor, pamięć, grafika, dyski, monitory", True),
              now=flag("Stan teraz: wolna pamięć, miejsce na dysku, obciążenie", True),
              programs=flag("Działające programy", False),
              disk=text("Dysk, na którym jest folder", "~", advanced=True),
              outputs={"vram_free_gb": ("wolny VRAM (GB)", "number"), "ram_free_gb": ("wolny RAM (GB)", "number"),
                       "disk_free_gb": ("wolne miejsce na dysku (GB)", "number"), "cpu_percent": ("obciążenie procesora (%)", "number"),
                       "gpu_percent": ("obciążenie karty graficznej (%)", "number"), "programs": "działające programy", "os": "system",
                       "cpu": "procesor", "cores": ("rdzenie", "number"), "ram_gb": ("RAM (GB)", "number"), "gpu": "karta graficzna",
                       "vram_gb": ("VRAM (GB)", "number"), "monitors": ("monitory", "list"), "disks": ("dyski", "rows")})
def system_info(ctx, spec, now, programs, disk):
    if not (spec or now or programs):
        raise ValueError("choose at least one of spec, now, programs")
    cards = _gpus() if spec or now else []
    card = max(cards, key=lambda c: c["vram_gb"] or 0, default={})      # model trafia zwykle na największą
    memory, out = psutil.virtual_memory(), {}
    if spec:
        out |= {"os": _os(), "cpu": _cpu(), "cores": psutil.cpu_count(logical=False) or psutil.cpu_count(),
                "ram_gb": _gb(memory.total), "gpu": card.get("name"), "vram_gb": card.get("vram_gb"),
                "monitors": _monitors(), "disks": _disks()}
    if now:
        place = Path(disk).expanduser()
        if not place.exists():
            raise ValueError(f"there is no folder {disk}")
        out |= {"ram_free_gb": _gb(memory.available), "vram_free_gb": card.get("vram_free_gb"),
                "disk_free_gb": _gb(shutil.disk_usage(place).free), "cpu_percent": psutil.cpu_percent(0.3),
                "gpu_percent": card.get("percent")}
    if programs:
        used = _programs()
        out["programs"] = "\n".join(used)
    labels = {k: label for k, (label, _) in MODULE.blocks[0].outputs.items()}
    lines = [f"{labels[k]}: {_line(v)}" for k, v in out.items() if k != "programs"]
    if len(cards) > 1:
        lines += [f"karta: {_line(c)}" for c in cards]
    if programs:
        lines += ["działające programy (RAM):", *(f"  {n}: {_gb(b)} GB" for n, b in used.items())]
    ctx.show("\n".join(lines))
    return out


def _gb(size: float) -> float:
    return round(size / GB, 1)


def _line(value) -> str:
    if value is None:
        return "nie da się odczytać"
    if isinstance(value, list):
        return "; ".join(_line(v) for v in value) or "brak"
    return ", ".join(f"{k} {v}" for k, v in value.items()) if isinstance(value, dict) else str(value)


def _os() -> str:
    try:
        return f"{platform.freedesktop_os_release()['PRETTY_NAME']}, {platform.system()} {platform.release()}"
    except OSError:
        return f"{platform.system()} {platform.release()}"


def _cpu() -> str:
    try:
        found = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M)
    except OSError:
        found = None
    return found[1] if found else platform.processor() or platform.machine()


def _run(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _gpus() -> list[dict]:
    """[{name, vram_gb, vram_free_gb, percent}]: NVIDIA z nvidia-smi, AMD ze sterownika."""
    cards = []
    for line in _run("nvidia-smi", "--query-gpu=name,memory.total,memory.free,utilization.gpu",
                     "--format=csv,noheader,nounits").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 4:
            total, free, percent = (float(p) if re.fullmatch(r"[\d.]+", p) else None for p in parts[1:])
            cards.append({"name": parts[0], "vram_gb": total and round(total / 1024, 1),
                          "vram_free_gb": None if free is None else round(free / 1024, 1), "percent": percent})
    for device in sorted(Path("/sys/class/drm").glob("card[0-9]/device")):
        def read(name: str, device=device) -> int | None:
            try:
                return int((device / name).read_text())
            except (OSError, ValueError):
                return None
        total, used = read("mem_info_vram_total"), read("mem_info_vram_used")
        if total:
            name = re.search(r"^\S+ .*?: (.+)$", _run("lspci", "-s", device.resolve().name), re.M)
            cards.append({"name": name[1] if name else "AMD", "vram_gb": _gb(total),
                          "vram_free_gb": None if used is None else _gb(total - used), "percent": read("gpu_busy_percent")})
    return cards


def _monitors() -> list[str]:
    """Podłączone monitory z ich natywną rozdzielczością, prosto z jądra: bez pytania pulpitu."""
    found = []
    for status in sorted(Path("/sys/class/drm").glob("card*-*/status")):
        try:
            if status.read_text().strip() == "connected":
                modes = (status.parent / "modes").read_text().split()
                found.append(" ".join([status.parent.name.split("-", 1)[1], *modes[:1]]))
        except OSError:
            continue
    return found


def _disks() -> list[dict]:
    found = {}
    for part in psutil.disk_partitions():
        try:
            use = shutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        if use.total and part.fstype != "squashfs":
            found.setdefault(part.device, {"path": part.mountpoint, "size_gb": _gb(use.total), "free_gb": _gb(use.free)})
    return list(found.values())


def _programs() -> dict[str, int]:
    """Programy tego użytkownika, od najbardziej pamięciożernych. python3 kokoro.py to „python3 kokoro.py”."""
    used: dict[str, int] = defaultdict(int)
    for process in psutil.process_iter(["name", "cmdline", "uids", "memory_info"]):
        info = process.info
        if not info["cmdline"] or not info["memory_info"] or (info["uids"] and info["uids"].real != os.getuid()):
            continue
        name = info["name"]
        if re.match(r"(python|node|java|ruby|perl|bash|sh)[\d.]*$", name):
            args = info["cmdline"]
            script = next((a for a in args[1:] if not a.startswith("-")), "") if "-c" not in args else ""
            module = args[args.index("-m") + 1] if "-m" in args[:-1] else ""
            name = f"{name} {module or Path(script).name}".strip()[:80]
        used[name] += info["memory_info"].rss
    return dict(sorted(used.items(), key=lambda kv: -kv[1]))


# --- komenda bash ---------------------------------------------------------

@MODULE.block("bash", "Komenda bash", "Runs a bash command and returns {output, errors, code}; an exit code other than 0 "
              "stops the macro at this step. {name} is passed as a variable, already quoted: write ffprobe {file}, "
              "without your own quotes. Long text goes to input, which the command reads from stdin. The user approves "
              "the exact command once, and again after any change to it. No sudo, no questions, no heredocs with {name}. "
              "Prefer the file and database blocks when they can do it.",
              help="Uruchamia komendę bash i daje to, co wypisała, błędy oraz kod. Kod inny niż 0 to błąd klocka.\n\n"
                   "O zgodę na daną komendę pyta raz. Wartości wstawiaj jako {nazwa}, bez własnych cudzysłowów, a długi tekst "
                   "podaj na wejście. Bez sudo.\n\n"
                   "Przykład: ffprobe {plik}.",
              gives=Gives("wynik", "record", "output: 125.4, code: 0"),
              kind="system",
              command=bash_command("Komenda"), folder=folder("Folder", "~"),
              timeout=number("Limit czasu w sekundach", 120),
              input=long_text("Tekst na wejściu komendy (stdin)", optional=True),
              outputs={"output": "wynik", "errors": "błędy", "code": ("kod wyjścia", "number")})
def bash(ctx, command, folder, timeout, input):
    where = Path(folder or "~").expanduser()
    if not where.is_dir():
        raise ValueError(f"there is no folder {folder}")
    if timeout <= 0:
        raise ValueError("timeout must be more than 0 seconds")
    if found := NO_PASSWORD.search(command.raw):
        raise ValueError(f"{found[1]} is not available here: the block can't answer a password question")
    stdin = input if isinstance(input, str) else json.dumps(input, ensure_ascii=False)
    exact = [command.raw, str(where)] + ([] if command.fixed else [command.values, stdin])
    plan = [{"text": command.raw}, *({"text": f"{{{k}}} = {v[:300]}"} for k, v in command.values.items())]
    if stdin:
        plan.append({"text": f"stdin: {stdin[:300]}"})
    ctx.need_consent("bash" if command.fixed else "bash_values", str(where),
                     f"bash {hashlib.sha256(json.dumps(exact).encode()).hexdigest()}", plan, lasting=True)
    ctx.journal(f"bash: {command.raw[:300]}", str(where))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as given:
        given.write(stdin.encode())
        given.seek(0)
        process = subprocess.Popen(["bash", "-c", command.script], cwd=where, env={**_environment(), **command.env},
                                   stdin=given, stdout=out, stderr=err, start_new_session=True)
        try:
            _wait(ctx, process, timeout, out)
        except BaseException:
            _kill(process)
            raise
        output, errors = _read(out), _read(err)
    code = process.returncode
    ctx.show("\n".join(t for t in (output, errors and f"--- błędy ---\n{errors}", f"kod wyjścia: {code}") if t))
    if code:
        told = _ends(errors.strip() or output.strip(), 1500)
        raise ValueError(f"exit code {code}: {told or 'the command wrote nothing'}")
    if len(output) > 600:
        ctx.tell(_ends(output, 1500))
    return {"output": output, "errors": errors, "code": code}


def _wait(ctx, process, timeout: float, out) -> None:
    started = shown = time.monotonic()
    while True:
        try:
            process.wait(0.05)
            return
        except subprocess.TimeoutExpired:
            ctx.check_stop()
        now = time.monotonic()
        if now - started > timeout:
            raise ValueError(f"the command did not finish within {timeout:g} s and was stopped")
        if now - shown > 1:
            shown = now
            size = os.fstat(out.fileno()).st_size
            tail = os.pread(out.fileno(), 300, max(0, size - 300)).decode("utf-8", "replace").strip()
            ctx.progress(re.split(r"[\r\n]", tail)[-1] or f"{now - started:.0f} s")


def _kill(process) -> None:
    """Cała grupa, razem z tym, co komenda sama uruchomiła."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            continue
    process.wait()


def _read(f) -> str:
    size = os.fstat(f.fileno()).st_size
    if size > MAX_OUTPUT:
        raise ValueError(f"the command wrote {size // 1_000_000} MB; send it to a file with > and read that")
    return os.pread(f.fileno(), size, 0).decode("utf-8", "replace").rstrip("\n")


def _ends(value: str, limit: int) -> str:
    """Początek i koniec: w długim wyniku błąd bywa na końcu."""
    if len(value) <= limit:
        return value
    return f"{value[:limit // 2]}\n… ({len(value) - limit} characters left out) …\n{value[-limit // 2:]}"


def _environment() -> dict[str, str]:
    """Środowisko bez wirtualnego Pythona silnika, żeby python znaczył to samo co w terminalu."""
    env = dict(os.environ)
    if own := env.pop("VIRTUAL_ENV", None) or (sys.prefix if sys.prefix != sys.base_prefix else None):
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != str(Path(own) / "bin"))
    return env
