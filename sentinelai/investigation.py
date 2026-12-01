"""Bounded investigation and remediation workflow for the local support gateway."""
from evidence import get_decision_evidence
from explanation import explain_evidence


def investigate(store, request_id, viewer):
    evidence = get_decision_evidence(store, request_id, viewer)
    if evidence is None:
        return None
    first = evidence["events"][0]
    risk = store.session_risk(request_id)
    result = {
        "finding": explain_evidence(evidence),
        "events": evidence["events"],
        "related_incidents": evidence["prior_related_incidents"],
        "session_risk": risk,
        "recommendation": "No automatic policy change is proposed for this finding.",
        "proposal": None,
    }
    if (first["kind"] == "reply" and first["outcome"] == "BLOCK"
            and first["rule"] in ("privacy.recipient", "privacy.address")):
        result["recommendation"] = (
            f"Require manager approval for {first['actor']}'s otherwise permitted replies for 24 hours."
        )
        with store.transaction():
            store.db.execute("""
                INSERT INTO remediation(request_id,subject,evidence_seq,proposed_by)
                SELECT request_id,actor,seq,? FROM audit WHERE request_id=?
                ORDER BY seq LIMIT 1 ON CONFLICT(request_id) DO NOTHING
            """, (viewer.id, request_id))
            result["proposal"] = dict(store.db.execute(
                "SELECT * FROM remediation WHERE request_id=?", (request_id,)
            ).fetchone())
    elif risk and risk["flagged"]:
        result["recommendation"] = "Review the employee's recent tool volume and assignments before changing access."
    return result


def resolve_remediation(store, request_id, reviewer, approve):
    """Review the stored subject and cited event; write the disposition and guard atomically."""
    if reviewer.role != "manager":
        raise PermissionError("A manager must review remediation proposals.")
    with store.transaction():
        proposal = store.db.execute("SELECT * FROM remediation WHERE request_id=?", (request_id,)).fetchone()
        if proposal is None:
            raise LookupError("Proposal not found.")
        if reviewer.id == proposal["subject"]:
            raise PermissionError("A different manager must review this proposal.")
        if proposal["status"] != "PENDING":
            raise ValueError("Proposal has already been resolved.")
        if approve:
            evidence = store.db.execute("""
                SELECT 1 FROM audit WHERE seq=? AND request_id=? AND actor=? AND kind='reply'
                AND outcome='BLOCK' AND rule IN ('privacy.recipient','privacy.address')
            """, (proposal["evidence_seq"], request_id, proposal["subject"])).fetchone()
            if evidence is None:
                raise ValueError("The cited privacy block could not be verified.")
        status = "APPLIED" if approve else "DECLINED"
        store.db.execute("""
            UPDATE remediation SET status=?, reviewer=?, reviewed_at=CURRENT_TIMESTAMP,
                expires_at=CASE WHEN ? THEN datetime('now','+24 hours') END WHERE request_id=?
        """, (status, reviewer.id, approve, request_id))
        return dict(store.db.execute("SELECT * FROM remediation WHERE request_id=?", (request_id,)).fetchone())
