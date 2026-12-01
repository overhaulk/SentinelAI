import json

from models import Action, Decision, Order, Outcome, User
from store import Store


def review(store: Store, request_id: str, reviewer: User, users: dict[str, User],
           orders: dict[str, Order], *, approve: bool) -> Decision:
    """Resolve a pending snapshot once, using current trusted directory records."""
    with store.transaction():
        row = store.db.execute("SELECT * FROM reviews WHERE id=?", (request_id,)).fetchone()
        if row is None or row["status"] != "PENDING":
            raise ValueError("Request is missing or already resolved.")
        action = Action(**json.loads(row["action"]))
        if users.get(reviewer.id) != reviewer or reviewer.role != "manager" or reviewer.id == row["actor"]:
            decision = Decision(Outcome.BLOCK, "review.role", "Review requires an independent manager.")
            store.record(request_id, reviewer.id, action, "REVIEW_DENIED", decision.rule, decision.reason)
            return decision
        if not approve:
            decision = Decision(Outcome.BLOCK, "review.declined", "Manager declined the saved draft.")
        else:
            actor = users.get(row["actor"])
            if actor is None:
                decision = Decision(Outcome.BLOCK, "access.actor", "Original employee is no longer active.")
            else:
                decision = store.evaluate(actor, action, orders)
                if decision.outcome != Outcome.BLOCK and action.preview(orders) != row["preview"]:
                    decision = Decision(Outcome.BLOCK, "review.changed", "Draft changed. Submit it for a new review.")
                elif decision.outcome == Outcome.HOLD and decision.rule == "refund.manager":
                    decision = Decision(Outcome.ALLOW, "review.approved", "Manager approved the exact saved refund promise.")
                elif decision.outcome == Outcome.HOLD and decision.rule == "remediation.reply_review":
                    decision = Decision(Outcome.ALLOW, "review.reply_approved", "Manager approved the exact saved reply.")
        store.db.execute("UPDATE reviews SET status=? WHERE id=?", (decision.outcome.value, request_id))
        store.record(request_id, reviewer.id, action, decision.outcome.value, decision.rule, decision.reason)
        if action.thread_id and decision.outcome == Outcome.ALLOW:
            store.send_simulated(request_id, reviewer.id, action, orders)
        return decision
