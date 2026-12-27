---
name: rigid-pipeline-mcp
description: Use when a task involves finding, reading, hashing, or analyzing files, extracting document metadata (epub/audio/PDF/DOCX), quick local-LLM classification or one-line decisions, or CRUD on a SQLite database, and the rigid-pipeline-mcp tools (files_*, meta_*, fs_*, db_*, llm_*, run_pipeline) are connected. Explains what's available and how to compose steps in one run_pipeline call instead of many individual tool calls.
---

# rigid-pipeline-mcp — using the tools

Reusable single-item tools for file/metadata/SQL/local-LLM work. Call
them individually for a one-off action, or compose several into one
`run_pipeline` call when a task touches more than one item — that
avoids retyping every path/value between steps and keeps large file
contents out of your own context (see the read+summarize pattern
below).

## Available blocks

| Call individually as | Or by this name inside run_pipeline | Signature | Does |
|---|---|---|---|
| `files_find_files` | `find_files` | `folder, pattern="*", recursive=True` | List matching paths — the usual first step before `for_each` |
| `files_file_hash` | `file_hash` | `path` | SHA1 of one file |
| `meta_get_metadata` | `get_metadata` | `path` | epub/audio/PDF/DOCX metadata, flattened |
| `files_read_file` | `read_file` | `path, start_line=1, max_lines=None, max_chars=None` | Read (optionally windowed) text; `total_lines` tells you the file's size |
| `files_write_file` | `write_file` | `path, content, confirm, mode="overwrite"` | Write/append text — **needs `confirm="EXECUTE"`** |
| `files_preview_op` | `preview_op` | `action, src, dst=None` | Check existence/size before delete/move — read-only, use before `execute_op` |
| `files_execute_op` | `execute_op` | `action, src, confirm, log_path, dst=None` | Delete or move one file — **needs `confirm="EXECUTE"`** |
| `fs_analyze_folder` | `analyze_folder` | `path, max_depth=3, max_items=25, skip_dependency_dirs=True` | Extension breakdown + tree — orientation before deciding what to do |
| `llm_build_prompts` | `build_prompts` | `items, template` | Fill a template per list item — glue between a producer step and `ask_llm` |
| `llm_ask_llm` | `ask_llm` | `prompt, model=..., base_url=..., timeout=30` | One query to the local model — cheap classification/decisions |
| `db_schema` | `db_schema` | `db_path` | List tables/columns — orientation before writing SQL |
| `db_query` | `db_query` | `db_path, sql, params=None` | SELECT only |
| `db_execute` | `db_execute` | `db_path, sql, confirm, log_path, params=None` | Anything but SELECT; creates the db file if it doesn't exist yet — **needs `confirm="EXECUTE"`** |

## Composing steps in run_pipeline

Each step: `{"block": "<name from the table above>", "args": {...}, "save_as": "...", "for_each": "...", "item_arg": "..."}`.

- **`save_as: "name"`** remembers this step's output so later steps can
  read it back.
- **`"@name.field"`** anywhere in a later step's `args` reads it back
  (`"@name"` with no dot = the whole thing).
- Other text starting with `@` (`"@media print {"`, a decorator
  followed by code) is passed through as is. If a literal is shaped
  exactly like a reference (`"@home"`) or starts with a saved name,
  double the first `@`: `"@@home"`.
- **`for_each: "@name.field"`** runs the block once per item in that
  list instead of once. Pair it with either:
  - `item_arg: "argname"` — each item fills that one argument
    (use when items are scalars: paths, hashes, a single params blob).
  - no `item_arg`, when each item is already a dict — its keys spread
    directly as keyword arguments (use for blocks needing several
    values per call, e.g. `write_file`'s `path` + `content` together;
    the dict's keys must match the block's parameter names exactly).
- A `for_each` step's result is always a list of dicts pairing each
  input with its output — never assume plain list order lines up with
  your input list on its own.
- One step failing (`ok=False`, `error` set) doesn't stop the rest, and
  its output can still be referenced. A `for_each` step is `ok=False`
  if any item failed: check `error` on the individual items.

## Safety convention

`write_file`, `execute_op`, and `db_execute` all require
`confirm="EXECUTE"` — without it they do nothing and return an error.
Default pattern for anything destructive: run the read-only sibling
first (`preview_op`, `db_query`/`db_schema`, or just look at
`find_files`'s output), show the user what would happen, and only add
`confirm="EXECUTE"` once they've said yes. Don't set it preemptively
on their behalf.

## Long writes

For anything past ~30 lines, don't pass it all to `write_file` in one
call — call it once with `mode="overwrite"` for the first chunk, then
once per remaining chunk with `mode="append"`.

## Not supported yet — don't improvise around this

`build_prompts` loses whatever other fields were on its input items
(e.g. `read_file`'s `path`). So a pipeline that reads files,
summarizes them, and needs to write each summary back out *next to
its original file* can't yet carry `path` all the way through in one
`run_pipeline` call. If a task needs that, say so rather than
guessing a workaround — it needs a small addition to `build_prompts`
or a new step type first.

## Example pipelines (tested working)

Hash every file matching a pattern, one call:
```json
[
  {"block": "find_files", "args": {"folder": "/path", "pattern": "*.epub"}, "save_as": "found"},
  {"block": "file_hash", "for_each": "@found.paths", "item_arg": "path"}
]
```

Summarize several files with the local model instead of reading them
into your own context:
```json
[
  {"block": "find_files", "args": {"folder": "/path", "pattern": "*.py"}, "save_as": "found"},
  {"block": "read_file", "for_each": "@found.paths", "item_arg": "path", "args": {"max_chars": 1500}, "save_as": "texts"},
  {"block": "build_prompts", "args": {"items": "@texts", "template": "One sentence: what does this do? {content}"}, "save_as": "prompts"},
  {"block": "ask_llm", "for_each": "@prompts.prompts", "item_arg": "prompt"}
]
```

Insert one full row per file into SQLite, named placeholders matching
a row-shaped dict from an earlier step:
```json
[
  {"block": "db_execute", "for_each": "@meta", "item_arg": "params",
   "args": {"db_path": "/path/db.sqlite", "sql": "INSERT INTO files (path, size) VALUES (:path, :size)", "confirm": "EXECUTE", "log_path": "/path/db.log"}}
]
```
