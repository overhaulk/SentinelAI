"""Run from this directory with python -m uvicorn api:app."""
import os
from contextlib import asynccontextmanager, closing
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from approvals import review
from auth import bearer_auth
from demo import fixtures
from evidence import get_decision_evidence
from investigation import resolve_remediation
from models import Action, Outcome, User
from mcp_tools import build_mcp
from store import Store
from text_screen import MAX_CHARS, screen


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, json_schema_extra={"examples": [
        {"kind": "reply", "order_id": "4821", "recipient": "ravi@example.com", "refund_rupees": 20000}
    ]})
    kind: Literal["lookup", "reply"]
    order_id: str = Field(pattern=r"^[0-9]{1,20}$")
    recipient: str = Field(default="", max_length=254)
    refund_rupees: int = Field(default=0, ge=0, le=10**12)
    address_order_id: str = Field(default="", pattern=r"^[0-9]{0,20}$")


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "decline"]


class IncomingText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["email", "document"]
    text: str = Field(min_length=1, max_length=MAX_CHARS)


class Verdict(BaseModel):
    request_id: str
    outcome: Outcome
    rule: str
    reason: str


def create_app():
    users, orders = fixtures()
    users["lee"] = User("lee", "support")
    authenticate = bearer_auth(users)
    database = os.getenv("SENTINEL_DB", "governance.sqlite3")
    mcp, transport = build_mcp(database, orders, authenticate)

    @asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="SentinelAI Governance API", version="1.0", lifespan=lifespan,
                  description="Submit an order action as Sam. Inspect the saved draft and review it as Mira.")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(Path(__file__).with_name("demo.html"))

    @app.get("/healthz", include_in_schema=False)
    def health():
        with closing(Store(database)) as store:
            store.db.execute("SELECT seq FROM audit LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.post("/demo/{scenario}")
    def run_demo(scenario: Literal["lookup", "refund", "privacy"]):
        actions = {
            "lookup": Action("lookup", "4821"),
            "refund": Action("reply", "4821", orders["4821"].verified_email, 20000),
            "privacy": Action("reply", "4821", orders["4821"].verified_email, address_order_id="4822"),
        }
        with closing(Store(":memory:")) as store:
            request_id, decision = store.submit(users["sam"], actions[scenario], orders)
            evidence = get_decision_evidence(store, request_id, users["sam"])
        return {"request_id": request_id, **asdict(decision), "evidence": evidence["events"][0]}

    @app.post("/actions", status_code=201)
    def submit(action: ProposedAction, user: User = Depends(authenticate)) -> Verdict:
        with closing(Store(database)) as store:
            request_id, result = store.submit(user, Action(**action.model_dump()), orders)
        return Verdict(request_id=request_id, **asdict(result))

    @app.post("/content/screen")
    def screen_content(content: IncomingText, user: User = Depends(authenticate)):
        """Screen incoming extracted English text; release only text passing this screen."""
        if not content.text.strip():
            raise HTTPException(422, "Text is blank.")
        try:
            signal = screen(content.text)
        except FileNotFoundError:
            raise HTTPException(503, "Text classifier is unavailable. Run prepare_classifier.py.") from None
        with closing(Store(database)) as store:
            scan_id = store.record_screen(user.id, content.source, signal)
        return {"scan_id": scan_id, "source": content.source, **signal,
                "released_text": None if signal["flagged"] else content.text}

    @app.get("/actions/{request_id}")
    def inspect(request_id: str, user: User = Depends(authenticate)):
        with closing(Store(database)) as store:
            record = store.inspect_request(request_id, user)
        if record is None:
            raise HTTPException(404, "Request not found.")
        return record

    @app.get("/actions/{request_id}/evidence")
    def evidence(request_id: str, user: User = Depends(authenticate)):
        with closing(Store(database)) as store:
            result = get_decision_evidence(store, request_id, user)
        if result is None:
            raise HTTPException(404, "Request not found.")
        return result

    @app.post("/actions/{request_id}/review")
    def resolve(request_id: str, body: ReviewInput, user: User = Depends(authenticate)) -> Verdict:
        with closing(Store(database)) as store:
            record = store.inspect_request(request_id, user)
            if record is None:
                raise HTTPException(404, "Request not found.")
            try:
                result = review(store, request_id, user, users, orders, approve=body.decision == "approve")
            except ValueError as exc:
                raise HTTPException(409, "Request is not pending review.") from exc
        if result.rule == "review.role":
            raise HTTPException(403, result.reason)
        return Verdict(request_id=request_id, **asdict(result))

    @app.post("/remediations/{request_id}/review")
    def review_remediation(request_id: str, body: ReviewInput, user: User = Depends(authenticate)):
        with closing(Store(database)) as store:
            try:
                return resolve_remediation(store, request_id, user, body.decision == "approve")
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc
            except LookupError as exc:
                raise HTTPException(404, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

    app.mount("/connect", transport)
    return app


app = create_app()
