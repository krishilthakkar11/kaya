"""Offline integration demo through an actual MCP stdio client. No paid calls."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent


def sample(name):
    return json.loads((ROOT / "samples" / name).read_text(encoding="utf-8"))


async def main():
    env = dict(os.environ)
    # The demonstration never uses a live key, even if one is set in the shell.
    env["OPENAI_API_KEY"] = ""
    env["GEMINI_API_KEY"] = ""
    env["ANTHROPIC_API_KEY"] = ""
    env["SITE_CONTEXT_MODEL"] = ""
    env["SITE_CONTEXT_DB"] = str(ROOT / "runtime" / "demo.sqlite3")
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT), env=env)
    report = {"mode": "offline synthetic fixtures; no photo or audio inference", "results": {}}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            report["tools"] = [tool.name for tool in (await session.list_tools()).tools]

            async def call(name, arguments):
                response = await session.call_tool(name, arguments)
                if response.isError:
                    raise RuntimeError(f"MCP call failed: {name}: {response.content}")
                value = response.structuredContent
                if value is None:
                    value = json.loads(next(c.text for c in response.content if c.type == "text"))
                return value

            report["results"]["project"] = await call("import_project", {"project": sample("project.json")})
            report["results"]["delivery"] = await call("reconcile_delivery", {
                "project_id": "sample-alpha-v1", "shipment_id": "DEMO-DELIVERY-01", "observations": sample("observations.json")})
            assert report["results"]["delivery"]["status"] == "observed_match"
            report["results"]["meeting"] = await call("ingest_meeting", {"meeting": sample("meeting.json")})
            report["results"]["placement"] = await call("check_placement", {
                "project_id": "sample-alpha-v1", "observation": {"asset_id": "P-02", "purpose": "storage",
                "observed_location_id": "ZONE-B", "confidence": 1.0,
                "source": {"document_id": "demo.py", "locator": "simulated ZONE-B marker observation"}}})
            assert report["results"]["placement"]["status"] == "conflict"
            report["results"]["unknown"] = await call("find_decisions", {
                "project_id": "sample-alpha-v1", "asset_id": "UNSEEN-ASSET", "topic": "storage_location"})
            assert report["results"]["unknown"]["status"] == "unknown"
    output = ROOT / "runtime" / "demo-report.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("MCP demo passed: delivery match, project/meeting conflict, and honest unknown.")
    print(f"Report: {output}")
    print(f"Discovered {len(report['tools'])} MCP tools. No paid AI calls were made.")


if __name__ == "__main__":
    asyncio.run(main())
