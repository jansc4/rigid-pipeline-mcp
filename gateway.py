"""
gateway.py — orkiestrator MCP: montuje sub-serwery rigid-pipeline
w jeden proces. To jedyny plik, który Host faktycznie uruchamia.
"""

from fastmcp import FastMCP

from blocks import analysis, file_ops, llm, metadata, orchestrator, screen, sql
from engine import tools as macros

mcp = FastMCP("rigid-pipeline-mcp")
mcp.mount(file_ops.mcp, namespace="files")
mcp.mount(metadata.mcp, namespace="meta")
mcp.mount(llm.mcp, namespace="llm")
mcp.mount(analysis.mcp, namespace="fs")
mcp.mount(screen.mcp, namespace="screen")
mcp.mount(macros.mcp, namespace="macro")
mcp.mount(sql.mcp)          # bez namespace: db_query, nie db_db_query
mcp.mount(orchestrator.mcp)  # bez namespace: run_pipeline, nie pipe_run_pipeline

if __name__ == "__main__":
    mcp.run()
