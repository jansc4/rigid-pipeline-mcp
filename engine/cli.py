"""Uruchamia makra z terminala, skryptu albo menu.

  makro lista                              zapisane makra i ich parametry
  makro uruchom NAZWA [parametr=wartość]   uruchamia i czeka na koniec
        --plik ŚCIEŻKA                     plik dla klocka „Start” (można podać kilka razy)
        --nie-czekaj                       kończy od razu, a makro działa dalej
        --od-poczatku                      także wtedy, gdy makro stoi na błędzie albo pytaniu
  makro wznow NAZWA                        rusza od kroku, na którym stanęło
  makro stan NAZWA                         co teraz robi
  makro zatrzymaj NAZWA
  makro okno                               otwiera okno makr
  makro silnik                             włącza silnik w tle (skróty i nowe pliki)

Kod wyjścia: 0 skończone, 1 błąd albo zatrzymane, 2 złe polecenie. Ctrl+C zatrzymuje makro."""

import sys
import time
import webbrowser
from pathlib import Path

from engine import client
from engine.macros import MacroError

STOOD = ("failed", "waiting", "stopped")


class Wrong(Exception):
    """Złe polecenie."""


def main(argv: list[str]) -> int:
    what, rest = (argv[0], argv[1:]) if argv else ("pomoc", [])
    commands = {"lista": _list, "uruchom": _run, "wznow": _resume, "wznów": _resume, "stan": _state, "zatrzymaj": _stop, "okno": _window, "silnik": _engine}
    if what in ("pomoc", "-h", "--help", "--pomoc"):
        print(__doc__)
        return 0
    try:
        if what not in commands:
            raise Wrong(f"nie znam polecenia „{what}”; wpisz: makro pomoc")
        return commands[what](rest)
    except Wrong as e:
        print(e, file=sys.stderr)
        return 2
    except MacroError as e:
        print(e, file=sys.stderr)
        return 1


def _call(op: str, **args) -> dict:
    return client.call(op, by="user", **args)


def _one(rest: list[str]) -> str:
    if len(rest) != 1:
        raise Wrong("podaj nazwę jednego makra; nazwę ze spacjami weź w cudzysłów")
    return rest[0]


def _list(rest: list[str]) -> int:
    for x in sorted(_call("list")["macros"], key=lambda x: x["name"].casefold()):
        params = " ".join(f"{p['name']}={p['value']}" for p in x["params"])
        print(f"{x['name']}" + (f"  [{params}]" if params else "") + (f"  {x['desc']}" if x["desc"] else ""))
    return 0


def _run(rest: list[str]) -> int:
    names, params, files, wait, anew = [], {}, [], True, False
    todo = list(rest)
    while todo:
        word = todo.pop(0)
        if word == "--plik" or word.startswith("--plik="):
            path = word.removeprefix("--plik=") if "=" in word else todo.pop(0) if todo else ""
            path = Path(path).expanduser().absolute() if path else None
            if path is None or not path.exists():
                raise Wrong(f"nie ma pliku {path or ''}".strip())
            files.append(str(path))
        elif word == "--nie-czekaj":
            wait = False
        elif word in ("--od-poczatku", "--od-początku"):
            anew = True
        elif word.startswith("--"):
            raise Wrong(f"nie znam opcji {word}; wpisz: makro pomoc")
        elif names and "=" in word:
            name, value = word.split("=", 1)
            params[name] = value
        else:
            names.append(word)
    x = _call("show", macro=_one(names))["macro"]
    known = {p["name"]: p["value"] for p in x["params"]}
    for name, value in params.items():          # liczba ma zostać liczbą
        if isinstance(known.get(name), (int, float)) and not isinstance(known[name], bool):
            try:
                params[name] = float(value) if "." in value else int(value)
            except ValueError:
                raise Wrong(f"{name} musi być liczbą, a jest „{value}”") from None
    if x["run"] and x["run"]["status"] in STOOD and not anew:
        raise MacroError(f"„{x['name']}” stoi na kroku {x['run']['step'] or '…'}. Wpisz: makro wznow „{x['name']}”, albo dodaj --od-poczatku")
    _call("run", macro=x["id"], params=params, event={"how": "terminal", "paths": files})
    return _follow(x["id"]) if wait else 0


def _resume(rest: list[str]) -> int:
    x = _call("show", macro=_one(rest))["macro"]
    if not x["run"] or x["run"]["status"] not in STOOD:
        raise MacroError(f"„{x['name']}” nie stoi, więc nie ma czego wznawiać")
    if x["run"]["status"] != "waiting":
        _call("resume", macro=x["id"])
    return _follow(x["id"])


def _follow(macro: str) -> int:
    """Czeka na koniec, wypisuje dziennik i pyta o to, o co pyta makro."""
    shown, told = 0, None
    try:
        while True:
            x = _call("show", macro=macro, wait_seconds=1)["macro"]
            run = x["run"]
            if run is None:
                raise MacroError("ktoś zaczął to makro od początku w oknie")
            for line in run["log"][shown:]:
                print(line["text"], flush=True)
            shown = len(run["log"])
            status, ask = run["status"], run["ask"] or {}
            if status == "done":
                return 0
            if status in ("failed", "stopped"):
                print(f"{'Błąd' if status == 'failed' else 'Zatrzymane'} w kroku {run['step'] or '…'}: {run['error'] or ''}".rstrip(": "), file=sys.stderr)
                return 1
            if status == "waiting":
                simple = not any(ask.get(k) for k in ("consent", "spot", "windows"))
                if simple and sys.stdin.isatty():
                    _answer(x, ask)
                elif told != ask:
                    told = ask
                    print("Makro czeka na Ciebie w oknie makr (makro okno)" + (f": {ask['question']}" if simple else "."), file=sys.stderr, flush=True)
                time.sleep(0.5)
    except KeyboardInterrupt:
        _call("stop", macro=macro)
        print("\nZatrzymane.", file=sys.stderr)
        return 1


def _answer(x: dict, ask: dict) -> None:
    said = input(f"{ask['question']}" + (f" [{' / '.join(ask['buttons'])}]" if ask.get("buttons") else "") + " ").strip()
    if not said and len(ask.get("buttons") or []) == 1:
        said = ask["buttons"][0]
    try:
        _call("resume", macro=x["id"], answer=said)
    except MacroError as e:
        print(e, file=sys.stderr)


def _state(rest: list[str]) -> int:
    run = _call("show", macro=_one(rest))["macro"]["run"]
    print(_told(run) if run else "jeszcze nie uruchomione")
    return 0


def _told(run: dict) -> str:
    names = {"running": "działa", "done": "skończone", "failed": "błąd", "waiting": "czeka na Ciebie", "stopped": "zatrzymane"}
    return names[run["status"]] + (f", krok {run['step']}" if run["step"] else "") + (f": {run['error']}" if run["error"] else "")


def _stop(rest: list[str]) -> int:
    _call("stop", macro=_one(rest))
    return 0


def _window(rest: list[str]) -> int:
    webbrowser.open(client.url())
    return 0


def _engine(rest: list[str]) -> int:
    client.ensure()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(1)
