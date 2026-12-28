"""
modules/graph.py — klocki, które mają sens tylko w grafie (engine/graph.py).

Wejście, Pamięć, Zmień pamięć, Wynik, Wybierz drogę i Zapytaj z przyciskami nie mają
funkcji, bo wykonuje je silnik. Klocki pure tylko liczą: nie mają kolejności, a silnik
pyta je o wynik wtedy, gdy ktoś go potrzebuje.
"""

from dataclasses import replace

from engine.blocks import Gives, Module, choice, items, long_text, number, text
from engine.core import compare
from engine.macros import MacroError
from modules.logic import CONDITIONS

MODULE = Module("graph", "Dane i drogi")
ANY = lambda f: replace(f, takes="any")  # noqa: E731

MODULE.add("input", "Wejście", "Where the graph starts; gives the macro's parameters.", kind="logic", graph_only=True, exits={"start": "start"})
MODULE.add("memory", "Pamięć", "Shows the variables of the macro. A line into it saves, a line out of it reads. show: names to show, empty for all. "
           "Every memory block shows the same bank.", kind="logic", graph_only=True, show=items("Które zmienne (puste = wszystkie)", optional=True))
MODULE.add("change", "Zmień pamięć", "Changes a variable exactly here. how: set, add (a number), append (to a list) or clear.", kind="logic", graph_only=True,
           name=text("Zmienna"), how=choice("Co zrobić", {"set": "ustaw", "add": "dodaj liczbę", "append": "dopisz do listy", "clear": "wyczyść"}, "set"),
           value=ANY(text("Wartość", "")))
MODULE.add("result", "Wynik", "Ends the macro and gives its results, one per row.", kind="logic", graph_only=True, own_rows="values")
MODULE.add("switch", "Wybierz drogę", "Goes out by the row equal to the value, or by other.", kind="logic", graph_only=True, own_rows="cases",
           value=ANY(text("Wartość")))
MODULE.add("ask_way", "Zapytaj z przyciskami", "Pauses with a question; each row is a button and a way out.", kind="ask", graph_only=True, own_rows="cases",
           question=long_text("Pytanie"))


@MODULE.block("compare", "Porównaj", "Gives yes or no.", kind="logic", graph_only=True, pure=True, gives=Gives("wynik", "yes_no", "yes"),
              left=ANY(text("Wartość")), **{"is": choice("Warunek", CONDITIONS, "equals")}, right=ANY(text("Porównaj z", "")))
def compare_values(ctx, left, right, **how):
    return "yes" if compare(left, how["is"], right) else "no"


@MODULE.block("calc", "Policz", "Counts with two numbers.", kind="logic", graph_only=True, pure=True, gives=Gives("wynik", "number", "7"),
              a=number("A"), how=choice("Działanie", {"+": "+", "-": "−", "*": "×", "/": "÷", "%": "reszta"}, "+"), b=number("B"))
def calc(ctx, a, how, b):
    if how in "/%" and b == 0:
        raise MacroError("can't divide by zero")
    value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b}[how]()
    return int(value) if isinstance(value, float) and value.is_integer() else value


@MODULE.block("compose", "Tekst", "Puts a text together. Each {name} that is not in memory gets its own input.", kind="logic", graph_only=True, pure=True,
              gives=Gives("tekst", "text", "Rozdział 3"), content=long_text("Tekst"))
def compose(ctx, content):
    return str(content)


@MODULE.block("from_list", "Z listy", "One item of a list and how many there are. which: 1 is the first, -1 the last.", kind="logic", graph_only=True, pure=True,
              gives=Gives("element", "record", "item, count"), outputs={"item": ("element", "any"), "count": ("ile", "number")},
              list=items("Lista"), which=number("Który (−1 = ostatni)", 1))
def from_list(ctx, list, which):
    at = which - 1 if which > 0 else which
    return {"item": list[at] if -len(list) <= at < len(list) else "", "count": len(list)}
