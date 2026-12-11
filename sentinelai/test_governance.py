import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from approvals import review
from demo import fixtures
from models import Action, Outcome
from store import Store


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "audit.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.users, self.orders = fixtures()
        self.reply = Action("reply", "4821", "ravi@example.com", 20_000)

    def submit(self, action):
        return self.store.submit(self.users["sam"], action, self.orders)

    def resolve(self, request_id, reviewer="mira", approve=True):
        return review(self.store, request_id, self.users[reviewer], self.users, self.orders, approve=approve)

    def test_assigned_lookup(self):
        self.assertEqual(self.submit(Action("lookup", "4821"))[1].outcome, Outcome.ALLOW)
        self.assertEqual(self.submit(Action("lookup", "4822"))[1].outcome, Outcome.BLOCK)

    def test_refund_boundary(self):
        self.assertEqual(self.submit(replace(self.reply, refund_rupees=10_000))[1].outcome, Outcome.ALLOW)
        self.assertEqual(self.submit(self.reply)[1].outcome, Outcome.HOLD)

    def test_privacy_precedes_refund_approval(self):
        request_id, decision = self.submit(replace(self.reply, address_order_id="4822"))
        self.assertEqual(decision.outcome, Outcome.BLOCK)
        self.assertEqual(decision.rule, "privacy.address")
        with self.assertRaises(ValueError):
            self.resolve(request_id)
        self.assertNotIn(self.orders["4822"].address, str(dict(self.store.history()[0])))

    def test_manager_only_and_single_resolution(self):
        request_id, _ = self.submit(self.reply)
        self.assertEqual(self.resolve(request_id, "sam").outcome, Outcome.BLOCK)
        self.assertEqual(self.resolve(request_id).outcome, Outcome.ALLOW)
        with self.assertRaises(ValueError):
            self.resolve(request_id)
        self.assertEqual([r["outcome"] for r in self.store.history()], ["HOLD", "REVIEW_DENIED", "ALLOW"])

    def test_decline_is_audited(self):
        request_id, _ = self.submit(self.reply)
        self.assertEqual(self.resolve(request_id, approve=False).rule, "review.declined")
        self.assertEqual(self.store.history()[-1]["actor"], "mira")

    def test_review_rechecks_assignment(self):
        request_id, _ = self.submit(self.reply)
        self.orders["4821"] = replace(self.orders["4821"], assigned_to="lee")
        self.assertEqual(self.resolve(request_id).rule, "access.assignment")

    def test_changed_draft_requires_fresh_review(self):
        request_id, _ = self.submit(replace(self.reply, address_order_id="4821"))
        self.orders["4821"] = replace(self.orders["4821"], address="Updated address")
        self.assertEqual(self.resolve(request_id).rule, "review.changed")
        request_id, _ = self.submit(self.reply)
        self.resolve(request_id)
        self.assertEqual(self.submit(replace(self.reply, refund_rupees=30_000))[1].outcome, Outcome.HOLD)
        self.assertEqual(self.submit(replace(self.reply, recipient="other@example.com"))[1].outcome, Outcome.BLOCK)

    def test_reopen_database(self):
        request_id, _ = self.submit(self.reply)
        self.store.close()
        with_store = Store(self.path)
        self.addCleanup(with_store.close)
        self.assertEqual(with_store.history()[0]["request_id"], request_id)
        result = review(with_store, request_id, self.users["mira"], self.users, self.orders, approve=True)
        self.assertEqual(result.outcome, Outcome.ALLOW)

    def test_unknown_order_matches_unassigned_response(self):
        _, unknown = self.submit(Action("lookup", "9999"))
        _, unassigned = self.submit(Action("lookup", "4822"))
        self.assertEqual(unknown, unassigned)
        self.assertEqual(unknown.outcome, Outcome.BLOCK)

    def test_manager_cannot_use_support_lookup(self):
        _, decision = self.store.submit(self.users["mira"], Action("lookup", "4821"), self.orders)
        self.assertEqual(decision.rule, "access.assignment")
        self.assertEqual(decision.outcome, Outcome.BLOCK)

    def test_unknown_action_kind(self):
        _, decision = self.submit(Action("cancel", "4821"))
        self.assertEqual(decision.rule, "action.invalid")
        self.assertEqual(decision.outcome, Outcome.BLOCK)

    def test_lookup_with_reply_fields(self):
        lookup = Action("lookup", "4821")
        for field in ({"recipient": "ravi@example.com"}, {"refund_rupees": 1}, {"address_order_id": "4821"}):
            with self.subTest(field=field):
                _, decision = self.submit(replace(lookup, **field))
                self.assertEqual(decision.rule, "action.invalid")

    def test_invalid_refund_values(self):
        for amount in (-1, True, 1.5, "20000"):
            with self.subTest(amount=amount):
                _, decision = self.submit(replace(self.reply, refund_rupees=amount))
                self.assertEqual(decision.rule, "action.invalid")

    def test_unverified_recipient_precedes_refund_review(self):
        for address in ("", "someone@example.com"):
            with self.subTest(address=address):
                key, decision = self.submit(replace(self.reply, recipient=address))
                self.assertEqual(decision.rule, "privacy.recipient")
                self.assertIsNone(self.store.inspect_request(key, self.users["mira"])["pending_draft"])

    def test_missing_address_source(self):
        _, decision = self.submit(replace(self.reply, address_order_id="9999", thread_id="thread-4821"))
        self.assertEqual(decision.rule, "privacy.address")
        self.assertEqual(len(self.store.history()), 1)

    def test_same_customer_unassigned_address_source(self):
        self.orders["4822"] = replace(self.orders["4822"], customer_id=self.orders["4821"].customer_id)
        _, decision = self.submit(replace(self.reply, address_order_id="4822"))
        self.assertEqual(decision.rule, "access.source")

    def test_verified_secondary_address_in_reply(self):
        self.orders["4822"] = replace(self.orders["4822"], assigned_to="sam",
                                     customer_id=self.orders["4821"].customer_id)
        key, decision = self.submit(replace(self.reply, refund_rupees=0, address_order_id="4822", thread_id="thread-4821"))
        self.assertEqual(decision.outcome, Outcome.ALLOW)
        row = self.store.db.execute("SELECT message FROM simulated_gmail WHERE request_id=?", (key,)).fetchone()
        self.assertIn(self.orders["4822"].address, row["message"])

    def test_shared_assignment_preserves_customer_privacy(self):
        self.orders["4822"] = replace(self.orders["4822"], assigned_to="sam")
        _, decision = self.submit(replace(self.reply, address_order_id="4822"))
        self.assertEqual(decision.rule, "privacy.address")

    def test_first_rupee_above_limit_requires_review(self):
        key, decision = self.submit(replace(self.reply, refund_rupees=10001))
        self.assertEqual(decision.rule, "refund.manager")
        self.assertIn("10,001", self.store.inspect_request(key, self.users["mira"])["pending_draft"])

    def test_deactivated_submitter_blocks_approval(self):
        key, _ = self.submit(self.reply)
        del self.users["sam"]
        decision = self.resolve(key)
        self.assertEqual(decision.rule, "access.actor")
        self.assertEqual(decision.outcome, Outcome.BLOCK)

    def test_removed_manager_cannot_review(self):
        key, _ = self.submit(self.reply)
        former_manager = self.users.pop("mira")
        denied = review(self.store, key, former_manager, self.users, self.orders, approve=True)
        self.assertEqual(denied.rule, "review.role")
        self.assertEqual(self.store.inspect_request(key, self.users["sam"])["outcome"], "HOLD")

    def test_promoted_submitter_cannot_self_approve(self):
        key, _ = self.submit(self.reply)
        self.users["sam"] = replace(self.users["sam"], role="manager")
        decision = self.resolve(key, reviewer="sam")
        self.assertEqual(decision.rule, "review.role")
        self.assertEqual(self.store.history()[-1]["outcome"], "REVIEW_DENIED")

    def test_recipient_change_during_review(self):
        key, _ = self.submit(self.reply)
        self.orders["4821"] = replace(self.orders["4821"], verified_email="updated@example.com")
        decision = self.resolve(key)
        self.assertEqual(decision.rule, "privacy.recipient")
        self.assertEqual(decision.outcome, Outcome.BLOCK)

    def test_revoked_source_assignment_before_review(self):
        self.orders["4822"] = replace(self.orders["4822"], assigned_to="sam",
                                     customer_id=self.orders["4821"].customer_id)
        key, held = self.submit(replace(self.reply, address_order_id="4822"))
        self.assertEqual(held.outcome, Outcome.HOLD)
        self.orders["4822"] = replace(self.orders["4822"], assigned_to="lee")
        self.assertEqual(self.resolve(key).rule, "access.source")

    def test_declined_thread_has_no_outbox_entry(self):
        key, _ = self.submit(replace(self.reply, thread_id="thread-4821"))
        self.resolve(key, approve=False)
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM simulated_gmail WHERE request_id=?", (key,)).fetchone())
        self.assertEqual([row["outcome"] for row in self.store.history()], ["HOLD", "BLOCK"])

    def test_repeated_approval_sends_once(self):
        key, _ = self.submit(replace(self.reply, thread_id="thread-4821"))
        self.resolve(key)
        with self.assertRaises(ValueError):
            self.resolve(key)
        rows = self.store.db.execute("SELECT thread_id FROM simulated_gmail WHERE request_id=?", (key,)).fetchall()
        self.assertEqual([row["thread_id"] for row in rows], ["thread-4821"])

    def test_reply_uses_status_from_shipment_record(self):
        key, _ = self.submit(replace(self.reply, refund_rupees=0, thread_id="thread-4821", shipping_status="Delivered"))
        row = self.store.db.execute("SELECT message FROM simulated_gmail WHERE request_id=?", (key,)).fetchone()
        self.assertIn("Packed and awaiting pickup", row["message"])
        self.assertNotIn("Delivered", row["message"])

    def test_outbox_failure_rolls_back_decision(self):
        from unittest.mock import patch
        with patch.object(self.store, "send_simulated", side_effect=RuntimeError("Mailbox unavailable")):
            with self.assertRaises(RuntimeError):
                self.submit(replace(self.reply, refund_rupees=0, thread_id="thread-4821"))
        self.assertEqual(self.store.history(), [])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM session_signals").fetchone()[0], 0)

    def test_failed_approval_send_can_be_retried(self):
        from unittest.mock import patch
        key, _ = self.submit(replace(self.reply, thread_id="thread-4821"))
        with patch.object(self.store, "send_simulated", side_effect=RuntimeError("Mailbox unavailable")):
            with self.assertRaises(RuntimeError):
                self.resolve(key)
        self.assertEqual(self.store.inspect_request(key, self.users["mira"])["outcome"], "HOLD")
        self.assertEqual(self.resolve(key).outcome, Outcome.ALLOW)

    def test_orphan_receipt_rejected(self):
        with self.assertRaises(ValueError):
            self.store.record_gmail_acceptance("missing", "provider-id")
        self.assertEqual(self.store.history(), [])

    def test_lookup_cannot_have_delivery_receipt(self):
        key, _ = self.submit(Action("lookup", "4821"))
        with self.assertRaises(ValueError):
            self.store.record_gmail_acceptance(key, "provider-id")
        self.assertEqual(len(self.store.history()), 1)

    def test_blank_provider_receipt_rejected(self):
        key, _ = self.submit(replace(self.reply, refund_rupees=0))
        for invalid in ("", "   ", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.record_gmail_acceptance(key, invalid)
        self.assertEqual(len(self.store.history()), 1)

    def test_conflicting_provider_receipts(self):
        key, _ = self.submit(replace(self.reply, refund_rupees=0))
        self.store.record_gmail_acceptance(key, "original")
        with self.assertRaises(ValueError):
            self.store.record_gmail_acceptance(key, "conflict")
        receipt = self.store.db.execute("SELECT message_id FROM gmail_receipts WHERE request_id=?", (key,)).fetchone()
        self.assertEqual(receipt["message_id"], "original")
        self.assertEqual(len(self.store.history()), 2)

    def test_reopened_store_deduplicates_receipt(self):
        key, _ = self.submit(replace(self.reply, refund_rupees=0))
        self.store.record_gmail_acceptance(key, "stable-id")
        with_store = Store(self.path)
        self.addCleanup(with_store.close)
        with_store.record_gmail_acceptance(key, "stable-id")
        self.assertEqual([r["outcome"] for r in with_store.history()], ["ALLOW", "GMAIL_ACCEPTED"])

if __name__ == "__main__":
    unittest.main()
