"""
modules/learn.py — klocki, które uczą się na Twoich odpowiedziach. Sama sieć jest w modules/_net.py.

Perceptron zgaduje i zapamiętuje, na co patrzył, a „Naucz perceptron” podaje mu potem dobrą
odpowiedź. Dwa klocki, bo odpowiedź bywa znana dopiero kilka kroków później. Wiedza leży
w folderze silnika (networks/) i jest wspólna dla wszystkich makr, które użyją tej samej nazwy.
"""

import csv
import hashlib
import io
import json
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from engine import macros as m
from engine.blocks import Field, Gives, Module, choice, flag, items, number, text
from modules import _desk as desk
from modules import _kwin as kwin
from modules import _net as net

MODULE = Module("learn", "Uczenie się")
LIMIT = 50_000      # tyle przykładów z pliku najwyżej


def _network(label: str) -> Field:
    return Field(label, "network")


@MODULE.block("perceptron", "Perceptron", "A small network that guesses one of the outputs from its inputs (rows) and learns from the block teach. "
              "Goes out by the guessed output, or by unsure when the confidence is below sure_from. learning: how fast it learns, or frozen.",
              kind="logic", graph_only=True, own_rows="values", ways="options", exits={"unsure": "nie wiem"},
              gives=Gives("typ", "record", "answer, best, confidence"),
              outputs={"answer": ("odpowiedź", "text"), "best": ("najlepszy typ", "text"), "confidence": ("pewność w %", "number")},
              network=_network("Nazwa sieci"),
              options=items("Wyjścia, każde w osobnym wierszu"),
              learning=choice("Uczenie", {"frozen": "zamrożone", "slow": "powolne", "normal": "zwykłe", "fast": "szybkie"}, "normal"),
              sure_from=number("Od ilu procent pewności zgadywać", 60),
              clock=flag("Patrz też na godzinę i dzień tygodnia", True),
              window=flag("Patrz też na program, którego teraz używasz", False),
              hidden=choice("Neurony pośrednie", {"0": "bez, wystarczą prawie zawsze", "16": "16, gdy liczy się połączenie kilku wejść"}, "0"),
              replays=number("Ile dawnych przykładów powtórzyć przy każdej nauce", 20, advanced=True),
              check=number("Co który pewny typ i tak wypuścić przez „nie wiem”, żeby go sprawdzić (0 = nigdy)", 10, advanced=True),
              help="Mała sieć, która zgaduje jedną z podanych odpowiedzi i uczy się na Twoich. Każde wyjście ma własną drogę, a gdy pewność jest za mała, "
                   "makro idzie przez „nie wiem”.\n\n"
                   "Dodaj wejścia, czyli to, na co ma patrzeć: plik, tekst, liczbę albo tak/nie. Z pliku sam bierze rodzaj, słowa z nazwy, folder, wielkość i wiek. "
                   "Dobrą odpowiedź podaje potem klocek „Naucz perceptron”. „Zamrożone” zgaduje dalej, ale nic już nie zmienia. W panelu widać trafność obok "
                   "najprostszej reguły: jeśli reguła jest tak samo dobra, wystarczy „Wybierz drogę”.\n\n"
                   "Przykład: wejście plik, wyjścia Faktury, Muzyka i Kosz. Za „nie wiem” wstaw „Zapytaj”, a za nim „Naucz perceptron” z Twoją odpowiedzią.")
