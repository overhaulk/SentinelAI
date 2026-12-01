"""Local SQLite decision ledger. Pending drafts are private review data."""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, replace
from uuid import uuid4

from models import Action, Decision, Order, Outcome, User
from policy import CLAUSES, POLICY_EDITION, evaluate_action
from session_risk import Window, demo_detector


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS reviews (
                id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
                preview TEXT NOT NULL, status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit (
                seq INTEGER PRIMARY KEY, at_utc TEXT DEFAULT CURRENT_TIMESTAMP,
                request_id TEXT, actor TEXT, order_id TEXT, kind TEXT,
                outcome TEXT, rule TEXT, reason TEXT
            );
            CREATE INDEX IF NOT EXISTS audit_request ON audit(request_id, seq);
            CREATE INDEX IF NOT EXISTS audit_actor_time ON audit(actor, at_utc);
            CREATE INDEX IF NOT EXISTS audit_rule_kind ON audit(rule, kind, seq);
            CREATE TABLE IF NOT EXISTS event_clauses (
                event_seq INTEGER PRIMARY KEY, edition TEXT NOT NULL, clause TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS session_signals (
                request_id TEXT PRIMARY KEY, evidence TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS text_signals (
                scan_id TEXT PRIMARY KEY, at_utc TEXT DEFAULT CURRENT_TIMESTAMP,
                actor TEXT NOT NULL, source TEXT NOT NULL, evidence TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS demo_shipments (
                order_id TEXT PRIMARY KEY, thread_id TEXT UNIQUE NOT NULL, status TEXT NOT NULL
            );
            INSERT OR IGNORE INTO demo_shipments VALUES
                ('4821','thread-4821','Packed and awaiting pickup'),
                ('4822','thread-4822','Shipped');
            CREATE TABLE IF NOT EXISTS simulated_gmail (
                request_id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, message TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gmail_receipts (
                event_seq INTEGER PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, message_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS remediation (
                request_id TEXT PRIMARY KEY, subject TEXT NOT NULL, evidence_seq INTEGER NOT NULL,
                proposed_by TEXT NOT NULL, proposed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'PENDING', reviewer TEXT, reviewed_at TEXT, expires_at TEXT
            );
            CREATE INDEX IF NOT EXISTS remediation_subject ON remediation(subject,status,expires_at);
        """)

    @contextmanager
    def transaction(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield

    def record(self, request_id, actor, action, outcome, rule, reason):
        event = self.db.execute(
            "INSERT INTO audit(request_id,actor,order_id,kind,outcome,rule,reason) VALUES(?,?,?,?,?,?,?)",
            (request_id, actor, action.order_id, action.kind, outcome, rule, reason),
        )
        if rule in CLAUSES:
            self.db.execute("INSERT INTO event_clauses VALUES(?,?,?)",
                            (event.lastrowid, POLICY_EDITION, CLAUSES[rule]))

    def evaluate(self, actor, action, orders):
        decision = evaluate_action(actor, action, orders)
        if decision.outcome == Outcome.ALLOW and action.kind == "reply":
            guard = self.db.execute("""
                SELECT request_id FROM remediation WHERE subject=? AND status='APPLIED'
                AND expires_at>CURRENT_TIMESTAMP ORDER BY expires_at DESC LIMIT 1
            """, (actor.id,)).fetchone()
            if guard:
                return Decision(Outcome.HOLD, "remediation.reply_review",
                                f"Temporary manager review required under incident {guard['request_id']}.")
        return decision

    def submit(self, actor: User, action: Action, orders: dict[str, Order]):
        request_id = uuid4().hex
        with self.transaction():
            decision = self.evaluate(actor, action, orders)
            if action.thread_id and decision.outcome != Outcome.BLOCK:
                shipment = self.db.execute(
                    "SELECT status FROM demo_shipments WHERE order_id=? AND thread_id=?",
                    (action.order_id, action.thread_id),
                ).fetchone()
                if shipment is None:
                    raise ValueError("Thread no longer matches this order.")
                action = replace(action, shipping_status=shipment["status"])
            if decision.outcome == Outcome.HOLD:
                self.db.execute(
                    "INSERT INTO reviews(id,actor,action,preview,status) VALUES(?,?,?,?,?)",
                    (request_id, actor.id, json.dumps(asdict(action)), action.preview(orders), "PENDING"),
                )
            self.record(request_id, actor.id, action, decision.outcome.value, decision.rule, decision.reason)
            # Only the initial audit event is a tool call. Reviews and delivery receipts
            # share its request ID and must not inflate the actor's activity count.
            counts = self.db.execute("""
                SELECT COUNT(*), COUNT(DISTINCT order_id), SUM(outcome='BLOCK')
                FROM audit a WHERE actor=? AND at_utc > datetime('now','-5 minutes')
                AND at_utc <= CURRENT_TIMESTAMP AND seq=(
                    SELECT MIN(seq) FROM audit WHERE request_id=a.request_id
                )
            """, (actor.id,)).fetchone()
            signal = demo_detector().score(Window(*counts))
            self.db.execute("INSERT INTO session_signals VALUES(?,?)", (request_id, json.dumps(signal)))
            if action.thread_id and decision.outcome == Outcome.ALLOW:
                self.send_simulated(request_id, actor.id, action, orders)
        return request_id, decision

    def send_simulated(self, request_id, actor_id, action, orders):
        """Write the simulated message and its receipt in the caller's transaction."""
        self.db.execute("INSERT INTO simulated_gmail VALUES(?,?,?)",
                        (request_id, action.thread_id, action.preview(orders)))
        self.record(request_id, actor_id, action, "SIMULATED_SENT", "gmail.simulated",
                    "Reply recorded in the simulated Gmail thread.")

    def record_gmail_acceptance(self, request_id, message_id):
        """Trusted connector hook after Gmail accepts a send. Never exposed as a user tool."""
        if not isinstance(message_id, str) or not message_id.strip():
            raise ValueError("Gmail message ID required.")
        with self.transaction():
            existing = self.db.execute("SELECT message_id FROM gmail_receipts WHERE request_id=?",
                                       (request_id,)).fetchone()
            if existing:
                if existing[0] != message_id:
                    raise ValueError("Conflicting Gmail message ID.")
                return
            first = self.db.execute("SELECT * FROM audit WHERE request_id=? ORDER BY seq LIMIT 1",
                                    (request_id,)).fetchone()
            if first is None or first["kind"] != "reply":
                raise ValueError("A recorded reply request is required.")
            receipt = self.db.execute("""
                INSERT INTO audit(request_id,actor,order_id,kind,outcome,rule,reason)
                VALUES(?,?,?,'reply','GMAIL_ACCEPTED','gmail.accepted','Gmail accepted the send.')
            """, (request_id, "gmail-connector", first["order_id"]))
            self.db.execute("INSERT INTO gmail_receipts VALUES(?,?,?)",
                            (receipt.lastrowid, request_id, message_id))

    def history(self):
        return self.db.execute("SELECT * FROM audit ORDER BY seq").fetchall()

    def inspect_request(self, request_id, viewer: User):
        """Read events and review state in one snapshot, scoped to this viewer."""
        rows = self.db.execute("""
            SELECT a.at_utc, a.actor, a.order_id, a.kind, a.outcome, a.rule, a.reason,
                   r.status, CASE WHEN r.status = 'PENDING' THEN r.preview END AS draft
            FROM audit AS a LEFT JOIN reviews AS r ON r.id = a.request_id
            WHERE a.request_id = ? AND (? = 'manager' OR ? = (
                SELECT actor FROM audit WHERE request_id = ? ORDER BY seq LIMIT 1
            ))
            ORDER BY a.seq
        """, (request_id, viewer.role, viewer.id, request_id)).fetchall()
        if not rows:
            return None
        first = rows[0]
        fields = ("at_utc", "actor", "order_id", "kind", "outcome", "rule", "reason")
        return {
            "request_id": request_id, "submitter": first["actor"],
            "outcome": first["outcome"] if first["status"] in (None, "PENDING") else first["status"],
            "pending_draft": first["draft"],
            "session_risk": self.session_risk(request_id),
            "events": [{field: row[field] for field in fields} for row in rows],
        }

    def session_risk(self, request_id):
        row = self.db.execute("SELECT evidence FROM session_signals WHERE request_id=?", (request_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def record_screen(self, actor, source, signal):
        scan_id = uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO text_signals(scan_id,actor,source,evidence) VALUES(?,?,?,?)",
                            (scan_id, actor, source, json.dumps(signal)))
        return scan_id

    def close(self):
        self.db.close()
