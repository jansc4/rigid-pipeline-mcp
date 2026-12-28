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
