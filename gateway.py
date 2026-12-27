"""
gateway.py — serwer MCP: narzędzia macro_* do wspólnego silnika makr.
To jedyny plik, który uruchamia klient MCP. Klocki są w modules/.
"""

from fastmcp import FastMCP

from engine import tools

mcp = FastMCP("rigid-pipeline-mcp")
mcp.mount(tools.mcp, namespace="macro")

if __name__ == "__main__":
    mcp.run()
