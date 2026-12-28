"""
modules/graph.py — klocki, które mają sens tylko w grafie (engine/graph.py).

Wejście, Pamięć, Zmień pamięć, Wynik, Wybierz drogę, Zapytaj z przyciskami, Naraz i Makro nie mają
funkcji, bo wykonuje je silnik. Klocki pure tylko liczą: nie mają kolejności, a silnik
pyta je o wynik wtedy, gdy ktoś go potrzebuje.
"""

from dataclasses import replace

from engine.blocks import Field, Gives, Module, choice, items, long_text, number, text
from engine.core import compare
from engine.macros import MacroError
from modules.logic import CONDITIONS

MODULE = Module("graph", "Dane i drogi")
ANY = lambda f: replace(f, takes="any")  # noqa: E731

MODULE.add("input", "Wejście", "Where the graph starts; gives the macro's parameters.",
           help="Tu zaczyna się makro. Każdy parametr makra ma tu własną kropkę, z której weźmiesz jego wartość.\n\n"
                "W makrze jest jedno „Wejście”. Parametry dodajesz w panelu po prawej, a gdy makro stanie się klockiem w "
                "innym makrze, będą jego wejściami. Parametr z listą do wyboru pokaże się jako lista rozwijana.\n\n"
                "Przykład: parametr komenda z listą otwórz, zapisz, zamknij.",
           kind="logic", graph_only=True, exits={"start": "start"})
MODULE.add("memory", "Pamięć", "Shows the variables of the macro. A line into it saves, a line out of it reads. show: names to show, empty for all. "
           "Every memory block shows the same bank.",
           help="Bank zmiennych makra. Pokazuje ich wartości na żywo, a po kliknięciu zmiennej także historię zmian.\n\n"
                "Linia do zmiennej zapisuje, a linia od zmiennej czyta. Z każdego miejsca możesz też użyć zmiennej po nazwie: "
                "{nazwa}. Kilka klocków „Pamięć” to okna na ten sam bank, więc w każdym możesz pokazać inne zmienne.\n\n"
                "Przykład: lista z trybem „dopisz” zbiera wyniki z kolejnych obrotów pętli.",
           kind="logic", graph_only=True, show=items("Które zmienne (puste = wszystkie)", optional=True))
MODULE.add("change", "Zmień pamięć", "Changes a variable exactly here. how: set, add (a number), append (to a list) or clear. "
           "Each row changes one more variable: {name, how, value}.",
           help="Zmienia zmienną dokładnie w tym miejscu makra: ustawia ją, dodaje liczbę, dopisuje do listy albo czyści.\n\n"
                "Zwykły wynik klocka możesz zapisać samą linią do „Pamięci”. Ten klocek jest do liczników i do zapisywania "
                "wyników obliczeń. Jeden klocek może zmienić kilka zmiennych naraz.\n\n"
                "Przykład: zmienna ile, „dodaj liczbę”, wartość 1.",
           kind="logic", graph_only=True, own_rows="changes",
           name=text("Zmienna"), how=choice("Co zrobić", {"set": "ustaw", "add": "dodaj liczbę", "append": "dopisz do listy", "clear": "wyczyść"}, "set"),
           value=replace(ANY(text("Wartość", "")), when={"how": ["set", "add", "append"]}))
MODULE.add("on_error", "Gdy błąd", "Goes on from here when a block fails and has no error line of its own. which=all catches every such block of this loop "
           "and the loops inside it; which=wired only the error lines drawn to it. Gives the message, the text, the block's name and number.",
           help="Makro przeskakuje tutaj, gdy któryś klocek się nie uda, i idzie dalej stąd zamiast się zatrzymać. Daje treść błędu "
                "i nazwę klocka.\n\n"
                "Wystarczy jeden na całe makro i nie trzeba do niego prowadzić linii: łapie błędy wszystkich klocków, które nie mają "
                "własnej linii z kropki „błąd”. Łapie też to, że nie widać elementu albo nie ma okna. Wstawiony do ramki pętli łapie "
                "błędy tylko w niej, a potem rusza następny obrót. Kolejny błąd, już po złapaniu pierwszego, zatrzymuje makro.\n\n"
                "Przykład: poprowadź „komunikat” do pola „Treść” w klocku „Powiadomienie”, a „dalej” do jego wejścia.",
           kind="logic", graph_only=True, gives=Gives("komunikat", "text", "Kliknij (klocek 5): Nie widzę tego elementu."),
           outputs={"text": ("sama treść", "text"), "block": ("nazwa klocka", "text"), "number": ("numer klocka", "number")},
           which=choice("Które błędy", {"all": "wszystkie bez własnej linii", "wired": "tylko z podłączonych linii"}, "all"))
