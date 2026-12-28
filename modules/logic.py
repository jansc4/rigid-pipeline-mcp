"""
modules/logic.py — klocki logiczne.

repeat, each, if, break i ask nie mają funkcji: zmieniają kolejność
kroków, więc wykonuje je sam silnik (engine/core.py).
"""

from dataclasses import replace

from engine.blocks import Gives, Module, choice, items, long_text, number, text

MODULE = Module("logic", "Logika")
LOOP_EXITS = {"done": "koniec", "broken": "przerwano"}

CONDITIONS = {
    "equals": "jest równe", "not_equals": "jest inne niż",
    "contains": "zawiera", "not_contains": "nie zawiera",
    "greater": "jest większe niż", "less": "jest mniejsze niż",
    "empty": "jest puste", "not_empty": "nie jest puste",
}

MODULE.add("repeat", "Powtórz", "Repeats the steps inside it. {i} is the current round, from 1.",
           kind="logic", branches=("steps",), exits=LOOP_EXITS, times=number("Ile razy", 2))
MODULE.add("each", "Dla każdego", "Runs the steps inside it once per item of a list. {item} is the current item, "
           "{i} its number. list: a JSON list, text with one item per line, or a saved list such as {files}.",
           kind="logic", branches=("steps",), exits=LOOP_EXITS, list=items("Lista"))
MODULE.add("if", "Jeśli", "Runs the steps inside it only when the condition is true, otherwise the steps in "
           "its else branch. right is not used with empty and not_empty.",
           kind="logic", branches=("steps", "else"), exits={"yes": "tak", "no": "nie"}, left=replace(text("Wartość"), takes="any"),
           **{"is": choice("Warunek", CONDITIONS, "equals")}, right=replace(text("Porównaj z", ""), takes="any"))
MODULE.add("break", "Przerwij pętlę", "Leaves the nearest repeat or each. Put it inside an if.", kind="logic")
MODULE.add("ask", "Zapytaj", "Pauses the macro with a question. who=user: the person answers. who=model: a note to "
           "yourself, you check something and answer. The answer is saved as {answer} (or under save_as).",
           gives=Gives("odpowiedz", "text", "tak"),
              kind="ask", question=text("Pytanie"), who=choice("Kto odpowiada", {"user": "Ja", "model": "Model"}, "user"))


MODULE.add("note", "Notatka do siebie", "A note you leave for yourself. When the macro gets here it pauses and gives you the "
           "note back with the goal (the macro's desc), the progress and a picture of the window, so you can check that all "
           "is well. every: in a loop, only each N-th round. Your answer is saved as {answer} (or under save_as).",
           gives=Gives("odpowiedz", "text", "wszystko się zgadza", auto=False),
              kind="ask", note=long_text("O czym model ma sobie przypomnieć"), every=number("W pętli co ile powtórzeń", 1))


@MODULE.block("wait", "Czekaj", "Waits the given number of seconds.", kind="wait", seconds=number("Sekundy", 1))
def wait(ctx, seconds):
    ctx.sleep(seconds)


@MODULE.block("set", "Zapamiętaj", "Remembers a value: give save_as, later steps use it as {name}.",
              gives=Gives("wartosc", "any", "to, co wpiszesz albo wstawisz"),
              kind="logic", value=replace(text("Wartość"), takes="any"))
def set_value(ctx, value):
    return value


@MODULE.block("log", "Zapisz w dzienniku", "Writes a line to the macro's log. Useful to check the logic.",
              text=replace(text("Tekst"), takes="any"))
def log(ctx, text):
    return str(text)
