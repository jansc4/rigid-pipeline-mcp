# rigid-pipeline-mcp

**[English](#english) | [Polski](#polski)**

---

## English

A local MCP server exposing reusable, single-item "blocks" for file
operations, document metadata, folder analysis, local-LLM queries, and
SQLite CRUD — callable individually as normal MCP tools, or composed
into one call via `run_pipeline`.

### Architecture

`gateway.py` mounts eight independent `FastMCP` sub-servers into one process:

| Sub-server | Tools | Namespace |
|---|---|---|
| file-ops | find/read/write/hash files, preview/execute delete & move | `files_*` |
| metadata | epub / audio+m4b / PDF / DOCX metadata | `meta_*` |
| analysis | folder extension breakdown + tree | `fs_*` |
| llm | local-model queries via LM Studio (OpenAI-compatible) | `llm_*` |
| sql | SQLite schema/query/execute | `db_*` |
| screen | screenshots, image anchors, mouse/keyboard macros for desktop apps | `screen_*` |
| macros | build, run and fix saved macros in the shared engine (see below) | `macro_*` |
| orchestrator | `run_pipeline` — compose any of the above; runs persist: check, stop, edit one step, resume | `run_*` |

### Running it

```bash
uv sync
uv run fastmcp dev inspector gateway.py   # interactive testing
uv run pytest                             # automated tests
```

Point any MCP client at `gateway.py` over stdio for real use.

### Composing pipelines

A single `run_pipeline` call can chain steps, pass results between
them, and map a block over a list:

```json
[
  {"block": "find_files", "args": {"folder": "/path", "pattern": "*.epub"}, "save_as": "found"},
  {"block": "file_hash", "for_each": "@found.paths", "item_arg": "path"}
]
```

See `.claude/skills/rigid-pipeline/SKILL.md` for the full tool catalog
and pipeline mechanics (`save_as`/`for_each`/`item_arg`/`@refs`).

### Persistent runs

A run keeps its state in `~/.local/state/rigid-pipeline-mcp/runs`
(for 14 days; it includes step results). A failed step stops the run;
`run_edit` fixes that step and `run_resume` continues without repeating
finished work. A `checkpoint` step pauses with a question to the model.

### Screen macros

For repetitive work in apps without an API: the model plans once, then
`screen_run_macro` replays the steps on its own and returns to the model
only at checkpoints. Clicks go where a small image fragment (an anchor)
is found, not to fixed coordinates; if it is missing or ambiguous, the
macro stops.

Requires KDE Plasma on Wayland (`spectacle`, `wl-clipboard`,
`xdg-desktop-portal-kde`), display scale 100%. The first run shows a
system permission dialog.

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
- Every block shows what it takes and gives; results that don't fit are pointed out before the run.
- The `bash` block needs permission for its exact command. The permission stays with the macro until the command changes; when a value could act as code (e.g. in `awk` or `bash -c`), it asks again for every new value.
- Deleted and replaced files go to the system trash (except when `write_file` overwrites). Every change is logged in `~/.local/share/rigid-pipeline-mcp/journal.jsonl`.
- Macros are JSON files in `~/.local/share/rigid-pipeline-mcp/macros`; deleted ones go to `trash/` next to it.
- The engine listens on 127.0.0.1 only and requires a token kept in `engine.json` (readable by you only).

**Adding blocks:** put a file with a `MODULE` in `modules/`; see the
docstring of `engine/blocks.py`. So far there are `screen` (windows, clicks, clipboard, waiting; KDE Wayland only), `system` (computer data, a bash command), `db` (SQLite tables), `llm` (one question to a local model: llama.cpp, LM Studio or Ollama, found by itself or set in the window), `logic` and `files` (find, read, write, hash, move, copy, delete, folder summary, metadata). The older
tools (`files_*`, `screen_*` and so on) are separate and will be moved
into modules one at a time. After changing `engine/web/window.js`, run
`uv run python dsh-plugin/build.py`.

### Safety

Anything that writes or deletes (`write_file`, `execute_op`,
`db_execute`) requires `confirm="EXECUTE"` and logs what it did.
Nothing runs destructively by default.

### Status

Personal project, evolving. No license file yet — ask before reusing
outside personal/reference purposes.

---

## Polski

Lokalny serwer MCP z wielokrotnego użytku "klockami" do operacji na
plikach, metadanych dokumentów, analizy folderów, zapytań do lokalnego
modelu i CRUD na SQLite — wołanymi pojedynczo jako zwykłe narzędzia
MCP, albo składanymi w jedno wywołanie przez `run_pipeline`.

### Architektura

`gateway.py` montuje osiem niezależnych sub-serwerów `FastMCP` w jednym
procesie:

| Sub-serwer | Narzędzia | Namespace |
|---|---|---|
| file-ops | find/read/write/hash plików, preview/execute delete i move | `files_*` |
| metadata | metadane epub / audio+m4b / PDF / DOCX | `meta_*` |
| analysis | skład folderu wg rozszerzeń + drzewo | `fs_*` |
| llm | zapytania do lokalnego modelu przez LM Studio (OpenAI-compatible) | `llm_*` |
| sql | schema/query/execute na SQLite | `db_*` |
| screen | zrzuty ekranu, kotwice obrazowe, makra myszy i klawiatury dla aplikacji okienkowych | `screen_*` |
| macros | budowanie, uruchamianie i poprawianie makr we wspólnym silniku (niżej) | `macro_*` |
| orchestrator | `run_pipeline` — składa dowolne z powyższych; uruchomienia są trwałe: stan, stop, poprawka jednego kroku, wznowienie | `run_*` |

### Uruchomienie

```bash
uv sync
uv run fastmcp dev inspector gateway.py   # test interaktywny
uv run pytest                             # testy automatyczne
```

Podłącz dowolnego klienta MCP do `gateway.py` przez stdio do realnego użytku.

### Składanie pipeline'ów

Jedno wywołanie `run_pipeline` może połączyć kroki, przekazać wyniki
między nimi, i zmapować klocek po liście:

```json
[
  {"block": "find_files", "args": {"folder": "/sciezka", "pattern": "*.epub"}, "save_as": "found"},
  {"block": "file_hash", "for_each": "@found.paths", "item_arg": "path"}
]
```

Pełny katalog narzędzi i mechanika pipeline'u (`save_as`/`for_each`/
`item_arg`/`@refs`) — w `.claude/skills/rigid-pipeline/SKILL.md`.

