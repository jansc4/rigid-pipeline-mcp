# rigid-pipeline-mcp

MCP server z klockami wielokrotnego użytku dla agentów — zamiast pisać
jednorazowy skrypt "żeby zobaczyć co jest w folderze", agent woła narzędzie
stąd i dostaje ustandaryzowany JSON.

## Narzędzia (v0.1 — MVP)

| Narzędzie | Co robi | Źródło logiki |
|---|---|---|
| `get_metadata` | epub (DC/calibre) / audio+m4b (tagi) / PDF / DOCX → jeden JSON | `rigid-pipeline/pipeline/epub_metadata.py`, `mcp_cleaning_tool/server.py` |
| `file_hash` | pełny SHA1 zawartości pliku | `rigid-pipeline/pipeline/file_id.py` (verbatim) |
| `preview_file_op` | podgląd batcha delete/move, bez zmian na dysku | — |
| `execute_file_op` | wykonanie batcha, wymaga `confirm="WYKONAJ"`, zawsze loguje | `rigid-pipeline/experiments/cleanup_sidecars.py` (uogólnione) |
| `analyze_folder` | skład wg rozszerzeń + drzewo, pomija `.venv`/`node_modules`/itd. | `utils/analiza_folderu.py`, lista zależności z `utils/usun_zaleznosci.py` |
| `sql_query` | SELECT do SQLite, read-only guard | — |

## Uruchomienie

```bash
uv sync
uv run python server.py   # stdio MCP server
```

## Zasady

- Zwracany JSON, nie tekst do czytania przez człowieka (w odróżnieniu od
  `cleaning-tool-windows`, który formatuje ładny tekst z emoji).
- `execute_file_op` nigdy nie usuwa/przenosi bez `confirm` i zawsze pisze
  log — lekcja z `usun_trwale.py`, który nie logował nic.
- Zob. [[pipeline-blocks]] w Obsidianie — plan, uzasadnienie, lista
  kandydatów na kolejne klocki (Faza 2: agent dodaje własne).
