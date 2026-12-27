"""
blocks/orchestrator.py — sub-serwer FastMCP: trwałe uruchomienia (runs)
sekwencji klocków, z przekazywaniem wyników między krokami i mapowaniem
po listach (for_each).

Uruchomienie działa w osobnym wątku, a jego stan leży w pliku JSON, więc
model może sprawdzić, na którym kroku jest, zatrzymać je, poprawić jeden
krok i wznowić od niego — bez powtarzania tego, co już się udało.

Klocki są wołane bezpośrednio jako zwykłe funkcje Pythona przez
REGISTRY — nie przez protokół MCP.
"""

import asyncio
import inspect
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Literal

from fastmcp import Context, FastMCP
from pydantic import BaseModel

from blocks import control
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


CHECKPOINT = "checkpoint"   # nie klocek: pauza z pytaniem do modelu
PREVIEW_CHARS = 1500
KEEP_DAYS = 14
ACTIVE = ("running",)


class PipelineStep(BaseModel):
    block: str
    args: dict[str, Any] = {}
    save_as: str | None = None      # zapisz wynik pod tą nazwą do dalszych kroków
    for_each: str | None = None     # np. "@found.paths" — mapuj po tej liście
    item_arg: str | None = None     # do którego argumentu wstawić element listy
    on_error: Literal["stop", "continue"] = "stop"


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


def _check_step(step: PipelineStep) -> None:
    """Błędy widoczne bez uruchamiania — zanim cokolwiek się wykona."""
    if step.block == CHECKPOINT:
        if not isinstance(step.args.get("ask"), str) or set(step.args) != {"ask"} or step.for_each:
            raise ValueError("checkpoint takes exactly one arg: ask (a question to yourself)")
        return
    fn = REGISTRY.get(step.block)
    if fn is None:
        raise ValueError(f"unknown block: {step.block}; known: {CHECKPOINT}, {', '.join(REGISTRY)}")
    known = inspect.signature(fn).parameters
    if extra := (set(step.args) | ({step.item_arg} if step.item_arg else set())) - set(known):
        raise ValueError(f"{step.block} has no argument {sorted(extra)}; it takes {list(known)}")
    if not step.for_each:
        required = {n for n, p in known.items() if p.default is p.empty}
        if missing := required - set(step.args):
            raise ValueError(f"{step.block} is missing {sorted(missing)}")


def _check_steps(steps: list[PipelineStep]) -> None:
    if not steps:
        raise ValueError("no steps given")
    for n, step in enumerate(steps, 1):
        try:
            _check_step(step)
        except ValueError as e:
            raise ValueError(f"step {n}: {e} — nothing was run") from None


# --- stan na dysku --------------------------------------------------------

_lock = threading.RLock()


def _runs_dir() -> Path:
    path = control.state_dir() / "runs"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def _file(run_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f-]+", run_id):
        raise ValueError(f"no run {run_id!r}")
    return _runs_dir() / f"{run_id}.json"


def _save(run: dict) -> None:
    with _lock:
        run["updated"] = time.time()
        target = _file(run["id"])
        tmp = target.with_suffix(".tmp")
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(run, ensure_ascii=False, default=str), "utf-8")
        tmp.replace(target)


