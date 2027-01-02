"""
engine/blocks.py — czym jest klocek i jak podłącza się moduły.

Moduł to plik w folderze modules/ z obiektem MODULE:

    from engine.blocks import Module, text, number

    MODULE = Module("files", "Pliki")

    @MODULE.block("read_file", "Czytaj plik", "Reads a text file.",
                  path=text("Ścieżka"))
    def read_file(ctx, path):
        return Path(path).read_text()

Nazwa klocka jest wszędzie ta sama: w oknie, w narzędziach modelu i w
zapisanym makrze. Opis (dla modelu) jest po angielsku, tytuł i etykiety
pól oraz help (dla człowieka) po polsku. Klocek zwraca wynik, a błąd zgłasza wyjątkiem.
"""

import importlib
import pkgutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable


class Stopped(Exception):
    """Ktoś poprosił o zatrzymanie makra."""


class NeedsConsent(Exception):
    """Klocek chce zrobić coś, na co musi się zgodzić człowiek w oknie."""

    def __init__(self, what: str, subject: str, key: str, plan: list[dict], lasting: bool = False):
        super().__init__(f"the user has to allow this first: {what} {subject}")
        self.what, self.subject, self.key, self.plan, self.lasting = what, subject, key, plan, lasting


class NeedsSpot(Exception):
    """Klocek nie widzi elementu. Człowiek wskaże go na zrzucie, a krok ruszy od nowa."""

    def __init__(self, field: str, reason: str, shot: str):
        super().__init__(reason)
        self.field, self.shot = field, shot


class Failed(ValueError):
    """Klocek się nie udał, ale ma wynik, np. kod wyjścia komendy. W grafie jest dostępny za kropką „błąd”."""

    def __init__(self, text: str, output: dict):
        super().__init__(text)
        self.output = output


class NeedsWindow(ValueError):
    """Do nazwy pasuje kilka okien albo żadne, więc człowiek wskaże jedno z listy, a krok ruszy od nowa."""

    def __init__(self, name: str, windows: list[dict], none: bool = False):
        titles = "; ".join(w["title"] for w in windows) or "none"
        super().__init__(f"there is no window {name!r}; open windows: {titles}" if none else
                         f"{len(windows)} windows match {name!r}: {titles}. Give the whole title of one of them")
        self.name, self.windows = name, [{k: w[k] for k in ("id", "title", "app", "monitor") if k in w} for w in windows]


@dataclass(frozen=True)
class Field:
    label: str
    type: str = "text"              # text | number | choice | list | flag | long | folder | file | files | new_file | chapters | model
                                    # | database | table | new_table | filter | mapping | sql | bash | python | spot | patch | pattern | window | network | layouts
                                    # | page_element | read_element
    default: Any = None
    required: bool = True
    choices: tuple[tuple[str, str], ...] = ()   # (wartość, etykieta)
    when: dict[str, list[str]] | None = None    # w oknie widoczne tylko przy tych wartościach innego pola
    advanced: bool = False          # w oknie schowane pod „Zaawansowane”
    secret: bool = False            # pole umie przyjąć hasło z klocka „Zapytaj” (ctx.reveal); inne dostają błąd
    blank: bool = False             # patch: w ramce może nic nie być, bo dopiero coś się w niej pojawi
                                    # layouts: sama nazwa zestawu, bez panelu z przykładami
    graph_only: bool = False        # tylko w grafie i bez kropki
    takes: str = ""                 # typ kropki w grafie, gdy inny niż wynika z type (engine/ports.py)


def text(label: str, default: str | None = None, advanced: bool = False) -> Field:
    return Field(label, "text", default, default is None, advanced=advanced)


def long_text(label: str, optional: bool = False) -> Field:
    return Field(label, "long", "" if optional else None, not optional)


def page_element(label: str, default: str | None = None, reads: bool = False) -> Field:
    """Element strony; w oknie z przyciskiem „Wskaż na stronie”. reads: wskazuje się tekst albo obraz, a nie to, co można kliknąć."""
    return Field(label, "read_element" if reads else "page_element", default, default is None)


