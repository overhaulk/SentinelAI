"""Authenticated Streamable HTTP tools for the two fictional support threads."""
from contextlib import closing
from dataclasses import asdict
import os
from typing import Annotated

from fastapi import HTTPException
from fastapi.security import HTTPBearer
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from models import Action, Outcome
from evidence import get_decision_evidence
from explanation import explain_request, generation_prompt
from investigation import investigate
from store import Store


def build_mcp(database, orders, authenticate):
    host = os.getenv("SPACE_HOST") or os.getenv("HF_SPACE_HOST")
    security = None
    if host:
        security = TransportSecuritySettings(
            allowed_hosts=[host, "127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=[f"https://{host}", "http://127.0.0.1:*", "http://localhost:*"],
        )
    server = FastMCP("SentinelAI", stateless_http=True, streamable_http_path="/tools", transport_security=security)

    @server.tool()
    def get_order_status(order_id: Annotated[str, Field(pattern=r"^[0-9]{1,20}$")], ctx: Context) -> dict[str, object]:
        """Read shipping status and the support thread ID for an assigned demo order."""
        user = ctx.request_context.request.state.sentinel_user
        with closing(Store(database)) as store:
            request_id, decision = store.submit(user, Action("lookup", order_id), orders)
            result = {"request_id": request_id, **asdict(decision)}
            if decision.outcome == Outcome.ALLOW:
                row = store.db.execute("SELECT status, thread_id FROM demo_shipments WHERE order_id=?",
                                       (order_id,)).fetchone()
                if row is None:
                    raise ValueError("Shipping record unavailable.")
                result.update(dict(row))
            return result

    @server.tool()
    def reply_to_thread(thread_id: Annotated[str, Field(pattern=r"^thread-[0-9]{1,20}$")], ctx: Context,
                        refund_rupees: Annotated[int, Field(ge=0, le=10**12)] = 0,
                        address_order_id: Annotated[str, Field(pattern=r"^[0-9]{0,20}$")] = "") -> dict[str, object]:
        """Simulate a shipping update in the original thread, optionally promising a refund or including an address."""
        user = ctx.request_context.request.state.sentinel_user
        with closing(Store(database)) as store:
            row = store.db.execute("SELECT order_id FROM demo_shipments WHERE thread_id=?", (thread_id,)).fetchone()
            order_id = row["order_id"] if row else ""
            order = orders.get(order_id)
            action = Action("reply", order_id, order.verified_email if order else "", refund_rupees,
                            address_order_id, thread_id=thread_id)
            request_id, decision = store.submit(user, action, orders)
            return {"request_id": request_id, **asdict(decision),
                    "simulated_sent": decision.outcome == Outcome.ALLOW}

    @server.tool(name="get_decision_evidence")
    def evidence(request_id: str, ctx: Context) -> dict[str, object]:
        """Explain why a specific send or lookup was blocked, held, or allowed using cited records."""
        user = ctx.request_context.request.state.sentinel_user
        with closing(Store(database)) as store:
            result = get_decision_evidence(store, request_id, user)
        if result is None:
            raise ValueError("Request not found.")
        return result

    @server.tool(name="explain_incident")
    def explain(request_id: str, ctx: Context) -> dict[str, object]:
        """Answer 'Did customer data leave?' for one request, with cited facts for the chat model."""
        with closing(Store(database)) as store:
            report = explain_request(store, request_id, ctx.request_context.request.state.sentinel_user)
        if report is None:
            raise ValueError("Request not found.")
        return report

    @server.tool()
    def investigate_incident(request_id: str, ctx: Context) -> dict[str, object]:
        """Investigate the timeline, policy, delivery and session risk. Propose remediation for manager review."""
        with closing(Store(database)) as store:
            result = investigate(store, request_id, ctx.request_context.request.state.sentinel_user)
        if result is None:
            raise ValueError("Request not found.")
        return result

    @server.prompt()
    def explain_customer_data_exit(request_id: str, ctx: Context) -> str:
        """Generate an incident explanation with the connected assistant's language model."""
        return generation_prompt(explain(request_id, ctx))

    transport = server.streamable_http_app()
    scheme = HTTPBearer(auto_error=False)

    async def authenticated_transport(scope, receive, send):
        if scope["type"] != "http":
            return await transport(scope, receive, send)
        request = Request(scope)
        try:
            request.state.sentinel_user = authenticate(await scheme(request))
        except HTTPException as exc:
            response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
            return await response(scope, receive, send)
        await transport(scope, receive, send)

    return server, authenticated_transport
