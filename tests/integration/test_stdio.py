import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_protocol():
    async def check():
        spec = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "holmes_research_mcp", "--profile", "diagnostic"],
        )
        async with stdio_client(spec) as streams, ClientSession(*streams) as s:
            init = await s.initialize()
            assert init.serverInfo.name == "Holmes Research MCP"
            names = [t.name for t in (await s.list_tools()).tools]
            assert {"server_status", "list_servers"} <= set(names)
            result = await s.call_tool("list_servers", {})
            assert not result.isError and len(result.structuredContent["servers"]) == 2
            for invalid in (
                {"server": "127.0.0.1"},
                {"server": "labone", "approved": True},
                {"server": "labone", "port": 22},
            ):
                bad = await s.call_tool("server_status", invalid)
                assert bad.isError and bad.structuredContent["error_code"] == "INVALID_ARGUMENTS"
            print(init.protocolVersion, names)

    asyncio.run(check())
