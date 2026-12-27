"""The server over a real stdio connection, the way the agent uses it."""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from server.pack import ROOT_DIR


def test_server_over_stdio(scenario):
    scenario("S08")

    async def session_run():
        env = {k: v for k, v in os.environ.items() if k.startswith("VELDRA_")}
        params = StdioServerParameters(command=sys.executable, args=["-m", "server"], env=env,
                                       cwd=str(ROOT_DIR))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert len(tools) == 15
            assert all(t.description for t in tools.values())
            assert tools["investigate_alert"].annotations.readOnlyHint
            assert tools["restart_service"].annotations.destructiveHint
            assert not any("resolve" in name for name in tools)

            uris = [str(r.uri) for r in (await session.list_resources()).resources]
            assert len(uris) == 4
            policy = await session.read_resource("veldra://policies/production-change")
            assert "Production change policy" in policy.contents[0].text
            assert {p.name for p in (await session.list_prompts()).prompts} == {"incident_summary", "triage_alert"}
            prompt = await session.get_prompt("incident_summary", {"incident_id": "INC-3412"})
            assert "INC-3412" in prompt.messages[0].content.text

            bad = await session.call_tool("get_incident", {"incident_id": "3412"})
            assert bad.isError and "pattern" in bad.content[0].text
            blocked = await session.call_tool("open_incident", {
                "title": "Staging broke", "summary": "Checkout staging is broken.", "alert_id": "ALT-7871",
                "requested_by": "E2311"})
            assert blocked.isError and "BLOCKED BY POLICY" in blocked.content[0].text
            good = await session.call_tool("get_situation", {"environment": "staging"})
            assert not good.isError and "ALT-7871" in good.content[0].text

    asyncio.run(session_run())
