"""
modules/learn.py — klocki, które uczą się na Twoich odpowiedziach. Sama sieć jest w modules/_net.py.

Perceptron zgaduje i zapamiętuje, na co patrzył, a „Naucz perceptron” podaje mu potem dobrą
odpowiedź. Dwa klocki, bo odpowiedź bywa znana dopiero kilka kroków później. Wiedza leży
w folderze silnika (networks/) i jest wspólna dla wszystkich makr, które użyją tej samej nazwy.
"""

import time

from engine.blocks import Field, Gives, Module, choice, flag, items, number, text
from modules import _desk as desk
from modules import _kwin as kwin
from modules import _net as net

MODULE = Module("learn", "Uczenie się")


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
        sure = 100 * chances[best] >= sure_from and brain.taught > 0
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
        lines.append(f"Za mało, żeby zgadywać (próg {sure_from:g}%)." if brain.taught else "Sieć nie widziała jeszcze żadnej dobrej odpowiedzi.")
    others = sorted((o for o in options if o != best), key=lambda o: -chances[o])[:5]
    lines.append("Pozostałe: " + ", ".join(f"{o} {round(100 * chances[o])}%" for o in others))
    ctx.show("\n".join(lines))
    return {"answer": best if sure and not audit else "unsure", "best": best, "confidence": percent}


@MODULE.block("teach", "Naucz perceptron", "Tells a perceptron the right answer to its last guess in this run, so it learns. "
              "Gives yes when the guess was right. A frozen perceptron is only graded.",
              kind="logic", graph_only=True, gives=Gives("trafione", "yes_no", "yes"),
              network=_network("Nazwa sieci"), answer=text("Dobra odpowiedź"),
              help="Podaje perceptronowi dobrą odpowiedź na jego ostatni typ w tym uruchomieniu. Sieć najpierw dostaje ocenę, a potem się uczy.\n\n"
                   "Odpowiedź musi być jednym z wyjść perceptronu. Najlepiej, żeby pochodziła od Ciebie albo z tego, co naprawdę się stało. Nie podłączaj tu własnego "
                   "typu perceptronu, bo będzie utwierdzał się w błędach. Zamrożona sieć dostaje tylko ocenę.\n\n"
                   "Przykład: „Zapytaj” z listą Faktury, Muzyka, Kosz i linia od odpowiedzi do tego klocka.")
def teach(ctx, network, answer):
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


def _program() -> str:
    """Program, którego okno jest teraz aktywne; pusty, gdy nie da się tego sprawdzić."""
    try:
        found = desk.window_info(kwin.look()["active"])
    except Exception:
        return ""
    return found["app"] if found else ""