def number(label: str, default: float | None = None, advanced: bool = False, when: dict[str, list[str]] | None = None) -> Field:
    return Field(label, "number", default, default is None, advanced=advanced, when=when)


def items(label: str, optional: bool = False, when: dict[str, list[str]] | None = None, advanced: bool = False) -> Field:
    return Field(label, "list", [] if optional else None, not optional, when=when, advanced=advanced)


def database(label: str) -> Field:
    return Field(label, "database", "", False)  # puste = domyślna, ustawiana w oknie


def table(label: str, new: bool = False) -> Field:
    return Field(label, "new_table" if new else "table")


def filters(label: str, required: bool = False) -> Field:
    return Field(label, "filter", None if required else [], required)     # lista warunków „kolumna > wartość”


def mapping(label: str) -> Field:
    return Field(label, "mapping", [], False)   # lista „kolumna = pole”


def sql_text(label: str) -> Field:
    return Field(label, "sql")                  # klocek dostaje (polecenie, wartości)


def bash_command(label: str) -> Field:
    return Field(label, "bash")                 # klocek dostaje macros.Bash


def python_code(label: str) -> Field:
    return Field(label, "python")               # klocek dostaje macros.Code


def spot(label: str, optional: bool = False, when: dict[str, list[str]] | None = None) -> Field:
    return Field(label, "spot", "" if optional else None, not optional, when=when)  # {"anchor", "dx", "dy"}, wskazywane na zrzucie


def patch(label: str, blank: bool = False, optional: bool = False) -> Field:
    return Field(label, "patch", "" if optional else None, not optional, blank=blank)                # ramka na zrzucie: {"anchor", "page", "box"}


def pattern(label: str) -> Field:
    return Field(label, "pattern")              # wynik klocka „Wzorzec”


def window(label: str) -> Field:
    return Field(label, "window")               # w oknie lista otwartych okien


def model(label: str) -> Field:
    return Field(label, "model", "", False)     # w oknie lista modeli z lokalnego serwera


def flag(label: str, default: bool = False, advanced: bool = False) -> Field:
    return Field(label, "flag", default, False, advanced=advanced)


def folder(label: str, default: str | None = None, advanced: bool = False) -> Field:
    return Field(label, "folder", default, default is None, advanced=advanced)       # w oknie z przyciskiem wyboru


def file(label: str) -> Field:
    return Field(label, "file")


def chapters(label: str) -> Field:
    return Field(label, "chapters", "", False)      # w oknie lista rozdziałów pliku z pola path


def files(label: str) -> Field:
    return Field(label, "files")        # lista ścieżek


def new_file(label: str, optional: bool = False) -> Field:
    return Field(label, "new_file", "" if optional else None, not optional)     # plik, którego może jeszcze nie być


def choice(label: str, choices: dict[str, str], default: str | None = None) -> Field:
    return Field(label, "choice", default, default is None, tuple(choices.items()))


@dataclass(frozen=True)
class Gives:
    """Wynik klocka: domyślna nazwa, rodzaj (KINDS w engine/flow.py) i przykład."""
    name: str
    kind: str
    example: str
    auto: bool = True                   # czy nowy krok od razu dostaje tę nazwę


SETTLE = 1.3            # po tylu sekundach od kliknięcia albo klawisza wierzymy, że program już zareagował