MODULE.add("result", "Wynik", "Ends the macro and gives its results, one per row.",
           help="Kończy makro i oddaje jego wyniki, po jednym w wierszu.\n\n"
                "Gdy to makro jest klockiem w innym makrze, każdy wiersz staje się jego wyjściem. Wiersz, którego klocek nie "
                "pracował, będzie pusty.\n\n"
                "Przykład: wiersz plik z podłączoną ścieżką zapisanego pliku.",
           kind="logic", graph_only=True, own_rows="values")
MODULE.add("switch", "Wybierz drogę", "Goes out by the row equal to the value, or by other.",
           help="Porównuje wartość z wierszami i wychodzi tym, który jest jej równy. Gdy żaden nie pasuje, wychodzi przez "
                "„inne”.\n\n"
                "Użyj go zamiast kilku „Jeśli” pod rząd. Wielkość liter nie ma znaczenia.\n\n"
                "Przykład: podłącz parametr komenda i dodaj wiersze otwórz, zapisz, zamknij. Z każdego poprowadź osobną "
                "drogę.",
           kind="logic", graph_only=True, own_rows="cases", exits={"other": "inne"},
           value=ANY(text("Wartość")))
MODULE.add("ask_way", "Zapytaj z przyciskami", "Pauses with a question; each row is a button and a way out.",
           help="Zatrzymuje makro i zadaje Ci pytanie. Każdy wiersz to przycisk i osobne wyjście.\n\n"
                "Gdy potrzebujesz wpisanej odpowiedzi, a nie wyboru, użyj „Zapytaj”.\n\n"
                "Przykład: pytanie „Co z tym plikiem?”, przyciski zostaw i usuń.",
           kind="ask", graph_only=True, own_rows="cases",
           question=long_text("Pytanie"))
MODULE.add("together", "Naraz", "Every row is a way, and all ways work at the same time. Goes on by all when every way has ended. "
           "Ways that use the mouse take turns.",
           help="Każdy wiersz to droga, a wszystkie drogi pracują jednocześnie. Makro idzie dalej przez „wszystkie gotowe”, "
                "gdy skończą wszystkie.\n\n"
                "Drogi nie mogą spotkać się w jednym klocku, od tego jest „wszystkie gotowe”. Mysz jest jedna, więc drogi, "
                "które jej używają, czekają na swoją kolej.\n\n"
                "Przykład: jedna droga pyta lokalny model, a druga w tym czasie pobiera pliki.",
           kind="logic", graph_only=True, own_rows="cases", exits={"all": "wszystkie gotowe"})
MODULE.add("macro", "Makro", "Runs another macro as one block. values: its parameters; a line into a parameter works too. "
           "Gives what the macro's result block gives.",
           help="Uruchamia inne makro jako jeden klocek. Jego parametry to wejścia, a wiersze jego klocka „Wynik” to wyjścia.\n\n"
                "Zrób jedno makro na program, z parametrem komenda i listą do wyboru, a potem wstawiaj je wszędzie i wybieraj "
                "komendę. Pokażą się tylko pola potrzebne do tej komendy. Poprawka w środku działa od razu we wszystkich "
                "miejscach.\n\n"
                "Przykład: makro „Obsidian” z komendami otwórz notatkę i dopisz tekst.",
           kind="logic", graph_only=True,
           macro=Field("Które makro", "macro"), values=Field("Parametry", "values", {}, False))


