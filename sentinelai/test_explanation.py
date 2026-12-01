import unittest

from approvals import review
from demo import fixtures
from explanation import explain_request
from models import Action, User
from store import Store


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.users, self.orders = fixtures()
        self.sam = self.users["sam"]

    def submit(self, **kwargs):
        action = Action("reply", "4821", "ravi@example.com", **kwargs)
        return self.store.submit(self.sam, action, self.orders)[0]

    def report(self, key):
        return explain_request(self.store, key, self.sam)

    def test_approval_and_receipt_are_distinct(self):
        key = self.submit(refund_rupees=20000)
        self.assertEqual(self.report(key)["send_status"], "held")
        review(self.store, key, self.users["mira"], self.users, self.orders, approve=True)
        self.assertEqual(self.report(key)["send_status"], "unconfirmed")
        self.store.record_gmail_acceptance(key, "fixture-provider-id")
        self.store.record_gmail_acceptance(key, "fixture-provider-id")
        report = self.report(key)
        self.assertEqual(report["send_status"], "gmail_accepted")
        self.assertEqual(report["facts"][0]["citation"], f"audit:{self.store.history()[-1]['seq']}")
        self.assertEqual(len(self.store.history()), 3)

    def test_block_simulation_and_access(self):
        blocked = self.submit(address_order_id="4822")
        simulated = self.submit(thread_id="thread-4821")
        self.assertEqual(self.report(blocked)["send_status"], "blocked")
        self.assertEqual(self.report(simulated)["send_status"], "simulated_send")
        self.assertIsNone(explain_request(self.store, blocked, User("lee", "support")))

    def test_lookup_and_missing_receipt(self):
        key, _ = self.store.submit(self.sam, Action("lookup", "4821"), self.orders)
        self.assertEqual(self.report(key)["send_status"], "no_send_requested")
        key = self.submit()
        with self.store.transaction():
            self.store.record(key, "sam", Action("reply", "4821"), "GMAIL_ACCEPTED", "gmail.accepted", "No receipt")
        self.assertEqual(self.report(key)["send_status"], "unconfirmed")