@dataclass(frozen=True)
class Block:
    name: str
    title: str
    desc: str
    fields: dict[str, Field]
    run: Callable[..., Any] | None      # None: klocek logiczny, wykonuje go silnik
    module: str
    kind: str = "action"                # kolor i ikona w oknie: action | wait | logic | ask | files | model
    branches: tuple[str, ...] = ()      # listy kroków w środku: steps, else
    can_try: bool = False               # tylko czyta, więc okno może go wypróbować bez uruchamiania makra
    group: str = ""                     # nagłówek na liście klocków
    outputs: dict[str, tuple[str, str]] = field(default_factory=dict)   # pola wyniku: nazwa -> (etykieta, rodzaj)
    gives: Gives | None = None          # None: klocek nic nie zwraca
    exits: dict[str, str] = field(default_factory=dict)     # wyjścia w grafie: wynik klocka -> etykieta; puste = jedno „dalej”
    own_rows: str = ""                  # wiersze dodawane przez człowieka: cases (wyjścia) | values (wejścia) | questions („Zapytaj”) | changes („Zmień pamięć”)
    ways: str = ""                      # pole z listą, której każda pozycja jest osobnym wyjściem; wynik ma wtedy pole answer
    pure: bool = False                  # tylko liczy, więc w grafie nie ma kolejności
    uses: str = ""                      # „mouse”: potrzebuje myszy albo okna
    graph_only: bool = False            # zwykła lista kroków go nie pokazuje
    help: str = ""                      # pomoc dla człowieka, po polsku: co robi, kiedy go użyć, przykład; pusta linia dzieli akapity

    def result_kind(self, args: dict) -> str:
        """Rodzaj wyniku z takimi ustawieniami: pytanie o liczbę i odczytana liczba to liczby, a nie tekst."""
        if self.name == "teach" and args.get("source") == "file":
            return "number"
        if args.get("answer") == "path":
            return "file"
        if self.name == "edit_text" and args.get("do") == "split":
            return "list"
        if self.name == "read_clipboard" and args.get("what") == "image":
            return "file"
        return "number" if "number" in (args.get("answer"), args.get("what")) else self.gives.kind

    def view(self) -> dict:
        return {
            "name": self.name, "title": self.title, "desc": self.desc, "module": self.module,
            "kind": self.kind, "can_try": self.can_try, "group": self.group, "outputs": {k: label for k, (label, _) in self.outputs.items()},
            "gives": asdict(self.gives) if self.gives else None, "branches": list(self.branches),
            "exits": self.exits, "own_rows": self.own_rows, "pure": self.pure, "uses": self.uses, "graph_only": self.graph_only, "help": self.help,
            "fields": [{"name": n, "label": f.label, "type": f.type, "default": f.default, "required": f.required, "advanced": f.advanced, "when": f.when, "blank": f.blank, "graph_only": f.graph_only,
                        "choices": [{"value": v, "label": t} for v, t in f.choices]}
                       for n, f in self.fields.items()],
        }


@dataclass
class Module:
    name: str
    title: str
    uses: str = ""                      # to samo dla wszystkich klocków modułu, patrz Block.uses
    blocks: list[Block] = field(default_factory=list)

    def add(self, name: str, title: str, desc: str, /, run=None, kind="action", branches=(), outputs=None,
            can_try=False, gives=None, exits=None, own_rows="", ways="", pure=False, uses="", graph_only=False, help="", **fields: Field) -> None:
        self.blocks.append(Block(name, title, desc, fields, run, self.name, kind, tuple(branches),
                                 can_try, self.title, 
                                 {k: v if isinstance(v, tuple) else (v, "text") for k, v in (outputs or {}).items()}, gives,
                                 exits or {}, own_rows, ways, pure, uses or self.uses, graph_only, help))

    def block(self, name: str, title: str, desc: str, /, kind: str = "action", outputs: dict[str, str | tuple[str, str]] | None = None,
              can_try: bool = False, gives: Gives | None = None, exits: dict[str, str] | None = None, own_rows: str = "", ways: str = "", pure: bool = False, uses: str = "",
              graph_only: bool = False, help: str = "", **fields: Field):
        def register(fn):
            self.add(name, title, desc, fn, kind, outputs=outputs, can_try=can_try, gives=gives, exits=exits, own_rows=own_rows, ways=ways, pure=pure, uses=uses,
                     graph_only=graph_only, help=help, **fields)
            return fn
        return register


