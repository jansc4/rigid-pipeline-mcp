"""
blocks/orchestrator.py — sub-serwer FastMCP: uruchamianie sekwencji
klocków (pipeline) jednym wywołaniem, z przekazywaniem wyników
między krokami i mapowaniem po listach (for_each).

Klocki są wołane bezpośrednio jako zwykłe funkcje Pythona przez
REGISTRY — nie przez protokół MCP.
"""

from typing import Any, Callable

from fastmcp import Context, FastMCP
from pydantic import BaseModel

from blocks.analysis import analyze_folder
from blocks.file_ops import execute_op, file_hash, find_files, preview_op, read_file, write_file
from blocks.llm import ask_llm, build_prompts
from blocks.metadata import get_metadata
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


def _resolve(value: Any, context: dict[str, Any]) -> Any:
    """Podmienia string '@nazwa.pole' na wynik wcześniejszego kroku
    zapisanego pod save_as='nazwa'. Rekurencyjnie po dict/list, żeby
    referencja mogła siedzieć zagnieżdżona w args."""
    if isinstance(value, str) and value.startswith("@"):
        name, _, path = value[1:].partition(".")
        base = context[name]
        return _get_path(base, path) if path else base
    if isinstance(value, dict):
        return {k: _resolve(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, context) for v in value]
    return value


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
    result belongs to which item. A step that raises an exception
    doesn't stop the rest — ok=False + error land in that step's
    result."""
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
            if step.for_each:
                items = _resolve(step.for_each, context)
                output = []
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
                    if isinstance(result, dict):
                        output.append({**result, **identity})
                    else:
                        output.append({**identity, "result": result})
            else:
                output = fn(**base_args)
            results.append(StepResult(block=step.block, ok=True, output=output))
            if step.save_as:
                context[step.save_as] = output
        except Exception as e:
            results.append(StepResult(block=step.block, ok=False, error=str(e)))
    await ctx.report_progress(progress=total, total=total, message="done")
    return results