@MODULE.block("compare", "Porównaj", "Gives yes or no.",
              help="Porównuje dwie wartości i daje tak albo nie jako daną, bez rozgałęzienia.\n\n"
                   "Klocki, które tylko liczą, nie mają linii kolejności: silnik pyta je o wynik wtedy, gdy jest potrzebny. "
                   "Do rozgałęzienia makra użyj „Jeśli”.\n\n"
                   "Przykład: sprawdź, czy {ile} jest większe niż 10, i zapisz odpowiedź do pliku.",
              kind="logic", graph_only=True, pure=True, gives=Gives("wynik", "yes_no", "yes"),
              left=ANY(text("Wartość")), **{"is": choice("Warunek", CONDITIONS, "equals")}, right=ANY(text("Porównaj z", "")))
def compare_values(ctx, left, right, **how):
    return "yes" if compare(left, how["is"], right) else "no"


@MODULE.block("calc", "Policz", "Counts with two numbers.",
              help="Liczy na dwóch liczbach: dodaje, odejmuje, mnoży, dzieli albo daje resztę z dzielenia.\n\n"
                   "Żeby zapisać wynik w Pamięci, podłącz go do klocka „Zmień pamięć”.\n\n"
                   "Przykład: numer obrotu − 1, gdy chcesz liczyć od zera.",
              kind="logic", graph_only=True, pure=True, gives=Gives("wynik", "number", "7"),
              a=number("A"), how=choice("Działanie", {"+": "+", "-": "−", "*": "×", "/": "÷", "%": "reszta"}, "+"), b=number("B"))
def calc(ctx, a, how, b):
    if how in "/%" and b == 0:
        raise MacroError("can't divide by zero")
    value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b}[how]()
    return int(value) if isinstance(value, float) and value.is_integer() else value


@MODULE.block("preview", "Podgląd", "Shows a value on the block while the macro works: text, a number, a list or a picture (a path to a picture file). In a loop it keeps "
              "the values of the last rounds. Only the user sees it, in the macro window; it changes nothing.",
              help="Pokazuje na sobie to, co do niego doprowadzisz: tekst, liczbę, listę albo obraz. Niczego nie zmienia, służy do sprawdzania i pilnowania makra.\n\n"
                   "Wystarczy jedna linia z wartością, nie trzeba go wpinać w „dalej”. Może stać także poza pętlą, z której bierze wartość. W pętli pamięta "
                   "poprzednie wartości z numerem obrotu. Obraz pokaże, gdy dostanie ścieżkę do pliku z obrazem. Podgląd jest tylko w pamięci silnika, nie "
                   "zapisuje się na dysku, a hasło pokazuje jako kropki.\n\n"
                   "Przykład: doprowadź „ścieżka” z klocka „Pobierz obraz ze strony”, a zobaczysz każde pobrane zdjęcie.",
              kind="logic", graph_only=True, pure=True, value=ANY(long_text("Wartość", optional=True)))
def preview(ctx, value):
    return value


@MODULE.block("compose", "Tekst", "Puts a text together. Each {name} that is not in memory gets its own input.",
              help="Składa tekst z kawałków. Wpisz {nazwa}, a klocek dostanie kropkę o tej nazwie, chyba że taka zmienna już "
                   "jest w Pamięci.\n\n"
                   "Zwykły nawias klamrowy zapisz podwójnie: {{.\n\n"
                   "Przykład: {autor} - {tytul}.epub.",
              kind="logic", graph_only=True, pure=True,
              gives=Gives("tekst", "text", "Rozdział 3"), content=long_text("Tekst"))
def compose(ctx, content):
    return str(content)


@MODULE.block("from_list", "Z listy", "One item of a list and how many there are. which: 1 is the first, -1 the last.",
              help="Bierze z listy jedną pozycję i podaje, ile ich jest.\n\n"
                   "1 to pierwsza, −1 ostatnia. Gdy takiej nie ma, „element” jest pusty. Do pracy z każdą po kolei służy "
                   "ramka „Dla każdego”.\n\n"
                   "Przykład: ostatni plik z listy „Znajdź pliki”.",
              kind="logic", graph_only=True, pure=True,
              gives=Gives("element", "record", "item, count"), outputs={"item": ("element", "any"), "count": ("ile", "number")},
              list=items("Lista"), which=number("Który (−1 = ostatni)", 1))
def from_list(ctx, list, which):
    at = which - 1 if which > 0 else which
    return {"item": list[at] if -len(list) <= at < len(list) else "", "count": len(list)}
