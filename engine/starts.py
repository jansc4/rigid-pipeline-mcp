"""
engine/starts.py — uruchamianie makr spoza okna: skrót klawiszowy i nowy plik w folderze.

Makro mówi, co je uruchamia, klockiem „Start”. Pilnowanie włącza człowiek: stan
w starts/<makro>.json pamięta dokładne ustawienia, na które się zgodził, więc gdy model je
zmieni, makro przestaje ruszać samo, dopóki człowiek nie włączy go znowu.

    on      ustawienia, na które zgodził się człowiek; None = wyłączone
    watch   [folder, wzorzec, podfoldery], których dotyczy known
    known   {ścieżka: [rozmiar, mtime]}  pliki, które już były albo już uruchomiły makro
    queue   [ścieżka]                    gotowe pliki, które czekają na swoją kolej

Dzięki known pliki dodane przy wyłączonym silniku też uruchomią makro, a odmontowany
i znowu podłączony dysk nie uruchomi go dla wszystkiego naraz.
"""

import fcntl
import fnmatch
import json
import os
import re
import signal
import threading
import time
import webbrowser
from pathlib import Path

from engine import macros as m
from engine.macros import MacroError

TICK = 1.0
SETTLE = 3.0                # tyle sekund plik ma się nie zmieniać
RESCAN = 60.0               # na dyskach sieciowych czas zmiany folderu bywa nieaktualny
COUNTDOWN = 10
STREAK = 30                 # kolejny plik tuż po poprzednim: bez nowego odliczania
MAX_PER_HOUR = 200
UNFINISHED = (".part", ".partial", ".crdownload", ".opdownload", ".download", ".tmp", ".filepart")


# --- folder ---------------------------------------------------------------

class Folder:
    """Pasujące pliki w folderze. Czyta od nowa tylko te podfoldery, które się zmieniły."""

    def __init__(self, folder: str, pattern: str, deep: bool):
        self.root = Path(folder).expanduser()
        self.patterns = [p.strip().casefold() for p in re.split(r"[,;\n]", pattern) if p.strip()] or ["*"]
        self.deep = deep
        self.seen: dict[str, tuple[int, float, list[str], list[str]]] = {}      # folder -> (mtime, kiedy czytany, pliki, podfoldery)

    def fits(self, name: str) -> bool:
        low = name.casefold()
        return not low.startswith(".") and not low.endswith(UNFINISHED) and any(fnmatch.fnmatchcase(low, p) for p in self.patterns)

    def files(self) -> list[str]:
        if not self.root.is_dir():
            raise MacroError(f"there is no folder {self.root}")
        out, todo, fresh = [], [str(self.root)], {}
        while todo:
            here = todo.pop()
            try:
                changed, now, old = os.stat(here).st_mtime_ns, time.time(), self.seen.get(here)
                # zmiana w tej samej chwili co odczyt mogła umknąć, więc świeży folder czytamy jeszcze raz
                if not old or old[0] != changed or old[1] < changed / 1e9 + 2 or now - old[1] > RESCAN:
                    with os.scandir(here) as entries:
                        entries = list(entries)
                    old = (changed, now, [e.path for e in entries if self.fits(e.name) and e.is_file()],
                           [e.path for e in entries if self.deep and not e.name.startswith(".") and e.is_dir(follow_symlinks=False)])
            except OSError as e:
                if here == str(self.root):
                    raise MacroError(f"no access to {self.root}") from e
                continue
            fresh[here] = old
            out += old[2]
            todo += old[3]
        self.seen = fresh
        return out

    def newest(self) -> str | None:
        """Ostatnio dodany: ctime zmienia się także przy przeniesieniu pliku."""
        found = [(s[0], p) for p in self.files() if (s := _stat(p, "st_ctime_ns"))]
        return max(found)[1] if found else None


def _stat(path: str, *what: str) -> list[int] | None:
    try:
        st = os.stat(path)
        return [getattr(st, w) for w in what or ("st_size", "st_mtime_ns")]
    except OSError:
        return None