class Context:
    """To, co klocek dostaje od silnika jako pierwszy argument."""

    def __init__(self, stopping: Callable[[], bool] = lambda: False,
                 progress: Callable[[str], None] = lambda text: None, allowed: tuple[str, ...] = (),
                 memory: dict | None = None, journal: Callable[..., None] = lambda action, path, to=None: None,
                 settings: dict | None = None, shared: dict | None = None, macro: str = "",
                 single: bool = False, by: str = "user", quick: bool = False, stop: Callable[[], None] = lambda: None,
                 reveal: Callable[[str], str] = lambda text: text, within: str = "",
                 steps: Callable[[], list[dict]] = list):
        self.reveal = reveal            # znacznik hasła -> hasło, patrz engine/secret.py
        self.steps = steps              # klocki makra, w którym leży ten klocek, np. gdy szuka swojej pary
        self._stopping = stopping
        self._allowed = allowed
        self.stopping = stopping
        self.stop = stop                # zatrzymuje makro, np. gdy człowiek naciśnie Esc
        self.settings = settings or {}  # ustawienia z okna: db (domyślna baza), backups (folder kopii)
        self.shared = {} if shared is None else shared      # wspólne dla kroków jednego uruchomienia, np. wybrane okno
        self.macro = macro
        self.within = within or macro   # makro, w którym leży klocek: inne niż macro, gdy działa w środku innego
        self.quick = quick              # człowiek zaraz robi następny krok: bez zrzutu na koniec i bez ruszania myszy
        self.single, self.by = single, by       # krok wykonywany osobno i kto go zlecił: user | model
        self.shot: str | None = None    # id zrzutu po tym kroku, patrz modules/_desk.py
        self.memory = {} if memory is None else memory      # przetrwa zatrzymanie kroku, znika po jego końcu
        self.journal = journal          # (co, ścieżka, dokąd): trwały dziennik zmian na dysku
        self.progress = progress        # krótki tekst widoczny przy działającym kroku
        self.window_text = ""           # patrz show()
        self.model_text = ""            # patrz tell()
        self.way = ""                   # wyjście w grafie, gdy klocek wybiera je sam, a nie samym wynikiem
        self.image: str | None = None   # ścieżka obrazu do pokazania modelowi i człowiekowi

    def show(self, text: str) -> None:
        """Dłuższy opis wyniku tylko dla okna; model dostaje sam wynik."""
        self.window_text = text[:20_000]

    def tell(self, text: str) -> None:
        """Dopisek dla modelu, gdy sam próbuje klocka przez macro_do."""
        self.model_text = text[:8_000]

    def allowed(self, key: str) -> bool:
        return key in self._allowed

    def need_consent(self, what: str, subject: str, key: str | None = None, plan: list[dict] | None = None,
                     lasting: bool = False) -> None:
        """Wołaj PRZED zrobieniem czegoś, czego nie da się cofnąć. Bez zgody klocek
        przerywa pracę, okno pyta człowieka, a po zgodzie klocek rusza od nowa.
        Zgoda na dane `what` (albo na dokładniejszy `key`) obowiązuje do końca
        uruchomienia, a z lasting=True na zawsze dla tego makra. plan: lista {path, to, size, …} do pokazania. Nowe `what` wymaga też tekstu w CONSENTS w engine/web/window.js."""
        if not self.allowed(key or what) and not self.allowed(what):
            raise NeedsConsent(what, subject, key or what, plan or [], lasting)

    def check_stop(self) -> None:
        if self._stopping():
            raise Stopped("stopped on request")

    def acted(self) -> None:
        """Klocek właśnie coś zrobił w programie na ekranie."""
        self.shared["acted"] = time.time()

    def settle(self) -> None:
        """Czeka, aż program na ekranie zdąży zareagować na ostatni ruch makra, gdy nie widać, czy już to zrobił."""
        self.sleep(min(SETTLE, max(0, SETTLE - (time.time() - self.shared.get("acted", 0)))))

    def sleep(self, seconds: float) -> None:
        """Czeka, ale reaguje na zatrzymanie. Używaj zamiast time.sleep."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.check_stop()
            time.sleep(min(left, 0.1))
        self.check_stop()


def load_modules(folder: Path | None = None) -> dict[str, Block]:
    """Zbiera klocki ze wszystkich plików w modules/."""
    folder = folder or Path(__file__).parent.parent / "modules"
    found: dict[str, Block] = {}
    for info in sorted(pkgutil.iter_modules([str(folder)]), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue                    # pliki pomocnicze modułów
        module = importlib.import_module(f"modules.{info.name}")
        for b in module.MODULE.blocks:
            if b.name in found:
                raise ValueError(f"block {b.name!r} is defined in both {found[b.name].module} and {b.module}")
            found[b.name] = b
    return found
