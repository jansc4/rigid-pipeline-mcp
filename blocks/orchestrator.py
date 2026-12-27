"""
blocks/orchestrator.py — sub-serwer FastMCP: uruchamianie sekwencji
klocków (pipeline) jednym wywołaniem, z przekazywaniem wyników
między krokami i mapowaniem po listach (for_each).

Klocki są wołane bezpośrednio jako zwykłe funkcje Pythona przez
REGISTRY — nie przez protokół MCP.
"""

import re
from typing import Any, Callable

from fastmcp import Context, FastMCP
from pydantic import BaseModel

from blocks.analysis import analyze_folder
from blocks.file_ops import execute_op, file_hash, find_files, preview_op, read_file, write_file
from blocks.llm import ask_llm, build_prompts
from blocks.metadata import get_metadata
from blocks.screen import check_screen, make_anchor, run_macro, screenshot
from blocks.sql import db_execute, db_query, db_schema

mcp = FastMCP("orchestrator")

REGISTRY: dict[str, Callable[..., Any]] = {
    "file_hash": file_hash,
    "find_files": find_files,
    "get_metadata": get_metadata,
    "preview_op": preview_op,
    "execute_op": execute_op,
    "read_file": read_file,
    "write_file": write_file,
    "build_prompts": build_prompts,
    "ask_llm": ask_llm,
    "analyze_folder": analyze_folder,
    "db_schema": db_schema,
    "db_query": db_query,
    "db_execute": db_execute,
    "screenshot": screenshot,
    "make_anchor": make_anchor,
    "check_screen": check_screen,
    "run_macro": run_macro,
    # kolejne klocki dopisujemy tu w miarę portowania
}


class PipelineStep(BaseModel):
    block: str
    args: dict[str, Any] = {}
    save_as: str | None = None      # zapisz wynik pod tą nazwą do dalszych kroków
    for_each: str | None = None     # np. "@found.paths" — mapuj po tej liście
    item_arg: str | None = None     # do którego argumentu wstawić element listy


class StepResult(BaseModel):
    block: str
    ok: bool
    output: Any = None
    error: str | None = None


def _get_path(value: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(value, dict):
            value = value[part]
        elif isinstance(value, (list, tuple)):
            value = value[int(part)]
        else:
            value = getattr(value, part)
    return value


_REF_SHAPE = re.compile(r"[A-Za-z_][\w-]*(\.[\w-]+)*")


def _is_ref(body: str, context: dict[str, Any]) -> bool:
    """Czy tekst po '@' to referencja: wskazuje zapisany wynik albo
    w całości wygląda jak 'nazwa.pole' (wtedy literówka w nazwie ma dać
    błąd, a nie po cichu przejść jako zwykły tekst)."""
    return body.partition(".")[0] in context or _REF_SHAPE.fullmatch(body) is not None


def _resolve(value: Any, context: dict[str, Any]) -> Any:
    """Podmienia string '@nazwa.pole' na wynik wcześniejszego kroku
    zapisanego pod save_as='nazwa'. Rekurencyjnie po dict/list, żeby
    referencja mogła siedzieć zagnieżdżona w args. Inny tekst od '@'
    (np. '@media print {') zostaje bez zmian; '@@nazwa' to dosłowne
    '@nazwa'."""
    if isinstance(value, str) and value.startswith("@"):
        body = value.lstrip("@")
        if not _is_ref(body, context):
            return value
        if value.startswith("@@"):
            return value[1:]
        name, _, path = body.partition(".")
        if name not in context:
            raise ValueError(
                f"no saved result named '{name}' (referenced as '{value}'); "
                f"for literal text write '@{value}'"
            )
        return _get_path(context[name], path) if path else context[name]
    if isinstance(value, dict):
        return {k: _resolve(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, context) for v in value]
    return value


def _failure(result: Any) -> str | None:
    """Klocki zgłaszają błąd w zwracanym dict ('error' albo ok=False),
    nie wyjątkiem — tu zamieniamy to na komunikat albo None."""
    if isinstance(result, dict) and (result.get("error") or result.get("ok") is False):
        return str(result.get("error") or "block returned ok=False")
    return None


@mcp.tool(annotations={
    "title": "Run block pipeline",
    "readOnlyHint": False,  # depends on the steps — we don't assume it's safe
    "openWorldHint": False,
})
async def run_pipeline(steps: list[PipelineStep], ctx: Context) -> list[StepResult]:
    """Runs a list of steps in order. Each step: a block name from
    REGISTRY, args, optionally save_as (remember the result under a
    name) and for_each (run the block once per item in a list from an
    earlier result, referenced as '@name.field'). For each item, either
    item_arg names the one argument it fills, or — if item_arg is
    omitted and the item is itself a dict — its keys are spread
    directly as keyword arguments (for blocks that take several values
    per call, e.g. write_file's path+content). The result of a for_each
    step is a list of dicts pairing each item's identifying fields with
    the block's output — otherwise there'd be no way to tell which
    result belongs to which item. A failed step doesn't stop the rest:
    ok=False + error land in that step's result, whether the block
    raised or returned an error. A for_each step is ok=False if any
    item failed; its output still lists every item, with 'error' on
    the failed ones. Text starting with '@' that isn't shaped like a
    reference is passed through; write '@@name' for a literal '@name'."""
    total = len(steps)
    results: list[StepResult] = []
    context: dict[str, Any] = {}
    for i, step in enumerate(steps):
        await ctx.report_progress(progress=i, total=total, message=f"{i + 1}/{total}: {step.block}")
        fn = REGISTRY.get(step.block)
        if fn is None:
            results.append(StepResult(block=step.block, ok=False, error=f"unknown block: {step.block}"))
            continue
        try:
            base_args = _resolve(step.args, context)
            error = None
            if step.for_each:
                items = _resolve(step.for_each, context)
                if isinstance(items, str):
                    raise ValueError(f"for_each needs a list, got text: {items!r}")
                output = []
                failures = []
                for item in items:
                    if step.item_arg:
                        identity = {step.item_arg: item}
                    elif isinstance(item, dict):
                        identity = item
                    else:
                        raise ValueError(
                            "for_each needs item_arg, unless each item is a "
                            "dict — then its keys are spread as keyword args"
                        )
                    result = fn(**{**base_args, **identity})
                    if failure := _failure(result):
                        failures.append(failure)
                    if isinstance(result, dict):
                        output.append({**result, **identity})
                    else:
                        output.append({**identity, "result": result})
                if failures:
                    error = f"{len(failures)} of {len(output)} items failed; first: {failures[0]}"
            else:
                output = fn(**base_args)
                error = _failure(output)
            results.append(StepResult(block=step.block, ok=error is None, output=output, error=error))
            if step.save_as:
                context[step.save_as] = output
        except Exception as e:
            results.append(StepResult(block=step.block, ok=False, error=str(e)))
    await ctx.report_progress(progress=total, total=total, message="done")
    return results