def perceptron(ctx, network, options, learning, sure_from, clock, window, hidden, replays, check, rows):
    options = list(dict.fromkeys(str(o).strip() for o in options if str(o).strip()))
    if len(options) < 2:
        raise ValueError("the perceptron needs at least 2 outputs")
    if "unsure" in (o.casefold() for o in options):
        raise ValueError("an output can't be named unsure")
    if not 0 <= sure_from <= 100:
        raise ValueError("sure_from must be from 0 to 100 percent")
    if not rows and not clock and not window:
        raise ValueError("the perceptron has no inputs")
    home, size = ctx.settings["home"], int(hidden)
    seen = net.see(rows, time.time(), clock, _program() if window else "")
    with net.lock:
        brain = net.read(home, network) or net.Net(size)
        if brain.hidden != size and learning != "frozen":
            brain = brain.rebuilt(size)
            net.write(home, network, brain)
        chances, why = brain.guess(seen, options)
        best = max(chances, key=chances.get)
        sure = 100 * chances[best] >= sure_from and brain.experience > 0
        audit = False
        if sure and check >= 1:
            brain.unchecked += 1
            if audit := brain.unchecked >= check:
                brain.unchecked = 0
            net.write(home, network, brain)
    ctx.shared.setdefault("guesses", {})[str(network).strip().casefold()] = {
        "seen": seen, "best": best, "sure": sure, "options": options, "learning": learning, "replays": replays, "hidden": size}
    percent = round(100 * chances[best])
    lines = [f"Typ: {best}, pewność {percent}%"]
    if why:
        lines.append("Przemawia za tym: " + ", ".join(why))
    if audit:
        lines.append("Wychodzi przez „nie wiem” tylko dla sprawdzenia.")
    elif not sure:
        lines.append(f"Za mało, żeby zgadywać (próg {sure_from:g}%)." if brain.experience else "Sieć nie widziała jeszcze żadnej dobrej odpowiedzi.")
    others = sorted((o for o in options if o != best), key=lambda o: -chances[o])[:5]
    lines.append("Pozostałe: " + ", ".join(f"{o} {round(100 * chances[o])}%" for o in others))
    ctx.show("\n".join(lines))
    return {"answer": best if sure and not audit else "unsure", "best": best, "confidence": percent}


@MODULE.block("teach", "Naucz perceptron", "Tells a perceptron the right answer to its last guess in this run, so it learns. "
              "Gives yes when the guess was right. A frozen perceptron is only graded. source=file: learns from a CSV file instead, one example per row, "
              "columns named like the perceptron's inputs, one column with the right answer; gives the accuracy in percent on examples kept aside.",
              kind="logic", graph_only=True, gives=Gives("trafione", "yes_no", "yes"),
              network=_network("Nazwa sieci"),
              source=choice("Skąd się uczy", {"guess": "z odpowiedzi na ostatni typ", "file": "z pliku z przykładami"}, "guess"),
              answer=replace(text("Dobra odpowiedź", ""), when={"source": ["guess"]}),
              file=Field("Plik CSV", "file", "", False, when={"source": ["file"]}),
              column=replace(text("Kolumna z dobrą odpowiedzią (puste = ostatnia)", ""), when={"source": ["file"]}),
              help="Podaje perceptronowi dobrą odpowiedź na jego ostatni typ w tym uruchomieniu albo uczy go z góry, z pliku CSV z przykładami.\n\n"
                   "Odpowiedź musi być jednym z wyjść perceptronu. Najlepiej, żeby pochodziła od Ciebie albo z tego, co naprawdę się stało. Nie podłączaj tu własnego "
                   "typu perceptronu, bo będzie utwierdzał się w błędach. Zamrożona sieć dostaje tylko ocenę. Możesz też nauczyć sieć z góry, z pliku CSV: pierwszy "
                   "wiersz to nazwy kolumn takie same jak wejścia perceptronu, każdy następny to jeden przykład, a jedna kolumna to dobra odpowiedź. Jedna piąta "
                   "przykładów idzie najpierw na sprawdzian, więc zobaczysz trafność na nieznanych. Nowy plik zastępuje poprzedni, a Twoje odpowiedzi zostają. "
                   "Ten sam plik drugi raz niczego nie zmienia.\n\n"
                   "Przykład: „Zapytaj” z listą Faktury, Muzyka, Kosz i linia od odpowiedzi do tego klocka. W pliku: plik;folder, a pod spodem "
                   "faktura_maj.pdf;Faktury.")
