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
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import psutil

from engine.blocks import Failed, Gives, Module, bash_command, flag, folder, long_text, number, text
from engine.secret import has_mark, plain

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

WHERE = "Gdzie uruchomić (puste = folder domowy)"


@MODULE.block("bash", "Komenda bash", "Runs a bash command and returns {output, errors, code}; an exit code other than 0 "
              "stops the macro at this step. {name} is passed as a variable, already quoted: write ffprobe {file}, "
              "without your own quotes. Long text goes to input, which the command reads from stdin. The user approves "
              "the exact command once, and again after any change to it. No sudo, no questions, no heredocs with {name}. "
              "It waits until the command ends and at the timeout kills it with everything it started; shell aliases don't work. To open an app use start_program. "
              "Prefer the file and database blocks when they can do it.",
              help="Uruchamia komendę bash i daje to, co wypisała, błędy oraz kod. Kod inny niż 0 to błąd klocka: za „dalej” kod to zawsze 0, a inne kody sprawdzisz za kropką „błąd”, np. klockiem „Wybierz drogę”.\n\n"
                   "„Gdzie uruchomić” to folder, w którym terminal stałby przed wpisaniem komendy. Gdy w komendzie są pełne ścieżki, zostaw go pustego. "
                   "„Co wpisać po starcie” to tekst, który w terminalu wpisałbyś dopiero, gdy komenda już działa i o coś pyta, np. hasło. Większość komend tego nie potrzebuje. "
                   "Wartości wstawiaj jako {nazwa}, bez własnych cudzysłowów. O zgodę na daną komendę pyta raz. Bez sudo. "
                   "Czeka, aż komenda się skończy, a po limicie czasu zamyka ją razem ze wszystkim, co uruchomiła. Aliasy i funkcje z ~/.bash_aliases tu nie działają. "
                   "Do otwarcia programu z oknem użyj „Uruchom program”: zna aliasy i idzie dalej od razu.\n\n"
                   "Przykład: komenda ffprobe {plik}, reszta pól bez zmian.",
              gives=Gives("wynik", "record", "output: 125.4, code: 0"),
              kind="system",
              command=replace(bash_command("Komenda"), secret=True), folder=folder(WHERE, "~"),
              timeout=number("Limit czasu w sekundach", 120),
              input=replace(long_text("Co wpisać po starcie komendy, np. hasło (stdin)", optional=True), secret=True),
              outputs={"output": "wynik", "errors": "błędy", "code": ("kod wyjścia", "number")})
def bash(ctx, command, folder, timeout, input):
    if timeout <= 0:
        raise ValueError("timeout must be more than 0 seconds")
    stdin = input if isinstance(input, str) else json.dumps(input, ensure_ascii=False)
    where = _approved(ctx, command, folder, stdin)
    ctx.journal(f"bash: {command.raw[:300]}", str(where))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as given:
        given.write(ctx.reveal(stdin).encode())
        given.seek(0)
        process = subprocess.Popen(["bash", "-c", command.script], cwd=where, env={**_environment(), **{k: ctx.reveal(v) for k, v in command.env.items()}},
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
        raise Failed(f"exit code {code}: {told or 'the command wrote nothing'}", {"output": output, "errors": errors, "code": code})
    if len(output) > 600:
        ctx.tell(_ends(output, 1500))
    return {"output": output, "errors": errors, "code": code}


def _approved(ctx, command, folder: str, stdin: str = "") -> Path:
    """Sprawdza folder i zgodę na dokładnie tę komendę. Hasła w pytaniu o zgodę są zasłonięte."""
    where = Path(folder or "~").expanduser()
    if not where.is_dir():
        raise ValueError(f"there is no folder {folder}")
    if found := NO_PASSWORD.search(command.raw):
        raise ValueError(f"{found[1]} is not available here: the block can't answer a password question")
    values, stdin = {k: plain(v) for k, v in command.values.items()}, plain(stdin)
    exact = [command.raw, str(where)] + ([] if command.fixed else [values, stdin])
    plan = [{"text": command.raw}, *({"text": f"{{{k}}} = {v[:300]}"} for k, v in values.items())]
    if stdin:
        plan.append({"text": f"po starcie wpisze: {stdin[:300]}"})
    ctx.need_consent("bash" if command.fixed else "bash_values", str(where),
                     f"bash {hashlib.sha256(json.dumps(exact).encode()).hexdigest()}", plan, lasting=True)
    return where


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
    env = {**_graphical(), **os.environ}
    if own := env.pop("VIRTUAL_ENV", None) or (sys.prefix if sys.prefix != sys.base_prefix else None):
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != str(Path(own) / "bin"))
    return env


def _graphical() -> dict[str, str]:
    """Sesja graficzna z systemd: silnik uruchomiony przez inny program mógł jej nie dostać."""
    wanted = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return {}
    pairs = (line.split("=", 1) for line in _run("systemctl", "--user", "show-environment").splitlines() if "=" in line)
    return {k: v for k, v in pairs if k in wanted}


# --- programy uruchomione przez makro ---------------------------------------
# Każdy to osobna usługa systemd użytkownika (rigid-program-…), więc żyje dalej po końcu makra i silnika,
# a zamknięcie obejmuje dokładnie to, co z niej wyszło: także procesy, które same się odłączyły.

NO_TERMINAL = re.compile(r"bash: (cannot set terminal|no job control|nie można ustawić grupy procesów|w tej powłoce nie ma)")      # to samo przy każdym starcie
FIRST_LOOK = 1.5            # tyle czekamy, czy program od razu się nie wysypał
NAME = "Nazwa, po której go potem zamkniesz"