def _process_mark(pid: int) -> str | None:
    """Czas startu procesu — odróżnia go od innego, który dostał ten sam pid."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19]
    except OSError:
        return None


def _load(run_id: str) -> dict:
    path = _file(run_id)
    if not path.exists():
        raise ValueError(f"no run {run_id!r}; run_status without arguments lists recent runs")
    run = json.loads(path.read_text("utf-8"))
    if run["status"] in ACTIVE and _process_mark(run["pid"]) != run["process"]:
        run["status"] = "interrupted"
        for item in run["steps"]:
            if item["status"] == "running":
                item["status"] = "failed"
                item["error"] = "the server stopped during this step; check what it managed to do before resuming"
    return run


# --- wykonanie ------------------------------------------------------------

def _run_each(fn, step: PipelineStep, items: list, base_args: dict, item: dict) -> tuple[list, str | None]:
    """for_each. Po wznowieniu powtarza tylko te elementy, które się nie udały."""
    if isinstance(items, str) or not isinstance(items, (list, tuple)):
        raise ValueError(f"for_each needs a list, got {'text' if isinstance(items, str) else type(items).__name__}: "
                         f"{str(items)[:200]!r}")
    earlier = item.get("output") if isinstance(item.get("output"), list) else []
    output: list = []
    failures: list[str] = []
    item["output"] = output
    for i, element in enumerate(items):
        try:
            control.check_stop()
        except control.Stopped:
            item["output"] = output + earlier[len(output):]
            raise
        if step.item_arg:
            identity = {step.item_arg: element}
        elif isinstance(element, dict):
            identity = element
        else:
            raise ValueError("for_each needs item_arg, unless each item is a dict — "
                             "then its keys are spread as keyword args")
        before = earlier[i] if i < len(earlier) else None
        if before and not _failure(before) and all(before.get(k) == v for k, v in identity.items()):
            output.append(before)
            continue
        control.progress(f"item {i + 1}/{len(items)}")
        try:
            result = fn(**{**base_args, **identity})
        except control.Stopped:
            item["output"] = output + earlier[len(output):]
            raise
        except Exception as e:
            result = {"error": str(e) or type(e).__name__}
        if failure := _failure(result):
            failures.append(failure)
        output.append({**result, **identity} if isinstance(result, dict) else {**identity, "result": result})
    return output, f"{len(failures)} of {len(output)} items failed; first: {failures[0]}" if failures else None


def _execute(run: dict) -> None:
    """Wątek uruchomienia: idzie od pierwszego niezrobionego kroku."""
    stop = _file(run["id"]).with_suffix(".stop")
    control.stop_file.set(stop)
    final = "done"
    for n, item in enumerate(run["steps"], 1):
        if item["status"] in ("done", "skipped", "failed_continued"):
            continue
        step = PipelineStep(**item["step"])
        if step.block == CHECKPOINT:
            item["status"], final = "waiting", "waiting"
            break

        def on_progress(text: str, item=item) -> None:
            item["progress"] = text
            _save(run)

        control.report.set(on_progress)
        item.update(status="running", error=None, progress=None)
        _save(run)
        started = time.monotonic()
        try:
            control.check_stop()
            context = {s["step"]["save_as"]: s["output"] for s in run["steps"][:n - 1]
                       if s["step"].get("save_as") and s.get("output") is not None}
            args = _resolve(step.args, context)
            fn = REGISTRY[step.block]
            if step.for_each:
                output, error = _run_each(fn, step, _resolve(step.for_each, context), args, item)
            else:
                if item.get("block_resume"):
                    args.setdefault("resume", item["block_resume"])
                output = fn(**args)
                error = _failure(output)
            item["output"] = json.loads(json.dumps(output, ensure_ascii=False, default=str))
            if isinstance(output, dict) and "resume" in output:
                item["block_resume"] = output["resume"]
            if isinstance(output, dict) and output.get("status") == "paused":
                item["status"], final = "waiting", "waiting"
                break
        except control.Stopped as e:
            if e.resume:
                item["block_resume"] = e.resume
            item["status"], final = "pending", "stopped"
            break
        except Exception as e:
            error = str(e) or type(e).__name__
        finally:
            item["seconds"] = round(time.monotonic() - started, 1)
            item["progress"] = None
        item["error"] = error
        if error is None:
            item["status"] = "done"
            item.pop("block_resume", None)
        elif step.on_error == "continue":
            item["status"] = "failed_continued"
        else:
            item["status"], final = "failed", "failed"
            break
        _save(run)
    stop.unlink(missing_ok=True)
    run["status"] = final
    _save(run)


def _prune() -> None:
    """Wyniki kroków mogą zawierać treść plików, więc nie trzymamy ich wiecznie."""
    for path in _runs_dir().glob("*.json"):
        if time.time() - path.stat().st_mtime > KEEP_DAYS * 86400:
            path.unlink(missing_ok=True)


def _launch(run: dict) -> None:
    run.update(status="running", pid=os.getpid(), process=_process_mark(os.getpid()))
    _file(run["id"]).with_suffix(".stop").unlink(missing_ok=True)
    _save(run)

    def body():
        try:
            _execute(run)
        except Exception as e:  # błąd silnika nie może zostawić wiecznego "running"
            run["status"], run["engine_error"] = "failed", repr(e)
            _save(run)

    threading.Thread(target=body, name=f"run-{run['id']}", daemon=True).start()


# --- widok dla modelu -----------------------------------------------------

def _short(value: Any) -> Any:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= PREVIEW_CHARS:
        return value
    return {"preview": text[:PREVIEW_CHARS // 2] + "…", "chars": len(text),
            "note": "shortened; run_status with step=<n> returns all of it"}


def _view(run: dict) -> dict:
    """Zwięzły stan: cel i następny ruch zawsze, wyniki skrócone."""
    steps: list[dict] = []
    current = None
    for n, item in enumerate(run["steps"], 1):
        row = {"step": n, "block": item["step"]["block"], "status": item["status"]}
        if item["status"] in ("done", "failed_continued", "failed") and item.get("output") is not None:
            row["output"] = _short(item["output"])
        for key in ("error", "progress"):
            if item.get(key):
                row[key] = item[key]
        if item.get("block_resume"):
            row["continues_at"] = {k: item["block_resume"][k] for k in ("iteration", "step")}
        if current is None and item["status"] in ("running", "waiting", "failed", "pending"):
            current = n
        steps.append(row)
    view = {"run_id": run["id"], "goal": run["goal"], "status": run["status"], "steps": steps}
    if run.get("engine_error"):
        view["error"] = run["engine_error"]
    rid = run["id"]
    if run["status"] == "waiting":
        item = run["steps"][current - 1]
        paused = item.get("output") or {}
        view["ask"] = item["step"]["args"].get("ask") or paused.get("ask")
        if paused.get("screenshot"):
            view["screenshot"] = paused["screenshot"]
        view["next"] = f"answer 'ask' for yourself, then run_resume('{rid}', answer=...) or run_edit what is ahead"
    elif run["status"] in ("failed", "interrupted"):
        view["next"] = (f"fix only step {current}: run_edit('{rid}', step={current}, new={{...}}), then "
                        f"run_resume('{rid}'). Finished steps are kept; do not start a new run")
    elif run["status"] == "stopped":
        view["next"] = f"run_resume('{rid}') continues from step {current}"
    elif run["status"] == "running":
        view["next"] = f"run_status('{rid}', wait=30) to wait, run_stop('{rid}') to stop"
    return view


async def _wait(run_id: str, seconds: float, ctx: Context | None = None) -> dict:
    deadline = time.monotonic() + min(max(seconds, 0), 50)  # klienci MCP zrywają po ok. 60 s
    interval = 0.03
    while True:
        run = _load(run_id)
        if ctx is not None:
            finished = sum(s["status"] in ("done", "skipped", "failed_continued") for s in run["steps"])
            await ctx.report_progress(progress=finished, total=len(run["steps"]), message=run["status"])
        if run["status"] not in ACTIVE or time.monotonic() >= deadline:
            return _view(run)
        await asyncio.sleep(interval)
        interval = min(interval * 1.5, 0.5)


def _new_item(step: PipelineStep) -> dict:
    return {"step": step.model_dump(), "status": "pending"}


# --- narzędzia ------------------------------------------------------------

@mcp.tool(annotations={
    "title": "Run block pipeline",
    "readOnlyHint": False,  # depends on the steps — we don't assume it's safe
    "openWorldHint": False,
})
async def run_pipeline(steps: list[PipelineStep], ctx: Context, goal: str = "", wait: float = 30) -> dict:
    """Starts a persistent run of steps and waits up to `wait` seconds
    (max 50) for it. If it takes longer it keeps going in the background:
    follow it with run_status. State survives between calls.

    Work in small operations: a few steps per run, checked before you
    add more, rather than one long plan. goal: one sentence on what the
    user wants; every status repeats it, so you don't lose the thread.
    Add {"block":"checkpoint","args":{"ask":"..."}} steps as prompts to
    your future self: the run pauses, shows you the question and the
    results so far, and your answer is saved (with save_as, later steps
    can use it as "@name"). Put one after anything whose result decides
    what comes next, and before anything irreversible (then ask the
    user).

    Each step: block, args, optionally save_as (remember the result) and
    for_each (run once per item of a list from an earlier result,
    '@name.field'). For each item, item_arg names the argument it fills;
    without item_arg a dict item is spread as keyword arguments. The
    result is a list pairing each item with its output. Text starting
    with '@' that isn't shaped like a reference passes through; write
    '@@name' for a literal '@name'.

    All steps are checked before the first one runs. A failed step stops
    the run (unless on_error='continue'): fix that one step with run_edit
    and call run_resume. Never rebuild the plan from scratch: finished
    steps, and finished for_each items, are kept."""
    try:
        _check_steps(steps)
    except ValueError as e:
        return {"status": "invalid", "error": str(e)}
    run = {"id": time.strftime("%m%d-%H%M%S-") + secrets.token_hex(2), "goal": goal,
           "created": time.time(), "steps": [_new_item(s) for s in steps]}
    _prune()
    _launch(run)
    return await _wait(run["id"], wait, ctx)


@mcp.tool(annotations={"title": "Run status", "readOnlyHint": True, "openWorldHint": False})
async def run_status(run_id: str | None = None, step: int | None = None, wait: float = 0) -> dict:
    """State of a run: goal, status of every step, shortened outputs and
    what to do next. step=<n> returns that step's definition and full
    output. wait=<seconds, max 50> returns as soon as the run finishes or
    needs you. Without run_id lists recent runs — use it when you have
    lost track of what you were doing."""
    try:
        if run_id is None:
            files = sorted(_runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]
            runs = [_load(f.stem) for f in files]
            return {"runs": [{"run_id": r["id"], "goal": r["goal"], "status": r["status"],
                              "steps_done": sum(s["status"] == "done" for s in r["steps"]),
                              "steps": len(r["steps"])} for r in runs]}
        view = await _wait(run_id, wait)
        if step is None:
            return view
        return {"run_id": run_id, "step": step, **_load(run_id)["steps"][_index(_load(run_id), step)]}
    except ValueError as e:
        return {"error": str(e)}


def _index(run: dict, step: int) -> int:
    if not 1 <= step <= len(run["steps"]):
        raise ValueError(f"no step {step}; this run has {len(run['steps'])}")
    return step - 1


def _idle(run_id: str) -> dict:
    run = _load(run_id)
    if run["status"] in ACTIVE:
        raise ValueError(f"the run is still working; run_stop('{run_id}') first")
    return run


@mcp.tool(annotations={
    "title": "Edit run", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": False,
})
def run_edit(run_id: str, step: int, new: PipelineStep | None = None,
             action: Literal["replace", "insert", "delete"] = "replace") -> dict:
    """Changes one step of a run that isn't working right now, without
    running anything. replace: new takes the place of step. insert: new
    goes before step (step = number of steps + 1 appends). delete:
    removes step. Earlier results are kept; if steps after the change
    were already done, they will run again (listed in will_run_again).
    A corrected run_macro continues where it stopped (continues_at);
    pass its own resume arg if your edit moved that place, or
    "resume": {} to start it over.
    Then call run_resume."""
    try:
        run = _idle(run_id)
        steps = run["steps"]
        if action == "insert" and step == len(steps) + 1:
            i = len(steps)
        else:
            i = _index(run, step)
        replacement = []
        if action != "delete":
            if new is None:
                raise ValueError(f"{action} needs new")
            try:
                _check_step(new)
            except ValueError as e:
                raise ValueError(f"{e} — nothing was changed") from None
            replacement = [_new_item(new)]
            # poprawione makro rusza z miejsca, w którym stanęło, a nie od zera
            if action == "replace" and steps[i]["step"]["block"] == new.block and steps[i].get("block_resume"):
                replacement[0]["block_resume"] = steps[i]["block_resume"]
        again = [n for n, s in enumerate(steps, 1) if n > i + (action != "insert") and s["status"] != "pending"]
        tail = [{"step": s["step"], "status": "pending"} for s in steps[i + (action != "insert"):]]
        run["steps"] = steps[:i] + replacement + tail
        if not run["steps"]:
            raise ValueError("a run needs at least one step")
        run["status"] = "stopped"
        _save(run)
        return {**_view(run), "will_run_again": again} if again else _view(run)
    except ValueError as e:
        return {"error": str(e)}


@mcp.tool(annotations={
    "title": "Resume run", "readOnlyHint": False, "openWorldHint": False,
})
async def run_resume(run_id: str, ctx: Context, answer: Any = None, skip: bool = False,
                     wait: float = 30) -> dict:
    """Continues a run from its first unfinished step; finished steps are
    not repeated. answer: your reply to the checkpoint it waits on.
    skip=True leaves the failed step out and goes on. A for_each step
    repeats only the items that failed."""
    try:
        run = _idle(run_id)
        item = next((s for s in run["steps"] if s["status"] in ("waiting", "failed", "pending")), None)
        if item is None:
            return {**_view(run), "error": "every step is finished; add one with run_edit(action='insert')"}
        if skip:
            item["status"] = "skipped"
        elif item["step"]["block"] == CHECKPOINT and item["status"] == "waiting":
            if answer is None:
                raise ValueError(f"the run waits for an answer to: {item['step']['args']['ask']}")
            item.update(status="done", output=answer)
        _launch(run)
        return await _wait(run_id, wait, ctx)
    except ValueError as e:
        return {"error": str(e)}


@mcp.tool(annotations={
    "title": "Stop run", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": False,
})
async def run_stop(run_id: str) -> dict:
    """Stops a working run: before its next step, next for_each item or
    next macro step. The state is kept; run_resume continues."""
    try:
        if _load(run_id)["status"] in ACTIVE:
            _file(run_id).with_suffix(".stop").touch()
        return await _wait(run_id, 5)
    except ValueError as e:
        return {"error": str(e)}
