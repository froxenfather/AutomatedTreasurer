"""The treasurer tools as an MCP server, so Claude Code can use them on your Claude plan.

Claude Code starts it from .mcp.json; there is nothing to run by hand. It serves the same
tools as `python -m treasurer.agent` (treasurer/tools.py), with that agent's rules as its
instructions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# tools.py uses paths relative to the project folder (data/, output/).
os.chdir(Path(__file__).resolve().parent.parent)

import mcp.types as types  # noqa: E402
from mcp.server.lowlevel import Server  # noqa: E402
from mcp.server.stdio import stdio_server  # noqa: E402

from .agent import SYSTEM  # noqa: E402
from .tools import TOOLS, run_tool  # noqa: E402


def call(name: str, args: dict) -> str:
    out = run_tool(name, args)
    if name == "build_roster":  # CWIDs stay in the roster file, never in the chat
        data = json.loads(out)
        data.pop("roster", None)
        out = json.dumps(data)
    return out


async def list_tools(ctx, params) -> types.ListToolsResult:
    return types.ListToolsResult(tools=[
        types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
        for t in TOOLS])


async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    text = call(params.name, params.arguments or {})
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)],
                                is_error="error" in json.loads(text))


server = Server("treasurer", instructions=SYSTEM, on_list_tools=list_tools, on_call_tool=call_tool)


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    import anyio
    anyio.run(main)
