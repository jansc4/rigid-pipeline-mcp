"""
engine/tools.py — narzędzia MCP do makr. Każde odsyła aktualną listę
kroków jako zwykły tekst, a gdy klocek zrobił zrzut, także sam obraz.
"""

from pathlib import Path
from typing import Any

import anyio.to_thread
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image

from engine import client
from engine.flow import KINDS
from engine.macros import MacroError
from engine.server import as_text

mcp = FastMCP("macros")
INSTRUCTIONS = """\
Macros: repeated work with files, a local model, a database, bash commands and any desktop app (clicks, copy, paste).

Everything you need is in the macro_* tools. Start with macro_list: it shows the saved macros, every block with its settings \
and the open windows. Don't read this server's source code and don't look for apps with bash: bash may run in a sandbox \
that can't see them, while the macro tools can.

To work in an app: macro_create, then macro_do with block="window" and a part of the window's title. It returns a picture with \
numbered elements for the next clicks. The user may have recorded a macro already: macro_show lists its steps."""
RUN_WAIT = 45
list_ = list           # niżej `list` to narzędzie


async def _ask(op: str, **args) -> dict:
    try:
        return await anyio.to_thread.run_sync(lambda: client.call(op, **args))
    except MacroError as e:
        raise ToolError(str(e)) from None


def _reply(text: str, image: str | None):
    if image and Path(image).is_file():
        return [text, Image(path=image)]
    return text


async def _macro(op: str, **args):
    view = (await _ask(op, **args))["text"]
    return _reply(as_text(view), view.get("image") if op in ("run", "resume", "show") else None)


def _signature(b: dict) -> str:
    fields = []
    for f in b["fields"]:
        kind = "|".join(c["value"] for c in f["choices"]) or f["type"]
        fields.append(f"{f['name']}: {kind}" + ("" if f["required"] else f" = {f['default']!r}"))
    inside = " Holds steps inside" + (" and an else branch." if "else" in b["branches"] else ".") if b["branches"] else ""
    gives = ""
    if b["gives"]:
        gives = f" Gives {KINDS[b['gives']['kind']]}"
        gives += f" with fields {', '.join(b['outputs'])}." if b["outputs"] else f", e.g. {b['gives']['example']}."
    return f"{b['name']}({', '.join(fields)}) - {b['desc']}{inside}{gives}"


async def _windows() -> list_[str]:
    try:
        return (await _ask("titles"))["titles"]
    except ToolError:           # nie KDE albo pulpit nie odpowiada
        return []


@mcp.tool
async def list():
    """Start here. Lists saved macros, open windows and all blocks with their settings, so there is no need to read any code.
    If a saved macro fits the task, just macro_run it instead of building a new one."""
    macros = (await _ask("list"))["macros"]
    blocks = (await _ask("blocks"))["blocks"]
    lines = ["saved macros:"]
    for x in macros:
        params = ", ".join(f"{p['name']}={p['value']!r}" for p in x["params"])
        lines.append(f"  {x['name']}({params}) - {x['desc'] or 'no description'}" + (f" [{x['status']}]" if x["status"] else ""))
    lines += [] if macros else ["  none yet"]
    try:
        base = await _ask("schema")
        known = "; ".join(f"{t}({', '.join(c)})" for t, c in base["tables"].items()) or "no tables yet"
        about = [f"default database {base['path']}: {known}"[:3000]]
    except ToolError as e:
        about = [f"default database: {e}"]
    lines.append("open windows: " + ("; ".join(await _windows()) or "unknown"))
    lines += ["blocks:", *(f"  {_signature(b)}" for b in blocks), *about,
              "The user can watch and edit macros in a window; macro_window gives its address."]
    return "\n".join(lines)


@mcp.tool
async def create(name: str, desc: str, params: dict[str, Any] | None = None):
    """Creates an empty macro. desc: one sentence on what it does, so it can be found later.
    params: values that change between runs with their defaults, e.g. {"count": 10}; steps use them as {count}.
    Put there what the user may want to change next time: a folder, a name, a text.
    Then build it step by step with macro_do or macro_add.
    Only for simple jobs: a few steps, at most one loop or if. The user designs the complex ones in the window;
    if no saved macro fits such a job, don't build it, tell the user and write a short sketch of the steps."""
    return await _macro("create", name=name, desc=desc, params=params)


