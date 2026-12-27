import asyncio

import pytest
from fastmcp import Client

from gateway import mcp


@pytest.fixture
def call():
    """Woła narzędzie przez protokół MCP na zmontowanym gatewayu (in-memory)."""
    def _call(name: str, **args):
        async def go():
            async with Client(mcp) as client:
                return (await client.call_tool(name, args)).structured_content
        return asyncio.run(go())
    return _call


@pytest.fixture
def pipeline(call):
    return lambda *steps: call("run_pipeline", steps=list(steps))["result"]
