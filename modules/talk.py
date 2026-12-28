"""
modules/talk.py — rozmowa makra z człowiekiem: powiadomienie, komunikat i pytanie.

Komunikat i pytanie nie mają funkcji: zatrzymują makro, więc wykonuje je silnik
(engine/core.py). Odpowiedzieć można w oknie makr albo w powiadomieniu, a przy kilku polach w okienku z _form.py.
"""

from dataclasses import replace

from engine.blocks import Gives, Module, choice, flag, items, long_text, text
from modules import _popup as popup

MODULE = Module("talk", "Rozmowa z Tobą")
ANSWERS = {"text": "tekst", "number": "liczba", "yes_no": "tak albo nie", "one_of": "jedna z listy", "path": "ścieżka pliku albo folderu",
           "password": "hasło (kropki)"}
POPUP = "Pokaż też jako powiadomienie na pulpicie"
ALLOWS = "Moja odpowiedź to też zgoda na mysz i klawiaturę w tym uruchomieniu"


@MODULE.block("notify", "Powiadomienie", "Shows a desktop notification and goes on at once. For a text that waits for the user use message. "
              "stay=true: it stays until the user closes it.", kind="ask",
              title=text("Tytuł", "Makro"), text=long_text("Treść", optional=True),
              stay=flag("Zostaw na ekranie, dopóki go nie zamknę", False),
              help="Pokazuje powiadomienie na pulpicie i od razu idzie dalej.\n\n"
                   "Dobre na koniec długiego makra albo gdy coś poszło inaczej. Jeśli makro ma poczekać, aż przeczytasz, użyj klocka „Komunikat”.\n\n"
                   "Przykład: po wygenerowaniu audio pokaż „Rozdział {i} gotowy”.")
def notify(ctx, title, text, stay):
    try:
        popup.show(title or "Makro", text, stay)
    except Exception as e:
        raise ValueError(f"could not show the notification: {e or type(e).__name__}") from None


MODULE.add("message", "Komunikat", "Shows a text to the user and waits until they press the button. Gives nothing; for an answer use ask.",
           kind="ask", text=long_text("Treść"), button=text("Napis na przycisku", "OK"), popup=flag(POPUP, True), allows=flag(ALLOWS),
           help="Pokazuje tekst i czeka, aż naciśniesz przycisk. Dopiero potem makro idzie dalej.\n\n"
                "Użyj go, gdy masz coś zrobić sam w trakcie makra. Jeśli makro nie ma czekać, wystarczy „Powiadomienie”, a gdy potrzebna jest odpowiedź, „Zapytaj”.\n\n"
                "Przykład: „Zaloguj się w Operze i naciśnij OK”.")
MODULE.add("ask", "Zapytaj", "Pauses the macro with a question. who=user: the person answers. who=model: a note to "
           "yourself, you check something and answer. answer: text; number; yes_no gives yes or no, ready for an if block; one_of picks "
           "from options; path gives an existing file or folder; password is typed by the user only and later steps see dots: it can go only to paste or bash. "
           "allows=true: the user's own answer also lets this run use the mouse and keyboard. remember (graph only): name of a memory variable; when it already holds a fitting answer the question is skipped, else the answer is saved there. A line from the result to a variable kept for the session does the same; remember='-' asks every time. In a graph each row is one more question asked at the same time: {name, value: the question, answer: text, number, yes_no, path or password}, "
           "with its own dot result.name; the answer is then an object {name: answer}. A line may lead back to this block, e.g. from an error: it asks again. The answer is saved as {answer} (or under save_as).",
           gives=Gives("odpowiedz", "text", "tak"), kind="ask", own_rows="questions",
           question=text("Pytanie"), answer=choice("Rodzaj odpowiedzi", ANSWERS, "text"),
           options=items("Możliwe odpowiedzi, każda w osobnym wierszu", optional=True, when={"answer": ["one_of"]}),
           who=choice("Kto odpowiada", {"user": "Ja", "model": "Model"}, "user"), remember=replace(text("Zapamiętaj w zmiennej i nie pytaj, gdy już ją ma", ""), graph_only=True), popup=flag(POPUP, True), allows=flag(ALLOWS),
           help="Zatrzymuje makro i zadaje pytanie. Odpowiedzią może być tekst, liczba, tak albo nie, jedna pozycja z Twojej listy, "
                "ścieżka wybrana z dysku albo hasło. "
                "Odpowiadasz w oknie makr albo w powiadomieniu. Przy haśle, ścieżce i kilku pytaniach przycisk „Odpowiedz” w powiadomieniu otwiera małe okienko z polami.\n\n"
                "Użyj go, gdy decyzja albo wartość zależy od Ciebie i zmienia się przy każdym uruchomieniu. W grafie „tak albo nie” ma wyjścia „tak” i „nie”, "
                "a lista ma osobne wyjście dla każdej pozycji. Możesz dodać kilka pytań naraz, każde ma własną kropkę z odpowiedzią. Do „Zapytaj” wolno też wrócić linią, np. z „błąd”: wtedy pyta od nowa, nawet gdy zna poprzednią odpowiedź. Hasło widać tylko jako kropki, nie zapisuje się na dysku i przyjmą je tylko klocki „Wklej tekst” "
                "i „Komenda bash”. W grafie wystarczy linia z „wynik” do zmiennej „do wyłączenia silnika” w Pamięci: gdy zmienna ma już wartość, makro nie pyta. Gdy zaznaczysz zgodę na mysz, makro nie zapyta o nią drugi raz.\n\n"
                "Przykład: zapytaj „Ile rozdziałów pobrać?” z odpowiedzią „liczba” i wstaw wynik do klocka „Powtórz”.")