@mcp.tool
async def show(macro: str, wait_seconds: int = 0):
    """Shows the numbered steps, the state of the run and what to do next. wait_seconds: wait for a working macro."""
    return await _macro("show", macro=macro, wait_seconds=wait_seconds)


@mcp.tool
async def do(macro: str, block: str, args: dict[str, Any] | None = None, save_as: str | None = None,
             after: int | None = None, save: bool = True):
    """Runs one block right now and, if it worked, saves it as the macro's next step.
    The easiest way to build a macro: do a step, look at the result, do the next one.
    It really happens: when every step went through macro_do, the job is done. Don't macro_run it then, or it all happens twice.
    save_as: name for the result, used later as {name}; without it the result gets a default name, "" means none. Blocks that hold steps, ask and break go through macro_add.
    save=false: only look at the result, without adding a step."""
    step = {"block": block, "args": args or {}, "save_as": save_as}
    out = await _ask("do", macro=macro, step=step, after=after, save=save)
    did = out["did"]
    if did["ok"]:
        kept = "done for real and saved as a step" if did["saved"] else "done for real, not saved as a step"
        text = "\n".join(t for t in (f"{kept}. result: {did['output']}", did["text"], as_text(out["text"])) if t)
    else:
        text = f"did not work, so nothing was saved: {did['error']}"
    return _reply(text, did["image"])


@mcp.tool
async def add(macro: str, block: str, args: dict[str, Any] | None = None, after: int | None = None,
              before: int | None = None, inside: int | None = None, in_else: bool = False,
              around: list_[int] | None = None, save_as: str | None = None, title: str | None = None):
    """Adds one step without running it, at the end by default. after / before: a step number.
    inside: the number of a repeat, each or if step to put it in; in_else=true for the else branch of an if.
    around: numbers of ready steps to put inside this new repeat, each or if, e.g. after a recording without a loop."""
    step = {"block": block, "args": args or {}, "save_as": save_as, "title": title}
    if around:
        return await _macro("wrap", macro=macro, steps=around, step=step)
    return await _macro("add", macro=macro, step=step, after=after, before=before, inside=inside,
                        branch="else" if in_else else None)


@mcp.tool
async def change(macro: str, step: int, args: dict[str, Any] | None = None, save_as: str | None = None,
                 title: str | None = None):
    """Changes one step. args: only the settings that change. Works also while the macro runs, for steps not working now."""
    return await _macro("change", macro=macro, step=step, args=args, save_as=save_as, title=title)


@mcp.tool
async def move(macro: str, step: int, after: int | None = None, before: int | None = None,
               inside: int | None = None, in_else: bool = False):
    """Moves a step (with everything inside it). Give one of after, before, inside."""
    return await _macro("move", macro=macro, step=step, after=after, before=before, inside=inside,
                        branch="else" if in_else else None)


@mcp.tool
async def remove(macro: str, step: int):
    """Removes a step and everything inside it."""
    return await _macro("remove", macro=macro, step=step)


@mcp.tool
async def run(macro: str, params: dict[str, Any] | None = None):
    """Runs a saved macro from the start. params: only the ones that differ from the defaults."""
    return await _macro("run", macro=macro, params=params, wait_seconds=RUN_WAIT)


@mcp.tool(name="continue")
async def resume(macro: str, answer: str | None = None, skip: bool = False):
    """Goes on from the step where the macro failed, was stopped or asked a question. Finished steps are not repeated.
    answer: the reply to its question. skip=true: leave that step out this time."""
    return await _macro("resume", macro=macro, answer=answer, skip=skip, wait_seconds=RUN_WAIT)


@mcp.tool
async def stop(macro: str):
    """Stops a working macro; macro_continue goes on later."""
    return await _macro("stop", macro=macro, wait_seconds=5)


@mcp.tool
async def window() -> str:
    """Address of the window where the user sees and edits macros. Give it to the user."""
    return await anyio.to_thread.run_sync(client.url)