def _unit(name: str) -> str:
    name = str(name).strip()
    if not name:
        raise ValueError("give the program a name")
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:40]
    return f"rigid-program-{slug}-{hashlib.sha256(name.casefold().encode()).hexdigest()[:8]}.service"


def _systemd(*command: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"can't reach systemd, which starts and closes programs: {e}") from None


def _state(unit: str) -> dict[str, str]:
    done = _systemd("systemctl", "--user", "show", unit, "-p", "ActiveState,ExecMainStatus")
    if done.returncode:
        raise ValueError(f"can't reach systemd, which starts and closes programs: {done.stderr.strip()[:300]}")
    return dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)


def _alive(state: dict[str, str]) -> bool:
    return state.get("ActiveState") in ("active", "activating", "deactivating", "reloading")


@MODULE.block("start_program", "Uruchom program", "Starts an app and goes on at once; the app keeps working after the macro ends. name: close_program closes it by "
              "this name, also in another run or macro. Does nothing when the program started under this name still works. Shell aliases work here. The user "
              "approves the exact command once. Gives started, running (it already worked) or ended (it closed at once without an error).",
              help="Uruchamia program i od razu idzie dalej. Program działa też po zakończeniu makra.\n\n"
                   "Komenda jest taka jak w terminalu, aliasy i funkcje z ~/.bash_aliases też działają. Jeśli program o tej nazwie już działa, drugi raz go nie uruchomi. Za tym klockiem daj „Okno”, "
                   "które poczeka, aż pojawi się okno programu. Gdy potrzebny jest wynik komendy, użyj „Komenda bash”.\n\n"
                   "Przykład: nazwa ImgNote, komenda imgnote.",
              gives=Gives("program", "text", "started"), kind="system",
              name=text(NAME), command=bash_command("Komenda, tak jak w terminalu"), folder=folder(WHERE, "~"))
def start_program(ctx, name, command, folder):
    unit = _unit(name)
    if has_mark(repr(command)):
        raise ValueError("this block can't take a password, because the command stays on the disk; paste it into the app's window")
    where = _approved(ctx, command, folder)
    if _alive(_state(unit)):
        ctx.show(f"{name} już działa.")
        return "running"
    ctx.journal(f"start: {command.raw[:300]}", str(where))
    scripts = Path(ctx.settings["home"]) / "programs"
    scripts.mkdir(mode=0o700, parents=True, exist_ok=True)
    script = scripts / f"{unit.removesuffix('.service')}.sh"
    script.touch(mode=0o600)
    script.write_text("unset HISTFILE\n" + "".join(f"export {k}={shlex.quote(v)}\n" for k, v in command.env.items()) + command.script + "\n", "utf-8")
    _systemd("systemctl", "--user", "reset-failed", unit)       # po poprzedniej awarii nazwa jest jeszcze zajęta
    began = time.time()
    # bash -i wczytuje ~/.bashrc z aliasami; ExitType=cgroup: program działa, dopóki żyje cokolwiek, co uruchomił
    done = _systemd("systemd-run", "--user", "--quiet", f"--unit={unit}", f"--description={name} (Makra)", f"--working-directory={where}",
                    "-p", "ExitType=cgroup", "-p", "TimeoutStopSec=10", "bash", "-i", str(script))
    if done.returncode:
        raise ValueError(f"could not start {name}: {done.stderr.strip()[:500]}")
    end = time.monotonic() + FIRST_LOOK
    while _alive(state := _state(unit)):
        if time.monotonic() >= end:
            ctx.show(f"{name} działa.")
            return "started"
        ctx.sleep(0.2)
    if state.get("ActiveState") == "failed":
        said = _run("journalctl", "--user", "-u", unit, "--since", f"@{began:.3f}", "-n", "18", "-o", "cat", "--no-pager")
        said = "\n".join(line for line in said.splitlines() if unit not in line and not NO_TERMINAL.match(line)).strip()   # wiersze z nazwą usługi pisze systemd
        _systemd("systemctl", "--user", "reset-failed", unit)
        raise ValueError(f"{name} closed at once with an error: {_ends(said, 1500) or 'it wrote nothing'}")
    ctx.show(f"Komenda skończyła się od razu, bez błędu. Mogła tylko przywołać {name}, które już działało; takiego programu makro nie zamknie.")
    ctx.tell("the command ended at once without an error; an app that was already open may have taken over, and close_program can't close that one")
    return "ended"


@MODULE.block("close_program", "Zamknij program", "Closes a program started by start_program, by its name, with everything it started. Never touches other programs, even "
              "the same app opened by the user. Gives closed or not_running.",
              help="Zamyka program, który wcześniej uruchomił klocek „Uruchom program”, także w innym uruchomieniu albo w innym makrze.\n\n"
                   "Rozpoznaje go po nazwie. Tego, co otwierasz sam, nie rusza. Program dostaje prośbę o zamknięcie, a po 10 sekundach zamyka się go siłą, "
                   "więc zapisz wcześniej pracę. Gdy już nie działa, makro po prostu idzie dalej.\n\n"
                   "Przykład: nazwa ImgNote na drodze „stop”.",
              gives=Gives("zamkniecie", "text", "closed"), kind="system", name=text("Nazwa z klocka „Uruchom program”"))
def close_program(ctx, name):
    unit = _unit(name)
    if not _alive(_state(unit)):
        ctx.show(f"{name} nie działa albo nie uruchomiło go makro.")
        return "not_running"
    done = _systemd("systemctl", "--user", "stop", unit)
    if done.returncode:
        raise ValueError(f"could not close {name}: {done.stderr.strip()[:500]}")
    _systemd("systemctl", "--user", "reset-failed", unit)
    ctx.journal(f"close: {name}", "")
    ctx.show(f"{name} zamknięty.")
    return "closed"
