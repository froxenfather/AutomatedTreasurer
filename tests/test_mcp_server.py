"""The MCP server lists every agent tool and keeps CWIDs out of tool results."""
import json

import anyio
from mcp import Client

from treasurer import mcp_server, tools


def test_lists_tools_and_hides_cwids(monkeypatch, test_workbook, tmp_path):
    monkeypatch.setattr(tools, "BUDGET_PATH", test_workbook)
    monkeypatch.setattr(tools, "ROSTER_PATH", str(tmp_path / "roster.txt"))

    async def go():
        async with Client(mcp_server.server) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert names == {t["name"] for t in tools.TOOLS}
            res = await client.call_tool("build_roster", {})
            out = json.loads(res.content[0].text)
            assert "roster" not in out and out["players"] > 0
            bad = await client.call_tool("can_afford", {})
            assert bad.is_error

    anyio.run(go)
    assert (tmp_path / "roster.txt").read_text().count(",") > 2  # the file still has CWIDs
