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
           help="Ramka, która powtarza klocki w środku podaną liczbę razy.\n\n"
                "Od kropki „obrót” poprowadź linię do pierwszego klocka. Linia do „następny” zaczyna kolejny obrót, a do "
                "„przerwij” kończy pętlę wcześniej. Potem makro idzie przez „koniec” albo „przerwano”. Wartości wynosi się z "
                "pętli przez Pamięć.\n\n"
                "Przykład: 10 razy zapisz zdjęcie i przejdź do następnej karty.",
           kind="logic", branches=("steps",), exits=LOOP_EXITS, times=number("Ile razy", 2))
MODULE.add("each", "Dla każdego", "Runs the steps inside it once per item of a list. {item} is the current item, "
           "{i} its number. list: a JSON list, text with one item per line, or a saved list such as {files}.",
           help="Ramka, która wykonuje klocki w środku raz dla każdej pozycji z listy.\n\n"
                "Kropka „element” to bieżąca pozycja, a „numer” to jej numer od 1. W treści pól możesz też wpisać {item} oraz "
                "{i}. Linia do „przerwij” kończy pętlę wcześniej i makro idzie przez „przerwano”.\n\n"
                "Przykład: lista z „Znajdź pliki”, a w środku „Dane pliku”.",
           kind="logic", branches=("steps",), exits=LOOP_EXITS, list=items("Lista"))
MODULE.add("if", "Jeśli", "Runs the steps inside it only when the condition is true, otherwise the steps in "
           "its else branch. right is not used with empty and not_empty.",
           help="Sprawdza warunek i wychodzi przez „tak” albo „nie”.\n\n"
                "Gdy możliwych odpowiedzi jest więcej, wygodniejsze jest „Wybierz drogę”. Wyjście bez linii kończy obrót "
                "pętli, a poza pętlą całe makro.\n\n"
                "Przykład: {ile} większe niż 5.",
           kind="logic", branches=("steps", "else"), exits={"yes": "tak", "no": "nie"}, left=replace(text("Wartość"), takes="any"),
           **{"is": choice("Warunek", CONDITIONS, "equals")}, right=replace(text("Porównaj z", ""), takes="any"))
MODULE.add("break", "Przerwij pętlę", "Leaves the nearest repeat or each. Put it inside an if.",
           help="Kończy najbliższą pętlę przed czasem.\n\n"
                "Wstaw go do „Jeśli” w środku pętli. W grafie zamiast niego prowadzi się linię do kropki „przerwij” na ramce.\n\n"
                "Przykład: przerwij, gdy autor zdjęcia jest inny niż na początku.",
           kind="logic")
MODULE.add("ask", "Zapytaj", "Pauses the macro with a question. who=user: the person answers. who=model: a note to "
           "yourself, you check something and answer. The answer is saved as {answer} (or under save_as).",
           help="Zatrzymuje makro i zadaje pytanie Tobie albo modelowi. Odpowiedź jest wynikiem klocka.\n\n"
                "Gdy odpowiedzią jest wybór drogi, w grafie wygodniejsze jest „Zapytaj z przyciskami”.\n\n"
                "Przykład: „Do którego folderu zapisać?”.",
           gives=Gives("odpowiedz", "text", "tak"),
              kind="ask", question=text("Pytanie"), who=choice("Kto odpowiada", {"user": "Ja", "model": "Model"}, "user"))


MODULE.add("note", "Notatka do siebie", "A note you leave for yourself. When the macro gets here it pauses and gives you the "
           "note back with the goal (the macro's desc), the progress and a picture of the window, so you can check that all "
           "is well. every: in a loop, only each N-th round. Your answer is saved as {answer} (or under save_as).",
           help="Notatka modelu do samego siebie. Makro staje, a model dostaje ją z powrotem razem z celem, postępem i "
                "obrazem okna, żeby sprawdzić, czy wszystko idzie dobrze.\n\n"
                "W pętli może wracać tylko co któryś obrót. Potrzebuje modelu, który prowadzi makro, bez niego odpowiesz sam.\n\n"
                "Przykład: co 10 zdjęć „Sprawdź, czy zapisują się właściwe pliki”.",
           gives=Gives("odpowiedz", "text", "wszystko się zgadza", auto=False),
              kind="ask", note=long_text("O czym model ma sobie przypomnieć"), every=number("W pętli co ile powtórzeń", 1))


@MODULE.block("wait", "Czekaj", "Waits the given number of seconds.",
              help="Czeka podaną liczbę sekund.\n\n"
                   "Zwykle lepiej czekać na coś konkretnego: „Czekaj na element” albo „Czekaj na stronie”, bo wtedy makro "
                   "rusza od razu, gdy to się stanie.\n\n"
                   "Przykład: 2 sekundy na animację okna.",
              kind="wait", seconds=number("Sekundy", 1))
def wait(ctx, seconds):
    ctx.sleep(seconds)


@MODULE.block("set", "Zapamiętaj", "Remembers a value: give save_as, later steps use it as {name}.",
              help="Zapamiętuje wartość pod nazwą, której użyją dalsze klocki.\n\n"
                   "W grafie zmienne trzyma „Pamięć”, a zmienia je „Zmień pamięć”.\n\n"
                   "Przykład: zapamiętaj ~/Książki jako folder i używaj {folder}.",
              gives=Gives("wartosc", "any", "to, co wpiszesz albo wstawisz"),
              kind="logic", value=replace(text("Wartość"), takes="any"))
def set_value(ctx, value):
    return value


@MODULE.block("log", "Zapisz w dzienniku", "Writes a line to the macro's log. Useful to check the logic.",
              help="Dopisuje wiersz do dziennika makra, który widać w oknie.\n\n"
                   "Najprostszy sposób, żeby sprawdzić, którędy poszło makro i co miało w zmiennych.\n\n"
                   "Przykład: obrót {i}: {item}.",
              text=replace(text("Tekst"), takes="any"))
def log(ctx, text):
    return str(text)