def teach(ctx, network, source, answer, file, column):
    if source == "file":
        return _from_file(ctx, network, file, column)
    if not str(answer).strip():
        raise ValueError("the right answer is empty")
    key = str(network).strip().casefold()
    guess = ctx.shared.get("guesses", {}).get(key)
    if guess is None:
        raise ValueError(f"the perceptron {network!r} has not guessed anything since it was last taught in this run")
    truth = next((o for o in guess["options"] if o.casefold() == str(answer).strip().casefold()), None)
    if truth is None:
        raise ValueError(f"the answer {str(answer)[:60]!r} is not one of the outputs: {', '.join(guess['options'])}")
    home, right = ctx.settings["home"], guess["best"] == truth
    with net.lock:
        brain = net.read(home, network)
        if brain is None:
            brain = net.Net(guess["hidden"])
        brain.grade(guess["seen"], guess["best"], guess["sure"], truth)
        if guess["learning"] != "frozen":
            brain.learn(guess["seen"], truth, net.PACE[guess["learning"]], guess["replays"])
        net.write(home, network, brain)
        report = brain.report()
    del ctx.shared["guesses"][key]
    ctx.show(f"{'Trafione' if right else 'Nietrafione'}: typ {guess['best']}, dobra odpowiedź {truth}.\n"
             f"Z ostatnich {report['checked']} sprawdzonych: sieć {report['net']}%, najlepsza prosta reguła ({report['rule_name']}) {report['rule']}%.")
    return "yes" if right else "no"


def _from_file(ctx, network: str, file: str, column: str) -> int:
    path = Path(str(file).strip()).expanduser()
    if not str(file).strip() or not path.is_file():
        raise ValueError(f"there is no training file {str(file).strip()!r}")
    home, setup = ctx.settings["home"], _pair(ctx, network)
    if setup.get("learning") == "frozen":
        raise ValueError(f"the perceptron {network!r} is frozen, so it can't learn from a file")
    raw = path.read_bytes()
    with net.lock:
        old = net.read(home, network)
    size = int(setup.get("hidden") or (old.hidden if old else 0))
    inputs, outputs = setup.get("inputs"), setup.get("outputs")
    mark = hashlib.sha256(raw + json.dumps([str(column).strip(), size, inputs, outputs]).encode()).hexdigest()[:16]
    if old and old.file.get("mark") == mark and old.hidden == size:
        ctx.show(f"Sieć uczyła się już z tego pliku, więc nic nie zmieniam.\n{_exam(old.file)}")
        return old.file["net"]
    lessons, notes = _lessons(raw, column, inputs, outputs)
    options = outputs or list(dict.fromkeys(y for _, y in lessons))
    order = np.random.default_rng(0).permutation(len(lessons))
    aside = len(lessons) // 5
    tell = lambda text, start: lambda done: (ctx.check_stop(), ctx.progress(f"{text} {start + round(50 * done)}%"))     # noqa: E731
    trial = net.Net.schooled(size, [lessons[i] for i in order[aside:]], tell("uczy się na próbę", 0))
    result = trial.sat_exam([lessons[i] for i in order[:aside]], options, setup.get("sure_from", 60))
    brain = net.Net.schooled(size, lessons, tell("uczy się na wszystkim", 50))
    brain.file = {"mark": mark, "name": path.name, "rows": len(lessons), **result}
    with net.lock:
        if now := net.read(home, network):          # w trakcie nauki inne makro mogło dostać odpowiedź
            brain.carry_on(now)
            net.keep_undo(home, network)
        net.write(home, network, brain)
    ctx.show("\n".join([f"Nauczona na {len(lessons)} przykładach z pliku {path.name}.", _exam(brain.file), *notes]))
    return result["net"]


def _exam(file: dict) -> str:
    sure = f" Gdy była pewna ({file['sure']} razy), trafiła w {file['sure_right']}%." if file["sure"] else " Ani razu nie była pewna."
    return (f"Sprawdzian na {file['tested']} przykładach, których nie widziała: sieć {file['net']}%, "
            f"najlepsza prosta reguła ({file['rule_name']}) {file['rule']}%.{sure}")


