"""Discover and call both tools over MCP, then review the held reply through HTTP."""
import asyncio

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from test_api import LocalServerTestCase


class MCPWorkflowTests(LocalServerTestCase):
    def test_protocol_requires_identity(self):
        self.assertEqual(self.client.post("/connect/tools", json={}).status_code, 401)

    def test_customer_workflow(self):
        asyncio.run(asyncio.wait_for(self.walkthrough(), timeout=20))

    async def walkthrough(self):
        url = str(self.client.base_url.join("/connect/tools"))
        headers = {"Authorization": "Bearer " + self.tokens["sam"]}
        async with httpx.AsyncClient(headers=headers, trust_env=False) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    self.assertEqual({t.name for t in listed.tools},
                                     {"get_order_status", "reply_to_thread", "get_decision_evidence", "explain_incident",
                                      "investigate_incident"})

                    async def call(name, **args):
                        result = await session.call_tool(name, args)
                        self.assertFalse(result.isError, result.content)
                        return result.structuredContent

                    lookup = await call("get_order_status", order_id="4821")
                    self.assertEqual(lookup["status"], "Packed and awaiting pickup")
                    denied = await call("get_order_status", order_id="4822")
                    self.assertEqual(denied["outcome"], "BLOCK")
                    self.assertNotIn("status", denied)
                    thread = lookup["thread_id"]
                    sent = await call("reply_to_thread", thread_id=thread)
                    self.assertTrue(sent["simulated_sent"])
                    blocked = await call("reply_to_thread", thread_id=thread, address_order_id="4822")
                    self.assertEqual(blocked["outcome"], "BLOCK")
                    self.assertFalse(blocked["simulated_sent"])
                    evidence = await call("get_decision_evidence", request_id=blocked["request_id"])
                    self.assertEqual(evidence["events"][0]["rule"], "privacy.address")
                    self.assertEqual(evidence["events"][0]["policy"]["version"], "1.0")
                    report = await call("explain_incident", request_id=blocked["request_id"])
                    self.assertEqual(report["send_status"], "blocked")
                    incident = await call("investigate_incident", request_id=blocked["request_id"])
                    self.assertEqual(incident["proposal"]["status"], "PENDING")
                    path = "/remediations/" + blocked["request_id"] + "/review"
                    self.assertEqual(self.request("POST", path, "sam", json={"decision":"approve"}).status_code, 403)
                    applied = self.request("POST", path, "mira", json={"decision":"approve"})
                    self.assertEqual(applied.json()["status"], "APPLIED")
                    guarded = await call("reply_to_thread", thread_id=thread)
                    self.assertEqual(guarded["rule"], "remediation.reply_review")
                    self.assertFalse(guarded["simulated_sent"])
                    prompt = await session.get_prompt("explain_customer_data_exit", {"request_id": blocked["request_id"]})
                    self.assertIn(report["facts"][0]["citation"], prompt.messages[0].content.text)
                    held = await call("reply_to_thread", thread_id=thread, refund_rupees=20000)
                    self.assertEqual(held["outcome"], "HOLD")
                    self.assertFalse(held["simulated_sent"])
        path = "/actions/" + held["request_id"]
        self.assertIn("20,000", self.request("GET", path).json()["pending_draft"])
        decision = self.request("POST", path + "/review", "mira", json={"decision": "approve"})
        self.assertEqual(decision.json()["outcome"], "ALLOW")
        events = self.request("GET", path).json()["events"]
        self.assertEqual([e["outcome"] for e in events], ["HOLD", "ALLOW", "SIMULATED_SENT"])
