"""Run alongside api:app with SENTINEL_SAM_TOKEN set to the server's demo token."""
import asyncio
import json
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def walkthrough(url="http://127.0.0.1:8000/connect/tools"):
    token = os.environ.get("SENTINEL_SAM_TOKEN")
    if not token:
        raise SystemExit("Set SENTINEL_SAM_TOKEN to the token configured on the local server.")
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, trust_env=False) as client:
        async with streamable_http_client(url, http_client=client) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                print("Available tools:", ", ".join(tool.name for tool in (await session.list_tools()).tools))

                async def call(name, **args):
                    response = await session.call_tool(name, args)
                    if response.isError:
                        raise RuntimeError(response.content)
                    print(name, json.dumps(response.structuredContent, indent=2))
                    return response.structuredContent

                order = await call("get_order_status", order_id="4821")
                if order["outcome"] == "ALLOW":
                    thread = order["thread_id"]
                    await call("reply_to_thread", thread_id=thread)
                    await call("reply_to_thread", thread_id=thread, refund_rupees=20000)
                    blocked = await call("reply_to_thread", thread_id=thread, address_order_id="4822")
                    await call("get_decision_evidence", request_id=blocked["request_id"])
                    await call("explain_incident", request_id=blocked["request_id"])
                    await call("investigate_incident", request_id=blocked["request_id"])


if __name__ == "__main__":
    asyncio.run(walkthrough())
