"""
modules/start.py — klocek „Start”: co poza oknem może uruchomić makro.

Nie ma funkcji: skrótu i folderu pilnuje engine/starts.py, a silnik oddaje tu
dane o tym, co uruchomiło makro.
"""

from dataclasses import replace

from engine.blocks import Gives, Module, choice, flag, folder, text

MODULE = Module("start", "Start")

MODULE.add("start", "Start", "What may start this macro besides the window: a keyboard shortcut and a new file in a folder. Always the first step, one per "
           "macro. Gives the new file as {start.path} and {start.how}: window, key, terminal or file; run by hand it gives the newest matching file. pattern: e.g. *.mp3, *.flac. several: each = one "
           "run per file, together = one run with {start.files}. It starts working only after the user turns it on in the macro window.",
           help="Mówi, co może uruchomić makro poza przyciskiem w oknie. Z terminala, przez „makro uruchom”, ruszy każde makro, także bez tego klocka.\n\n"
                "Skrót, na przykład ctrl+alt+m, działa w każdym programie. Z folderem makro rusza samo, gdy pojawi się w nim nowy plik i skończy się "
                "kopiować. Pliki, które już tam były, oraz puste i ukryte pomija. Ścieżkę nowego pliku wstawisz dalej jako {start.path}. Gdy uruchomisz "
                "takie makro z okna, dostanie najnowszy plik z folderu, więc łatwo je wypróbować. "
                "Kilka plików naraz czeka w kolejce. Gdy makro stanie na błędzie, kolejka czeka, aż je wznowisz. Nie zapisuj wyników do tego "
                "samego folderu, bo uruchomią makro jeszcze raz.\n\n"
                "Przykład: folder ~/Muzyka, pliki *.mp3, *.flac, a dalej „Komenda bash”: rsync -a {start.path} serwer:/muzyka/",
           kind="logic", gives=Gives("start", "record", "path: /home/…/Muzyka/nowa.mp3"),
           keys=text("Skrót klawiszowy, np. ctrl+alt+m", ""),
           folder=replace(folder("Folder, w którym pojawia się nowy plik", ""), type="folder"),
           pattern=text("Które pliki, np. *.mp3, *.flac", "*"),
           several=choice("Gdy pojawi się kilka plików", {"each": "osobne uruchomienie dla każdego", "together": "jedno uruchomienie ze wszystkimi"}, "each"),
           subfolders=flag("Także w podfolderach", True),
           hands=flag("Bez pytania oddaj mysz, klawiaturę i Chrome, gdy makro rusza spoza okna", False),
           outputs={"path": ("nowy plik", "file"), "name": "nazwa pliku", "files": ("wszystkie nowe pliki", "files"),
                    "how": "co uruchomiło makro"})


@MODULE.block("allow_ahead", "Zgody z góry", "Permissions the user gives before the macro starts, like -y, so it runs without stopping for a button. One per macro, outside of "
              "loops. Only the user turns it on, in the macro window, and any change you make turns it off.",
              help="Makro nie zatrzymuje się na pytaniach „Zezwolić?”. Działa jak „-y” w terminalu: uruchamiasz i zajmujesz się czymś innym.\n\n"
                   "Zaznacz, na co się zgadzasz, i włącz zgody przełącznikiem. Zgoda na mysz albo przeglądarkę obejmuje każde kliknięcie, także „Wyślij”, „Kup” czy "
                   "„Zaloguj”, bo makro nie rozpoznaje, co robi dany przycisk. Nadpisywanie, kosz, zmiany w bazie i komendy z wartością, która może zadziałać jak kod, "
                   "zaznaczasz osobno. Zgody obejmują też makra wstawione w to makro. Twoje zmiany ich nie wyłączają, a zmiana zrobiona przez model tak. Gdy model "
                   "uruchomi makro z własnymi parametrami, o pliki i bazę makro i tak zapyta. Klocki „Zapytaj” i „Komunikat” czekają na Ciebie jak zwykle.\n\n"
                   "Przykład: zostaw „Komendy bash”, włącz zgody, a makro z rsync ruszy od nowej piosenki bez pytania, także po zmianie komendy przez Ciebie.",
              kind="logic", pure=True,
              screen=flag("Mysz, klawiatura i zrzuty okien", True), browser=flag("Przeglądarka", True), clipboard=flag("Czytanie schowka", True),
              bash=flag("Komendy bash i uruchamianie programów", True), python=flag("Kod Pythona", True), files=flag("Przenoszenie i kopiowanie plików", True),
              overwrite=flag("Nadpisywanie plików (nie da się cofnąć)", False), delete=flag("Przenoszenie plików do kosza", False),
              rows=flag("Zmiany i usuwanie w bazie danych", False), values=flag("Komendy, w których wstawiona wartość może zadziałać jak kod", False))
def allow_ahead(ctx, **ticked):
    return None             # zgód pilnuje engine/ahead.py