### Trwałe uruchomienia

Uruchomienie trzyma stan w `~/.local/state/rigid-pipeline-mcp/runs`
(przez 14 dni, razem z wynikami kroków). Błąd kroku zatrzymuje całość;
`run_edit` poprawia ten krok, a `run_resume` rusza dalej bez powtarzania
zrobionej pracy. Krok `checkpoint` robi pauzę z pytaniem do modelu.

### Makra ekranowe

Do powtarzalnej pracy w aplikacjach bez API: model planuje raz, potem
`screen_run_macro` sam odtwarza kroki i wraca do modelu tylko w punktach
kontrolnych. Klika tam, gdzie znajdzie mały wycinek obrazu (kotwicę), a
nie w stałe współrzędne; gdy kotwicy brak albo jest niejednoznaczna,
makro się zatrzymuje.

Wymaga KDE Plasma na Waylandzie (`spectacle`, `wl-clipboard`,
`xdg-desktop-portal-kde`) i skali ekranu 100%. Przy pierwszym
uruchomieniu system pyta o zgodę.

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
- **Nagrywaj na podglądzie**: wybierasz okno i klikasz na jego obrazie, a każdy klik dzieje się naprawdę i staje się klockiem. Makro raz na uruchomienie pyta o zgodę na mysz. Gdy nie widzi elementu, pyta lokalny model, a jeśli ten nie jest pewny, Ciebie.
- Każdy klocek pokazuje, co dostaje i co daje, a niepasujące wyniki widać przed startem.
- Klocek `bash` wymaga zgody na dokładną treść komendy. Zgoda zostaje przy makrze, dopóki komenda się nie zmieni; gdy wartość może zadziałać jak kod (np. w `awk` albo `bash -c`), pyta przy każdej nowej wartości.
- Usunięte i zastąpione pliki trafiają do kosza systemowego (oprócz nadpisania przez `write_file`). Każda zmiana jest zapisana w `~/.local/share/rigid-pipeline-mcp/journal.jsonl`.
- Makra to pliki JSON w `~/.local/share/rigid-pipeline-mcp/macros`, a usunięte trafiają do `trash/` obok.
- Silnik słucha tylko na 127.0.0.1 i wymaga tokenu z `engine.json` (czytasz go tylko Ty).

**Nowe klocki:** dodaj do `modules/` plik z obiektem `MODULE`, przykład
jest na początku `engine/blocks.py`. Na razie są `screen` (okna, klikanie, schowek, czekanie; tylko KDE na Waylandzie), `system` (dane komputera, komenda bash), `db` (tabele SQLite), `llm` (jedno pytanie do lokalnego modelu: llama.cpp, LM Studio albo Ollama, znajdowany sam albo ustawiony w oknie), `logic` i `files` (szukanie, czytanie, zapis, suma kontrolna, przenoszenie, kopiowanie, usuwanie, przegląd folderu, dane pliku).
Starsze narzędzia (`files_*`, `screen_*` i inne) działają osobno i będą
przenoszone do modułów po jednym. Po zmianie `engine/web/window.js`
uruchom `uv run python dsh-plugin/build.py`.

### Bezpieczeństwo

Wszystko co zapisuje albo usuwa (`write_file`, `execute_op`,
`db_execute`) wymaga `confirm="EXECUTE"` i loguje co zrobiło. Nic nie
działa destrukcyjnie domyślnie.

### Status

Projekt osobisty, w rozwoju. Brak jeszcze pliku licencji — zapytaj
przed użyciem poza celami osobistymi/referencyjnymi.

### Historia

Powstało jako port istniejących skryptów (`rigid-pipeline/pipeline/`,
`mcp_cleaning_tool`) na architekturę MCP — logika ekstrakcji metadanych,
hashowania i czyszczenia sidecarów pochodzi stamtąd 1:1, zmieniła się
tylko warstwa podłączenia.
