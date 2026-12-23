"""Outbound checks are explicit. Local handshake does not imply a vendor ran a tool."""

import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .adapters import DEFAULT, PROJECTS, effective_adapter, entry, installed
from .core import TOOLS, Service
from .policy import HOME, ROOT_PROFILES, SERVERS, Refuse
from .selection import POLICY
from .transport import check_agent


async def check_profile(profile, workspace=DEFAULT):
    expected = set(TOOLS)
    if profile in ("kimiwork", "kimiworklab"):
        from .work import registered

        if not registered(profile == "kimiworklab"):
            raise Refuse("KIMI_WORK_NOT_REGISTERED")
        if profile == "kimiwork":
            expected = {"list_servers", "server_status"}
    else:
        adapter = effective_adapter(profile, workspace)
        if not adapter.matches():
            raise Refuse("CONFIG_MISSING")
        profile = adapter.profile
    # Do not launch arbitrary commands parsed from project files.
    async with asyncio.timeout(30):
        async with (
            stdio_client(
                StdioServerParameters(**entry(profile), env={"LOCALAPPDATA": str(HOME.parent)})
            ) as io,
            ClientSession(*io) as client,
        ):
            init = await client.initialize()
            names = {t.name: t for t in (await client.list_tools()).tools}
            if profile in ROOT_PROFILES:
                identity = names["execute_command"].inputSchema["properties"]["run_as"]
                if identity.get("default") != "ubuntu" or set(identity.get("enum", [])) != {
                    "ubuntu",
                    "root",
                }:
                    raise Refuse("SCHEMA_MISMATCH")
            call = await client.call_tool("list_servers", {})
            if (
                call.isError
                or set(names) != expected
                or len(call.structuredContent["servers"]) != len(SERVERS)
            ):
                raise Refuse("HANDSHAKE_FAILED")
            if profile in ROOT_PROFILES:
                rules = names["get_server_rules"].inputSchema["properties"]
                if (
                    not {"selection_id", "candidate_offset"} <= rules.keys()
                    or call.structuredContent.get("research_policy") != POLICY
                ):
                    raise Refuse("SCHEMA_MISMATCH")
            return {
                "profile": profile,
                "protocol": init.protocolVersion,
                "tools": len(names),
                "list_servers": "PASS",
                "vendor": "待客户端实调",
            }


def doctor(live=False):
    service = Service("diagnostic")
    result = {"versions": installed(), "profiles": {}, "status": "PASS"}
    try:
        check_agent()
    except Refuse as e:
        result.update(status="FAIL", agent=e.code)
    else:
        result["agent"] = "READY"
    for profile in PROJECTS:
        try:
            target = effective_adapter(profile).profile
            if target not in result["profiles"]:
                result["profiles"][target] = asyncio.run(check_profile(profile))
        except Exception as e:
            result["profiles"][profile] = e.code if isinstance(e, Refuse) else "HANDSHAKE_FAILED"
            result["status"] = "BLOCKED" if result["status"] != "FAIL" else "FAIL"
    # An optional personal listing is separate from project config and may point to another install.
    from .work import registered

    for profile in ("kimiwork", "kimiworklab"):
        try:
            if registered(profile == "kimiworklab"):
                result["profiles"][profile] = asyncio.run(check_profile(profile))
        except Exception:
            result["profiles"][profile] = "CHECK_WORK_LISTING"
            if result["status"] != "FAIL":
                result["status"] = "BLOCKED"
    result["experiment_access"] = {
        p: {s: service.db.access(p, s) for s in SERVERS} for p in ROOT_PROFILES
    }
    if live:
        result["servers"] = [service.call("server_status", server=s) for s in SERVERS]
        if any(a["error_code"] for a in result["servers"]):
            result["status"] = "FAIL"
    return result
