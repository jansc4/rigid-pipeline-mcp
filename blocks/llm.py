"""
blocks/llm.py — sub-serwer FastMCP: szybkie zapytania do lokalnego
modelu (LM Studio, endpoint OpenAI-compatible) do prostych decyzji/
klasyfikacji w środku pipeline'u — bez angażowania agenta rozmawiającego
z Tobą. Montowany w gateway.py z prefiksem "llm".

Domyślny model: granite-4-h-tiny — najszybszy z testowanych do zadań
klasyfikacji/ekstrakcji na tym LM Studio.
"""

import httpx
from fastmcp import FastMCP

mcp = FastMCP("llm")

DEFAULT_BASE_URL = "http://localhost:1234/v1"
DEFAULT_MODEL = "qwen/qwen3-4b-2507"


@mcp.tool(annotations={
    "title": "Build prompts from template",
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
})
def build_prompts(items: list, template: str) -> dict:
    """Fills a template (Python str.format) with each item in a list.
    A step between a producer and ask_llm in for_each — builds N full
    prompts without the agent having to type them out by hand. Plain
    items (strings, numbers) fill a positional '{}' placeholder; dict
    items (e.g. read_file's {"path":..., "content":...}) fill named
    placeholders like '{content}' or '{path}' instead."""
    prompts = []
    for item in items:
        prompts.append(template.format(**item) if isinstance(item, dict) else template.format(item))
    return {"prompts": prompts}


def _active_model(base_url: str, timeout: float) -> str | None:
    """Asks the server what it already has loaded, via the standard
    OpenAI-compatible /v1/models endpoint. Returns None on any failure
    — caller falls back to DEFAULT_MODEL rather than erroring here."""
    try:
        resp = httpx.get(f"{base_url}/models", timeout=timeout)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        return data[0]["id"] if data else None
    except Exception:
        return None


@mcp.tool(annotations={
    "title": "Ask local model",
    "readOnlyHint": True,
    "idempotentHint": False,   # LLMs aren't deterministic between calls
    "openWorldHint": True,     # talks to a process outside this server (LM Studio)
})
def ask_llm(prompt: str, model: str | None = None, base_url: str = DEFAULT_BASE_URL,
            timeout: float = 30.0) -> dict:
    """Short query to the local model — for quick, simple decisions/
    classification inside a pipeline. Use with for_each after
    build_prompts to ask about many items at once. model defaults to
    None, meaning: ask the server what's already loaded (/v1/models)
    and use that, instead of requesting a specific model by name —
    avoids forcing a model swap or a second model loading into RAM
    when something else (e.g. LM Studio Bionic) is already serving a
    different model on the same port. Pass an explicit model to
    override this."""
    resolved_model = model or _active_model(base_url, timeout) or DEFAULT_MODEL
    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            json={"model": resolved_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0},
            timeout=timeout,
        )
        resp.raise_for_status()
        answer = resp.json()["choices"][0]["message"]["content"]
        return {"answer": answer.strip(), "model": resolved_model}
    except Exception as e:
        return {"error": str(e), "model": resolved_model}
