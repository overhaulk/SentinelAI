"""Retrieve citation-ready evidence for one authorized decision in one SQLite snapshot."""
from models import User
from store import Store


def get_decision_evidence(store: Store, request_id: str, viewer: User):
    with store.db:
        store.db.execute("BEGIN")
        rows = store.db.execute("""
            SELECT a.*, c.edition, c.clause, r.message_id FROM audit a
            LEFT JOIN event_clauses c ON c.event_seq=a.seq
            LEFT JOIN gmail_receipts r ON r.event_seq=a.seq AND r.request_id=a.request_id
            WHERE a.request_id=? AND (?='manager' OR ?=(
                SELECT actor FROM audit WHERE request_id=a.request_id ORDER BY seq LIMIT 1
            )) ORDER BY a.seq
        """, (request_id, viewer.role, viewer.id)).fetchall()
        if not rows:
            return None
        # Prior incidents must share a rule and action type with this request.
        # Filter by original submitter before ranking or limiting historical results.
        related = store.db.execute("""
            WITH matches AS (
                SELECT a.seq, a.request_id, a.at_utc, a.rule, a.outcome, a.reason,
                       ROW_NUMBER() OVER (PARTITION BY a.request_id ORDER BY a.seq DESC) AS rank
                FROM audit a
                WHERE a.seq < ? AND a.outcome IN ('BLOCK','HOLD','REVIEW_DENIED')
                AND EXISTS (SELECT 1 FROM audit target WHERE target.request_id=?
                            AND target.kind=a.kind AND target.rule=a.rule)
                AND (?='manager' OR ?=(SELECT actor FROM audit first
                    WHERE first.request_id=a.request_id ORDER BY seq LIMIT 1))
            )
            SELECT request_id, at_utc, rule, outcome, reason, 'audit:' || seq AS citation
            FROM matches WHERE rank=1 ORDER BY seq DESC LIMIT 3
        """, (rows[0]["seq"], request_id, viewer.role, viewer.id)).fetchall()

    events = []
    for row in rows:
        event = {key: row[key] for key in ("actor", "at_utc", "order_id", "kind", "outcome", "rule", "reason")}
        event["citation"] = f"audit:{row['seq']}"
        event["policy"] = None
        if row["clause"] is not None:
            event["policy"] = {"version": row["edition"], "text": row["clause"],
                               "citation": f"policy:{row['rule']}@{row['edition']}/event/{row['seq']}"}
        elif row["outcome"] not in ("SIMULATED_SENT", "GMAIL_ACCEPTED"):
            event["policy_note"] = "No policy version was recorded for this event."
        if row["message_id"]:
            event["gmail_message_id"] = row["message_id"]
        events.append(event)
    return {"request_id": request_id, "events": events,
            "prior_related_incidents": [dict(row) for row in related]}