def being_written(path: str) -> bool:
    """Czy jakiś program ma ten plik otwarty do zapisu. Jądro odmawia wtedy „dzierżawy”; bez niej wystarcza sama cisza."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)      # domyślny SIGIO zakończyłby silnik, gdyby ktoś otworzył plik właśnie teraz
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


class Watch:
    """Jeden pilnowany folder: które pliki są nowe i już całe."""

    def __init__(self, settings: list):
        self.settings, self.folder = settings, Folder(*settings)
        self.here: set[str] | None = None
        self.coming: dict[str, tuple[list[int], float]] = {}

    def snapshot(self) -> dict[str, list[int]]:
        found = {p: s for p in self.folder.files() if (s := _stat(p))}
        self.here, self.coming = set(found), {}
        return found

    def ready(self, known: dict[str, list[int]]) -> list[tuple[str, list[int]]]:
        listed = self.folder.files()
        if self.here is None:
            self.here = {p for p in listed if p in known}
        self.here.intersection_update(listed)
        now, out, coming = time.monotonic(), [], {}
        for path in listed:
            if path in self.here or not (size := _stat(path)):
                continue
            if known.get(path) == size:         # wrócił ten sam plik, np. po podłączeniu dysku
                self.here.add(path)
                continue
            before = self.coming.get(path)
            since = before[1] if before and before[0] == size else now
            coming[path] = (size, since)
            if now - since >= SETTLE and size[0] and not any(os.path.exists(path + end) for end in UNFINISHED) and not being_written(path):
                out.append((path, size))
        self.coming = coming
        return sorted(out)

    def took(self, path: str) -> None:
        self.here.add(path)
        self.coming.pop(path, None)


# --- pilnowanie -----------------------------------------------------------

class Starts:
    def __init__(self, engine):
        self.engine = engine
        self.states: dict[str, dict] = {}
        self.watches: dict[str, Watch] = {}
        self.problems: dict[str, str] = {}
        self.refused: dict[str, tuple[float, str]] = {}      # makro, które nie dało się uruchomić -> (jego wersja, błąd)
        self.counting: set[str] = set()
        self.ended: dict[str, float] = {}
        self.keys = None
        self.wanted: dict[str, tuple[int, str]] = {}
        self.retry = 0.0
        for path in (engine.folder / "starts").glob("*.json"):
            try:
                self.states[path.stem] = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                continue

    def begin(self) -> None:
        threading.Thread(target=self._work, name="starts", daemon=True).start()

    def _work(self) -> None:
        while True:
            try:
                self.tick()
            except Exception as e:      # jeden zły folder nie może wyłączyć pozostałych na zawsze
                print(f"starts: {type(e).__name__}: {e}", flush=True)
            time.sleep(TICK)

    # --- ustawienia i zgoda ---

    @staticmethod
    def step(x: dict) -> dict | None:
        return next((s for s in x["steps"] if s["block"] == "start"), None)

    def settings(self, x: dict) -> dict | None:
        """Ustawienia klocka „Start” z wartościami parametrów makra."""
        step = self.step(x)
        if step is None:
            return None
        return self.engine._arguments(self.engine.blocks["start"], step, {p["name"]: p["value"] for p in x["params"]})

    def _settings(self, x: dict) -> dict | None:
        try:
            return self.settings(x)
        except MacroError:
            return None

    def is_on(self, x: dict) -> bool:
        now = self._settings(x)
        return now is not None and self.states.get(x["id"], {}).get("on") == now

    def _save(self, mid: str) -> None:
        m.write_json(self.engine.folder / "starts" / f"{mid}.json", self.states[mid])
        self.engine._touch()

    def switch(self, x: dict, on: bool) -> None:
        now = self.settings(x)
        if now is None:
            raise MacroError("this macro has no start block")
        if on and now["keys"]:
            from modules._escape import qt_key
            try:
                qt_key(now["keys"])
            except ValueError as e:
                raise MacroError(str(e)) from None
        state = self.states.setdefault(x["id"], {})
        if not on or not state.get("on"):
            state.update(known=None, queue=[])      # liczą się tylko pliki dodane od teraz
        state.update(on=now if on else None, ran=[], held=False)
        self.refused.pop(x["id"], None)
        self._save(x["id"])

    def follow(self, x: dict, before: bool | None) -> None:
        """Po zmianie zrobionej przez człowieka. before: czy było włączone, None: nie było jeszcze klocka."""
        if self.step(x) and before is not False and not self.is_on(x):
            try:
                self.switch(x, True)
            except MacroError as e:         # np. niedokończony skrót
                self.problems[x["id"]] = str(e)

    def before(self, x: dict) -> bool | None:
        return self.is_on(x) if self.step(x) else None

    def again(self, x: dict, run: dict) -> None:
        """Przerwane uruchomienie dla pliku wraca na początek kolejki."""
        state, event = self.states.get(x["id"], {}), run.get("event") or {}
        if event.get("how") == "file" and self.is_on(x):
            state["queue"] = [*event["paths"], *(p for p in state["queue"] if p not in event["paths"])]
            self._save(x["id"])

    def forget(self, mid: str) -> None:
        self.states.pop(mid, None)
        self.watches.pop(mid, None)
        (self.engine.folder / "starts" / f"{mid}.json").unlink(missing_ok=True)

    def view(self, x: dict) -> dict | None:
        if not self.step(x):
            return None
        state, run = self.states.get(x["id"], {}), self.engine.runs.get(x["id"]) or {}
        event = run.get("event") or {}
        return {"on": self.is_on(x), "queue": [os.path.basename(p) for p in state.get("queue") or []][:50], "count": len(state.get("queue") or []),
                "problem": self._problem(x), "held": bool(state.get("held")),
                "file": [os.path.basename(p) for p in event.get("paths", [])][:5] if event.get("how") == "file" and run.get("status") != "done" else []}

    def brief(self, x: dict, run: dict | None) -> dict | None:
        """Wiersz na liście makr, które ruszają same."""
        s = self._settings(x)
        if s is None:
            return None
        return {"on": self.is_on(x), "keys": s["keys"], "folder": s["folder"], "pattern": s["pattern"], "last": run and run["started"],
                "error": run["error"] if run and run["status"] == "failed" else None, "count": len(self.states.get(x["id"], {}).get("queue") or []),
                "held": bool(self.states.get(x["id"], {}).get("held")), "problem": self._problem(x) or self.key_problem(x)}

    def _problem(self, x: dict) -> str | None:
        refused = self.refused.get(x["id"])
        return refused[1] if refused and refused[0] == x["updated"] else self.problems.get(x["id"])

    # --- co robi klocek ---

    def values(self, args: dict, event: dict | None) -> dict:
        """Wynik klocka. Bez pliku z zewnątrz bierze najnowszy z folderu, żeby makro dało się wypróbować z okna."""
        paths = list((event or {}).get("paths") or [])
        if not paths and args["folder"]:
            newest = Folder(args["folder"], args["pattern"], args["subfolders"]).newest()
            if newest is None:
                raise MacroError(f"no file in {args['folder']} fits {args['pattern']}")
            paths = [newest]
        return {"path": paths[0] if paths else "", "name": os.path.basename(paths[0]) if paths else "", "files": paths,
                "how": (event or {}).get("how", "window")}

    # --- praca w tle ---

    def tick(self) -> None:
        e = self.engine
        with e.lock:
            every = [(x["id"], self._settings(x)) for x in e.macros.values() if self.is_on(x)]
        self._keys({mid: s for mid, s in every if s["keys"]})
        for mid, s in every:
            if s["folder"]:
                try:
                    self._look(mid, [s["folder"], s["pattern"], s["subfolders"]])
                    self._say(mid, None)
                except (MacroError, OSError) as problem:
                    self._say(mid, str(problem))
                    continue
                self._next(mid, s)
        for mid in set(self.watches) - {mid for mid, s in every if s["folder"]}:
            self.watches.pop(mid)

    def _say(self, mid: str, problem: str | None) -> None:
        if self.problems.get(mid) != problem:
            self.problems.pop(mid, None) if problem is None else self.problems.update({mid: problem})
            self.engine._touch()

    def _look(self, mid: str, settings: list) -> None:
        state, watch = self.states[mid], self.watches.get(mid)
        if watch is None or watch.settings != settings:
            watch = self.watches[mid] = Watch(settings)
        if state.get("known") is None or state.get("watch") != settings:
            known = watch.snapshot()
            with self.engine.lock:
                if state.get("on"):
                    state.update(known=known, watch=settings, queue=[])
                    self._save(mid)
            return
        ready = watch.ready(state["known"])
        with self.engine.lock:
            if ready and state.get("on") and state.get("known") is not None:
                for path, size in ready:
                    watch.took(path)
                    state["known"][path] = size
                    if path not in state["queue"]:
                        state["queue"].append(path)
                self._save(mid)

    def _next(self, mid: str, s: dict) -> None:
        """Uruchamia makro dla następnego pliku, jeśli nic nie stoi na przeszkodzie."""
        e = self.engine
        with e.lock:
            x, state = e.macros.get(mid), self.states.get(mid)
            if not x or not state or not state.get("queue") or state.get("held") or mid in self.counting or e._running(x) or e._paused(x):
                return
            if self.refused.get(mid, (None,))[0] == x["updated"]:
                return
            if s["several"] == "together" and self.watches[mid].coming:     # reszta jeszcze się kopiuje
                return
            state["ran"] = [t for t in state.get("ran", []) if t > time.time() - 3600]
            if len(state["ran"]) >= MAX_PER_HOUR:
                state["held"] = True
                self._save(mid)
                self._notice(x, f"Makro ruszyło {MAX_PER_HOUR} razy w ciągu godziny, więc wstrzymuję kolejkę. Może samo dodaje pliki do tego folderu?")
                return
            warn = (s["hands"] or "screen" in e.ahead.allowed(mid)) and self._uses_mouse(x) and time.time() - self.ended.get(mid, 0) > STREAK
            if warn:
                self.counting.add(mid)
        if warn:
            threading.Thread(target=self._count_down, args=(mid, s), name=f"countdown-{mid}", daemon=True).start()
        else:
            self._launch_file(mid, s)

    def _launch_file(self, mid: str, s: dict) -> None:
        e = self.engine
        with e.lock:
            x, state = e.macros.get(mid), self.states.get(mid)
            if not x or not state or not state.get("on") or e._running(x) or e._paused(x):
                return
            there = [p for p in state["queue"] if os.path.exists(p)]
            paths = there if s["several"] == "together" else there[:1]
            if paths:
                try:
                    e.op_run("user", mid, event={"how": "file", "paths": paths})
                except MacroError as problem:
                    self.refused[mid] = (x["updated"], str(problem))
                    e._touch()
                    self._notice(x, f"Nie mogę uruchomić makra dla pliku {os.path.basename(paths[0])}. Powód jest w oknie makr.")
                    return
                state["ran"].append(time.time())
                for p in paths:
                    e._journal(x["name"])("start: new file", p)
            state["queue"] = there[len(paths):]
            self._save(mid)

    def _uses_mouse(self, x: dict, seen: frozenset = frozenset()) -> bool:
        e = self.engine
        for s, _ in m.walk(x["steps"]):
            block = e.blocks.get(s["block"])
            inner = e.macros.get(s["args"].get("macro", "")) if s["block"] == "macro" else None
            if block and block.uses == "mouse" or inner and inner["id"] not in seen and self._uses_mouse(inner, seen | {x["id"]}):
                return True
        return False

    def _count_down(self, mid: str, s: dict) -> None:
        """Mysz zabieramy dopiero po ostrzeżeniu. Gdy nie da się go pokazać, makro nie rusza."""
        from modules._popup import Question
        e, said, end = self.engine, [], time.monotonic() + COUNTDOWN
        with e.lock:
            x, queue = e.macros[mid], list(self.states[mid]["queue"])
        more = f" (i {len(queue) - 1} w kolejce)" if len(queue) > 1 else ""
        text = f"Nowy plik: {os.path.basename(queue[0])}{more}. Za {COUNTDOWN} s makro zajmie mysz i klawiaturę. „Anuluj” pomija " \
               + ("te pliki." if more else "ten plik.")
        try:
            Question(x["name"], text, ["Anuluj", "Zacznij teraz"], lambda answer: said.append(answer), lambda: not said and time.monotonic() < end).work()
            while not said and time.monotonic() < end:      # samo zamknięcie powiadomienia niczego nie zmienia
                time.sleep(0.1)
            if said == ["Anuluj"]:
                with e.lock:
                    state = self.states[mid]
                    state["queue"] = [p for p in state["queue"] if p not in queue]
                    self._save(mid)
            else:
                self._launch_file(mid, s)
        except Exception as problem:
            with e.lock:
                if mid in e.macros:
                    self.refused[mid] = (e.macros[mid]["updated"], f"could not show the notification: {problem or type(problem).__name__}")
                    e._touch()
        finally:
            self.counting.discard(mid)

    # --- skróty ---

    def _keys(self, macros: dict[str, dict]) -> None:
        from modules._escape import GlobalKeys, qt_key
        wanted = {}
        with self.engine.lock:
            for mid, s in macros.items():
                try:
                    wanted[f"start-{mid}"] = (qt_key(s["keys"]), f"Uruchom: {self.engine.macros[mid]['name']}")
                except (ValueError, KeyError):
                    continue
        dead = self.keys and not self.keys.works and time.monotonic() > self.retry
        if wanted == self.wanted and not dead:
            return
        if self.keys:
            self.keys.close()
        self.keys, self.wanted, self.retry = None, wanted, time.monotonic() + 30
        if wanted:
            self.keys = GlobalKeys(tuple(wanted), self._pressed, wanted)
            self.keys.on()
        self.engine._touch()

    def key_problem(self, x: dict) -> str | None:
        name = f"start-{x['id']}"
        if not self.keys or name not in self.wanted:
            return None
        if not self.keys.works:
            return "keyboard shortcuts need KDE; its global shortcuts don't answer"
        owner = self.keys.owners.get(name)
        return "this shortcut is taken" + (f": {owner}" if owner else "") if name in self.keys.taken else None

    def _pressed(self, name: str) -> None:
        threading.Thread(target=self.pressed, args=(name.removeprefix("start-"),), name="shortcut", daemon=True).start()

    def pressed(self, mid: str) -> None:
        e = self.engine
        with e.lock:
            x = e.macros.get(mid)
            if not x or not self.is_on(x):
                return
            running, paused = e._running(x), e._paused(x)
            at = paused and e._run_view(x)["step"]
        if running:
            return self._notice(x, "To makro już działa.")
        if paused:
            return self._paused_already(x, paused, at)
        time.sleep(0.5)             # puść klawisze skrótu, zanim makro zacznie pisać
        self._try_run(mid)

    def _try_run(self, mid: str) -> None:
        try:
            with self.engine.lock:
                self.engine.op_run("user", mid, event={"how": "key"})
        except MacroError as problem:
            self._notice(self.engine.macros[mid], f"Nie mogę uruchomić makra: {problem}")

    def _paused_already(self, x: dict, run: dict, at: int | None) -> None:
        from modules._popup import Question
        e, mid = self.engine, x["id"]

        def reply(answer: str) -> None:
            if answer == "Wznów":
                with e.lock:
                    e.op_resume("user", mid)
            else:
                self._try_run(mid)
        Question(x["name"], f"Makro stoi na kroku {at or '…'}." + (" Czeka na odpowiedź." if run["status"] == "waiting" else ""),
                 ["Od początku"] if run["status"] == "waiting" else ["Wznów", "Od początku"], reply, lambda: e._paused(x) is run).start()

    # --- gdy nikt nie patrzy na okno ---

    def finished(self, run: dict) -> None:
        """Makro spoza okna stanęło: powiedz o tym na pulpicie, bo okno może być zamknięte."""
        e, event, mid = self.engine, run.get("event") or {}, run["macro"]
        self.ended[mid] = time.time()
        x, status, ask = e.macros.get(mid), run["status"], run.get("ask") or {}
        if not x or event.get("how") not in ("key", "file") or status not in ("failed", "waiting") or ask.get("popup"):
            return
        about = f" Plik: {os.path.basename(event['paths'][0])}." if event.get("paths") else ""
        step = (e._run_view(x) or {}).get("step") or "…"

        def still() -> bool:
            return e.runs.get(mid) is run and run["status"] == status and (run.get("ask") or {}) == ask
        if ask.get("consent") in ("screen", "browser"):
            what = "myszy i klawiatury" if ask["consent"] == "screen" else "przeglądarki Chrome"
            return self._ask(x, f"Makro prosi o zgodę na użycie {what}.{about}", ["Zezwól", "Nie zezwalaj"], still,
                             lambda answer: e.op_allow("user", mid, answer == "Zezwól"))
        text = {True: "Makro czeka na Twoją zgodę", False: "Makro czeka na Ciebie"}[bool(ask.get("consent"))] if status == "waiting" else "Makro zatrzymał błąd"
        self._notice(x, f"{text} w kroku {step}.{about}", still)

    def _ask(self, x: dict, text: str, buttons: list[str], still, act) -> None:
        from modules._popup import Question

        def reply(answer: str) -> None:
            with self.engine.lock:
                if still():
                    act(answer)
        Question(x["name"], text, buttons, reply, still).start()

    def _notice(self, x: dict, text: str, still=None) -> None:
        end = time.monotonic() + 60
        from modules._popup import Question
        Question(x["name"], text, ["Pokaż okno makr"], lambda _: self._open_window(), still or (lambda: time.monotonic() < end)).start()

    def _open_window(self) -> None:
        info = json.loads((self.engine.folder / "engine.json").read_text())
        webbrowser.open(f"http://127.0.0.1:{info['port']}/#token={info['token']}")


# --- start silnika po zalogowaniu -----------------------------------------

def _autostart_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "rigid-macros.desktop"


def autostart() -> bool:
    try:            # Hidden=true: wyłączone w ustawieniach systemu
        return "Hidden=true" not in _autostart_file().read_text("utf-8").splitlines()
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    path = _autostart_file()
    if not on:
        path.unlink(missing_ok=True)
        return
    command = re.sub(r'(["`$\\])', r"\\\1", str(Path(__file__).parent.parent / "makro")).replace("%", "%%")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\nType=Application\nName=Makra\nComment=Silnik makr: skróty i nowe pliki w folderach\n"
                    f'Exec="{command}" silnik\nIcon=media-playback-start\nTerminal=false\n', "utf-8")
