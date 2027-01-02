# rigid-pipeline-mcp

**[English](#english) | [Polski](#polski)**

---

## English

A local MCP server for repetitive work: files and documents, a local
model, SQLite, bash commands and clicking in desktop apps. You and the
model build **macros**, lists of blocks that you both see and edit in one
window. A saved macro then runs without the model.

### Architecture

| Part | What it does |
|---|---|
| `gateway.py` | the MCP server; gives the model only the `macro_*` tools |
| `engine/` | a separate process with the library, the runs and the window |
| `modules/` | the blocks, one file per category |
| `dsh-plugin/` | the same window as a tab in DeepSeek Harness |

### Running it

```bash
uv sync
uv run fastmcp dev inspector gateway.py   # interactive testing
uv run pytest                             # automated tests
```

Point any MCP client at `gateway.py` over stdio for real use. How the
model should use the tools, with examples, is in
`.claude/skills/macros/SKILL.md`. The older tools (`files_*`, `screen_*`,
`run_pipeline` and so on) are gone; their code is in the git history
before this change.

The screen blocks need KDE Plasma on Wayland (`spectacle`,
`wl-clipboard`, `xdg-desktop-portal-kde`) and display scale 100%. The
first run shows a system permission dialog.

### Macro window

Macros are lists of blocks (loops, `if`, questions) that you and the
model edit together. They live in a separate engine process, so the
window, the harness plugin and every MCP client see the same macro and
the same run. The engine starts by itself on first use.

```bash
uv run python -m engine         # open the window in a browser
uv run python -m engine stop    # stop the engine
dsh plugin --profile web add "$PWD/dsh-plugin"   # tab in DeepSeek Harness (restart it afterwards)
```

- Steps can be changed while a macro runs; only the working step is locked.
- A failed step stops the macro. Fix that step and continue; finished steps are not repeated.
- Later steps use results as `{name}`: parameters, `save_as` names, `{i}` and `{item}` in loops, `{answer}`.
- Moving, deleting and overwriting files need your permission in the window; the model cannot give it. You see the whole list with sizes and allow it once.
- Deleting rows and changes made with the `sql` block also need permission, and a copy of the database is made first (the last 10 are kept in `backups/`).
- **Record on a preview**: pick a window, click on its picture, and each click really happens and becomes a block. A macro asks once per run before it takes the mouse. When it can't find an element, it asks the local model, and if that isn't sure, you.
- **Select and drag blocks**: tick several (Shift takes everything in between), drag them together or put them inside a loop or a condition, for example after a recording without a loop.
- **Record in the app**: point the mouse at an element and press F8 (click), F9 (copy), F10 (wait for it), F7 (right click), F5 or F6 (left or right click at this place in the window, whatever is there). A green frame shows the element that will be saved, a bar on the screen shows the last step and the keys, and F11 takes the last step back. The app keeps the focus, so browser extension popups stay open (KDE).
- **Browser extension** (`browser-extension/`): in Opera and other Chromium browsers recording saves the page element (HTML/CSS) instead of its picture, and the `browser` blocks also work in your own browser. A blue frame means a page element: F8 clicks it without the mouse, F9 takes its text or picture, F10 waits for it. Load it in Opera: `opera:extensions`, Developer mode, Load unpacked, the `browser-extension` folder. It talks only to the engine on this computer and does what the engine says on any page, so the browser permission applies. It clicks with a script, which a few pages may not accept; record those with F5.
- **Extension blocks**: the section "Wtyczka" holds 15 blocks that always work in your own browser, whatever else is open: tabs (also in the background), clicks, fields, keys, scrolling to the very bottom, text, links and pictures, "is it on the page?". `Wskaż na stronie` lets you click the element on the page instead of typing its selector; the click does nothing on the page. If the extension runs in two browsers, the one that connected last is used.
- **Two windows of one app**: the macro asks at the start, before it moves the mouse, and remembers the answer. In the `window` block you can choose the most recently used one or the one on a chosen monitor instead.
- **Pattern and Recognize**: `pattern` remembers how a framed text looks (an author's name), `recognize` answers yes, no or not_visible. With `if` and `break` a loop over tabs ends when the author changes. `Try on the window` shows the match in percent and a green frame around the place it found; the level is a setting. It compares pictures, so `l` and `I` may look the same in some fonts.
- **Starting from outside the window**: the `start` block holds a keyboard shortcut (KDE) and a folder in which a new, fully copied file starts the macro; the file is `{start.path}`. Files wait in a queue, and an error holds the queue until you continue. You turn it on; when the model changes the block, it turns off. With `Bez pytania oddaj mysz…` a file start that uses the mouse first shows a 10 s countdown. The window lists all such macros with a switch, and can start the engine at login.
- **Terminal**: `ln -s "$PWD/makro" ~/.local/bin/makro`, then `makro uruchom NAME param=value --plik FILE`; `makro pomoc` lists the rest. Exit code 0 means done.
- **Esc stops a macro** that holds the mouse, also when another window is active (KDE). Esc sent by the macro itself goes to the app. When the macro does not use the mouse, Esc works in the macro window.
- Every block shows what it takes and gives; results that don't fit are pointed out before the run.
- The `bash` block needs permission for its exact command. The permission stays with the macro until the command changes; when a value could act as code (e.g. in `awk` or `bash -c`), it asks again for every new value.
- Deleted and replaced files go to the system trash (except when `write_file` overwrites). Every change is logged in `~/.local/share/rigid-pipeline-mcp/journal.jsonl`.
- **Graph macros**: "Nowy graf" in the library, or "Otwórz jako graf" in a list macro, which makes a copy and leaves the list as it was. Drag from dot to dot: thick lines are order, thin ones are data, and a line dropped on empty space offers the blocks that fit. The red "błąd" dot leads a failed block elsewhere instead of stopping. The "Gdy błąd" block catches the errors of every block without its own error line and gives the message and the name of the block. "Zwiń w grupę" hides a chain under one header, for reading only; "Zrób z nich osobne makro" turns the selected blocks into a macro of its own. A parameter can be a list of choices and other parameters can be needed only for some of them, so one macro can hold the commands of one program. The editor is `engine/web/graph.js`. A block declares only its config (`exits`, `gives`, fields), and `engine/ports.py` turns it into dots. The `together` block runs its ways at the same time, and the `macro` block runs another macro as one block.
- **Password and path once per session**: draw a line from "Zapytaj" to a memory variable kept "do wyłączenia silnika" (or pick it in the block), and the macro asks only while it is empty. A variable kept "do wyłączenia silnika" never reaches the disk and survives the engine moving to newer code. The button "Wyczyść teraz" or the block "Zmień pamięć" clears it.
- **Back to the question after an error**: a line may lead back to "Zapytaj" (no other free circles). It then asks again, even when it knows the answer, and shows the error. One "Zapytaj" can hold several questions, one "Zmień pamięć" several variables, and a line dropped on "nowa zmienna" in "Pamięć" makes a variable. Behind the "błąd" dot of a bash command its output and exit code are available.
- **Mouse queue**: a macro (or a parallel way) that needs the mouse while another one has it waits for its turn. It gets the mouse until it ends or pauses; macros without the mouse don't wait.
- Macros are JSON files in `~/.local/share/rigid-pipeline-mcp/macros`; deleted ones go to `trash/` next to it.
- The engine listens on 127.0.0.1 only and requires a token kept in `engine.json` (readable by you only).

**Adding blocks:** put a file with a `MODULE` in `modules/`; see the
docstring of `engine/blocks.py`. So far there are `screen` (windows, clicks, clipboard, waiting; KDE Wayland only), `browser` (web pages in the user's browser with the extension, or in Chrome with its debugging port, 9222 by default or `DSH_CHROME_PORT`, without the mouse), `my_browser` (the same and more, always through the extension), `system` (computer data, a bash command), `db` (SQLite tables), `llm` (one question to a local model: llama.cpp, LM Studio or Ollama, found by itself or set in the window), `logic` and `files` (find, read, write, hash, move, copy, delete, folder summary, metadata). After changing `engine/web/window.js`, run
`uv run python dsh-plugin/build.py`; after changing `modules/_page.js`, `modules/_text.js` or the extension, `uv run python browser-extension/build.py`.

### Safety

Moving, deleting and overwriting files, database changes, bash commands
and taking the mouse need your permission in the window. The model can't
give it.

### Status

Personal project, evolving. No license file yet — ask before reusing
outside personal/reference purposes.

---

## Polski

Lokalny serwer MCP do powtarzalnej pracy: pliki i dokumenty, lokalny
model, SQLite, komendy bash i klikanie w aplikacjach. Ty i model
budujecie **makra**, czyli listy klocków, które oboje widzicie i
zmieniacie w jednym oknie. Zapisane makro działa potem bez modelu.

### Architektura

| Część | Co robi |
|---|---|
| `gateway.py` | serwer MCP; daje modelowi tylko narzędzia `macro_*` |
| `engine/` | osobny proces z biblioteką, uruchomieniami i oknem |
| `modules/` | klocki, jeden plik na kategorię |
| `dsh-plugin/` | to samo okno jako zakładka w DeepSeek Harness |

### Uruchomienie

```bash
uv sync
uv run fastmcp dev inspector gateway.py   # test interaktywny
uv run pytest                             # testy automatyczne
```

Podłącz dowolnego klienta MCP do `gateway.py` przez stdio. Jak model ma
używać narzędzi, z przykładami, opisuje `.claude/skills/macros/SKILL.md`.
Starych narzędzi (`files_*`, `screen_*`, `run_pipeline` i innych) już nie
ma; ich kod został w historii gita sprzed tej zmiany.

Klocki ekranowe wymagają KDE Plasma na Waylandzie (`spectacle`,
`wl-clipboard`, `xdg-desktop-portal-kde`) i skali ekranu 100%. Przy
pierwszym uruchomieniu system pyta o zgodę.

### Okno makr

Makra to listy klocków (pętle, „jeśli”, pytania), które zmieniasz razem
z modelem. Działają w osobnym procesie silnika, więc okno, wtyczka do
harnessa i każdy klient MCP widzą to samo makro i to samo uruchomienie.
Silnik startuje sam przy pierwszym użyciu.

```bash
uv run python -m engine         # otwiera okno w przeglądarce
uv run python -m engine stop    # zatrzymuje silnik
dsh plugin --profile web add "$PWD/dsh-plugin"   # zakładka w DeepSeek Harness (potem uruchom go ponownie)
```

- Kroki można zmieniać, gdy makro działa; zablokowany jest tylko ten, który właśnie pracuje.
- Błąd zatrzymuje makro. Popraw ten krok i wznów, zrobione kroki się nie powtórzą.
- Dalsze kroki używają wyników jako `{nazwa}`: parametry, nazwy z `save_as`, w pętlach `{i}` i `{item}`, po pytaniu `{answer}`.
- Przenoszenie, usuwanie i nadpisywanie plików wymaga Twojej zgody w oknie; model nie może jej udzielić. Widzisz całą listę z rozmiarami i zatwierdzasz ją raz.
- Usuwanie wierszy i zmiany z klocka `sql` też wymagają zgody, a przed nimi powstaje kopia bazy (10 ostatnich w `backups/`).
- **Nagrywaj na podglądzie**: wybierasz okno i klikasz na jego obrazie, a każdy klik dzieje się naprawdę i staje się klockiem. Nagrywać można też w środku makra: „Dodaj następny” albo „Dodaj w środku”, a potem „Nagraj na podglądzie” lub „Nagraj w programie”. Makro raz na uruchomienie pyta o zgodę na mysz. Gdy nie widzi elementu, pyta lokalny model, a jeśli ten nie jest pewny, Ciebie.
- **Zaznaczaj i przeciągaj klocki**: zaznacz kilka (Shift bierze wszystko pomiędzy), przeciągnij je razem albo włóż do pętli lub warunku, na przykład po nagraniu bez pętli.
- **Nagrywaj w programie**: najedź myszą na element i naciśnij F8 (klik), F9 (kopiuj), F10 (czekaj na niego), F7 (prawy przycisk) albo F5 i F6 (lewy i prawy przycisk w tym miejscu okna, cokolwiek tam jest). Zielona ramka pokazuje element, który się zapisze, pasek na ekranie ostatni krok i klawisze, a F11 cofa ostatni krok. Program zachowuje fokus, więc okienka rozszerzeń przeglądarki się nie zamykają (KDE).
- **Wtyczka do przeglądarki** (`browser-extension/`): w Operze i innych przeglądarkach z Chromium nagrywanie zapisuje element strony (HTML/CSS), a nie jego obraz, a klocki `browser` działają też w Twojej przeglądarce. Niebieska ramka oznacza element strony: F8 klika go bez myszy, F9 pobiera tekst albo obraz, F10 czeka. Wczytanie w Operze: `opera:extensions`, „Tryb dewelopera”, „Wczytaj rozpakowane” i folder `browser-extension`. Wtyczka łączy się tylko z silnikiem na tym komputerze i wykonuje jego polecenia na każdej stronie, więc obowiązuje zgoda „przeglądarka”. Kliknięcia wysyła jako skrypt, dlatego nieliczne strony mogą ich nie przyjąć; wtedy nagraj zwykły klik klawiszem F5.
- **Klocki wtyczki**: część „Wtyczka” ma 15 klocków, które zawsze działają w Twojej przeglądarce, cokolwiek innego jest otwarte: karty (także w tle), klikanie, pola, klawisze, przewijanie na sam dół, tekst, linki i obrazy oraz „Czy jest na stronie?”. „Wskaż na stronie” pozwala kliknąć element na stronie zamiast wpisywać selektor, a ten klik nic na niej nie robi. Gdy wtyczka działa w dwóch przeglądarkach, liczy się ta, która połączyła się ostatnia.
- **Dwa okna tego samego programu**: makro pyta na starcie, zanim ruszy myszą, i zapamiętuje wybór. W klocku „Okno” możesz ustawić, że bierze ostatnio używane albo to na wybranym monitorze.
- **Wzorzec i Rozpoznaj**: „Wzorzec” zapamiętuje wygląd napisu zaznaczonego ramką (np. autora), a „Rozpoznaj” odpowiada yes, no albo not_visible. Razem z „Jeśli” i „Przerwij pętlę” kończy pętlę po kartach, gdy zmieni się autor. „Wypróbuj na oknie” pokazuje zgodność w procentach i zieloną ramkę w znalezionym miejscu, a próg można zmienić. Porównuje obraz, więc w części czcionek `l` i `I` są dla niego takie same.
- **Uruchamianie spoza okna**: klocek „Start” ma skrót klawiszowy (KDE) i folder, w którym nowy, w całości skopiowany plik uruchamia makro; plik to `{start.path}`. Pliki czekają w kolejce, a błąd wstrzymuje ją, dopóki nie wznowisz makra. Włączasz to Ty, a gdy model zmieni klocek, makro przestaje ruszać samo. Z zaznaczonym „Bez pytania oddaj mysz…” start od pliku najpierw pokazuje 10 s odliczania, jeśli makro używa myszy. Okno ma listę takich makr z włącznikami. Przełącznik „Włączaj silnik makr po zalogowaniu” jest pod nią, na liście makr.
- **Zgody z góry**: klocek, który działa jak „-y”. Zaznaczasz, na co się zgadzasz, i włączasz go w oknie, a makro nie staje na tych pytaniach. Nadpisywanie, kosz, baza i komendy z wartością jako kodem są domyślnie odznaczone. Zmiana zrobiona przez model wyłącza zgody, także w makrze wstawionym do środka (`engine/ahead.py`).
- **Terminal**: `ln -s "$PWD/makro" ~/.local/bin/makro`, potem `makro uruchom NAZWA parametr=wartość --plik PLIK`; resztę wypisze `makro pomoc`. Kod wyjścia 0 to skończone.
- **Esc zatrzymuje makro**, które trzyma mysz, także gdy aktywne jest inne okno (KDE). Esc wysłany przez samo makro trafia do aplikacji. Gdy makro nie używa myszy, Esc działa w oknie makr.
- Każdy klocek pokazuje, co dostaje i co daje, a niepasujące wyniki widać przed startem.
- Klocek `bash` wymaga zgody na dokładną treść komendy. Zgoda zostaje przy makrze, dopóki komenda się nie zmieni; gdy wartość może zadziałać jak kod (np. w `awk` albo `bash -c`), pyta przy każdej nowej wartości.
- Usunięte i zastąpione pliki trafiają do kosza systemowego (oprócz nadpisania przez `write_file`). Każda zmiana jest zapisana w `~/.local/share/rigid-pipeline-mcp/journal.jsonl`.
- **Makra jako graf**: „Nowy graf” w bibliotece albo „Otwórz jako graf” w zwykłym makrze, które robi kopię i zostawia listę bez zmian. Linie ciągnie się z kropki na kropkę: grube to kolejność, cienkie to dane, a linia upuszczona w pustym miejscu podsuwa pasujące klocki. Czerwona kropka „błąd” prowadzi dalej, gdy klocek się nie uda, zamiast zatrzymać makro. Klocek „Gdy błąd” łapie błędy wszystkich klocków bez własnej linii błędu i daje komunikat oraz nazwę klocka. „Zwiń w grupę” chowa łańcuch pod jednym nagłówkiem, tylko dla czytelności, a „Zrób z nich osobne makro” robi z zaznaczonych klocków osobne makro. Parametr może być listą do wyboru, a inne parametry mogą być potrzebne tylko przy niektórych pozycjach, więc jedno makro może trzymać komendy jednego programu. Edytor jest w `engine/web/graph.js`. Klocek deklaruje tylko config (`exits`, `gives`, pola), a kropki robi z niego `engine/ports.py`. Klocek „Naraz” prowadzi swoje drogi jednocześnie, a klocek „Makro” uruchamia inne makro jako jeden klocek.
- **Hasło i ścieżka raz na sesję**: poprowadź linię z „Zapytaj” do zmiennej „do wyłączenia silnika” w Pamięci (albo wskaż ją w klocku), a makro zapyta tylko wtedy, gdy jest pusta. Zmienna „do wyłączenia silnika” nigdy nie trafia na dysk i przetrwa przejście silnika na nowszy kod. Czyści ją przycisk „Wyczyść teraz” albo klocek „Zmień pamięć”.
- **Powrót do pytania po błędzie**: linia może wrócić do „Zapytaj” (innych pętli bez ramki nie ma). Makro pyta wtedy od nowa, nawet gdy zna odpowiedź, i pokazuje błąd. Jeden „Zapytaj” może mieć kilka pytań, jeden „Zmień pamięć” kilka zmiennych, a linia upuszczona na „nowa zmienna” w „Pamięci” tworzy zmienną. Za kropką „błąd” komendy bash są jej wynik i kod wyjścia.
- **Kolejka do myszy**: makro (albo droga klocka „Naraz”), które potrzebuje myszy zajętej przez inne, czeka na swoją kolej. Trzyma mysz do końca albo do przerwy; makra bez myszy nie czekają.
- Makra to pliki JSON w `~/.local/share/rigid-pipeline-mcp/macros`, a usunięte trafiają do `trash/` obok.
- Silnik słucha tylko na 127.0.0.1 i wymaga tokenu z `engine.json` (czytasz go tylko Ty).

**Nowe klocki:** dodaj do `modules/` plik z obiektem `MODULE`, przykład
jest na początku `engine/blocks.py`. Na razie są `screen` (okna, klikanie, schowek, czekanie; tylko KDE na Waylandzie), `browser` (strony w Twojej przeglądarce z wtyczką albo w Chrome z portem debugowania, domyślnie 9222 albo `DSH_CHROME_PORT`, bez myszy), `my_browser` (to samo i więcej, zawsze przez wtyczkę), `system` (dane komputera, komenda bash), `db` (tabele SQLite), `llm` (jedno pytanie do lokalnego modelu: llama.cpp, LM Studio albo Ollama, znajdowany sam albo ustawiony w oknie), `logic` i `files` (szukanie, czytanie, zapis, suma kontrolna, przenoszenie, kopiowanie, usuwanie, przegląd folderu, dane pliku).
Po zmianie `engine/web/window.js`
uruchom `uv run python dsh-plugin/build.py`.

### Bezpieczeństwo

Przenoszenie, usuwanie i nadpisywanie plików, zmiany w bazie, komendy
bash i przejęcie myszy wymagają Twojej zgody w oknie. Model nie może jej
udzielić.

### Status

Projekt osobisty, w rozwoju. Brak jeszcze pliku licencji — zapytaj
przed użyciem poza celami osobistymi/referencyjnymi.

### Historia

Powstało jako port istniejących skryptów (`rigid-pipeline/pipeline/`,
`mcp_cleaning_tool`) na architekturę MCP — logika ekstrakcji metadanych,
hashowania i czyszczenia sidecarów pochodzi stamtąd 1:1, zmieniła się
tylko warstwa podłączenia.