def _pair(ctx, network: str) -> dict:
    """Ustawienia perceptronu o tej nazwie z tego samego makra. Puste, gdy go tu nie ma."""
    name = str(network).strip().casefold()
    step = next((s for s, _ in m.walk(ctx.steps()) if s["block"] == "perceptron" and str(s["args"].get("network", "")).strip().casefold() == name), None)
    if step is None:
        return {}
    args, options = step["args"], step["args"].get("options")
    fixed = isinstance(options, list) and not any(m.has_ref(o) for o in options)
    limit = args.get("sure_from", 60)
    return {"inputs": [r["name"] for r in step.get("rows", [])], "outputs": list(dict.fromkeys(str(o).strip() for o in options if str(o).strip())) if fixed else None,
            "learning": args.get("learning"), "hidden": args.get("hidden", "0"), "sure_from": limit if isinstance(limit, (int, float)) else 60}


def _lessons(raw: bytes, column: str, inputs: list[str] | None, outputs: list[str] | None) -> tuple[list[tuple[dict, str]], list[str]]:
    """Przykłady z CSV i uwagi dla człowieka. inputs i outputs: z perceptronu, None = nieznane."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1250", "replace")          # Excel po polsku
    head = text.split("\n", 1)[0]
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=max(";\t,", key=head.count)) if any(c.strip() for c in r)]
    except csv.Error as e:
        raise ValueError(f"the training file is not a good CSV: {e}") from None
    if not rows:
        raise ValueError("the training file is empty")
    names = [c.strip() for c in rows[0]]
    if len(names) < 2:
        raise ValueError("the training file needs at least 2 columns: an input and the right answer")
    wanted = str(column).strip()
    at = next((i for i, n in enumerate(names) if n.casefold() == wanted.casefold()), None) if wanted else len(names) - 1
    if at is None:
        raise ValueError(f"the training file has no column {wanted!r}; it has: {', '.join(names)}")
    used = {}
    for i, name in enumerate(names):
        if i == at or not name:
            continue
        # „dane.autor” to pole autor wejścia dane
        known = name if inputs is None else next((k + name[len(k):] for k in inputs if name.casefold() == k.casefold() or name.casefold().startswith(k.casefold() + ".")), None)
        if known:
            used[i] = known
    if not used:
        raise ValueError(f"no column of the training file is an input of the perceptron; columns: {', '.join(names)}; inputs: {', '.join(inputs or []) or 'none'}")
    lessons, empty, strange, now = [], 0, {}, time.time()
    canon = {o.casefold(): o for o in outputs or []}
    for row in rows[1:]:
        said = row[at].strip() if at < len(row) else ""
        if not said:
            empty += 1
            continue
        truth = canon.get(said.casefold()) if outputs else canon.setdefault(said.casefold(), said)
        if truth is None:
            strange[said] = strange.get(said, 0) + 1
            continue
        lessons.append((net.see({name: row[i].strip() if i < len(row) else "" for i, name in used.items()}, now, False, past=True), truth))
    if strange:
        raise ValueError(f"the training file has answers that are not outputs of the perceptron: {', '.join(f'{k} ({n})' for k, n in list(strange.items())[:8])}")
    if len(lessons) < 10 or len({y for _, y in lessons}) < 2:
        raise ValueError(f"the training file needs at least 10 examples and 2 different answers, it has {len(lessons)} and {len({y for _, y in lessons})}")
    notes = []
    if inputs is None:
        notes.append(f"W tym makrze nie ma perceptronu o tej nazwie. Jego wejścia muszą nazywać się: {', '.join(used.values())}.")
    else:
        skipped = [n for i, n in enumerate(names) if i != at and i not in used and n]
        absent = [k for k in inputs if not any(u == k or u.startswith(k + ".") for u in used.values())]
        if skipped:
            notes.append(f"Pominięte kolumny, bo nie ma takich wejść: {', '.join(skipped)}.")
        if absent:
            notes.append(f"Tych wejść nie ma w pliku, więc sieć nic o nich nie wie: {', '.join(absent)}.")
    if empty:
        notes.append(f"Pominięte wiersze bez odpowiedzi: {empty}.")
    if len(lessons) > LIMIT:
        raise ValueError(f"the training file has {len(lessons)} examples, the most is {LIMIT}")
    return lessons, notes


def _program() -> str:
    """Program, którego okno jest teraz aktywne; pusty, gdy nie da się tego sprawdzić."""
    try:
        found = desk.window_info(kwin.look()["active"])
    except Exception:
        return ""
    return found["app"] if found else ""
