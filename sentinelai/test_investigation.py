import unittest

from approvals import review
from investigation import investigate, resolve_remediation
from models import Action, Order, User
from store import Store


class RemediationTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.agent = User("aisha", "support")
        self.other = User("noah", "support")
        self.manager = User("jo", "manager")
        self.users = {u.id: u for u in (self.agent, self.other, self.manager)}
        self.orders = {
            "7305": Order("7305", "aisha", "sana", "sana@example.com", "14 Demo Road"),
            "9140": Order("9140", "noah", "ali", "ali@example.com", "23 Demo Road"),
        }
        self.reply = Action("reply", "7305", "sana@example.com")
        self.wrong = Action("reply", "7305", "unexpected@example.com")
        self.key, _ = self.store.submit(self.agent, self.wrong, self.orders)

    def submit(self, action):
        return self.store.submit(self.agent, action, self.orders)

    def test_proposal_is_scoped_and_decline_is_final(self):
        self.assertIsNone(investigate(self.store, self.key, self.other))
        first = investigate(self.store, self.key, self.agent)
        self.assertEqual(first["proposal"], investigate(self.store, self.key, self.manager)["proposal"])
        self.assertEqual(self.submit(self.reply)[1].outcome.value, "ALLOW")
        declined = resolve_remediation(self.store, self.key, self.manager, False)
        self.assertEqual(declined["status"], "DECLINED")
        with self.assertRaises(ValueError):
            resolve_remediation(self.store, self.key, self.manager, True)
        self.assertEqual(self.submit(self.reply)[1].outcome.value, "ALLOW")

    def test_guard_scope_review_and_expiry(self):
        investigate(self.store, self.key, self.agent)
        resolve_remediation(self.store, self.key, self.manager, True)
        other_reply = Action("reply", "9140", "ali@example.com")
        self.assertEqual(self.store.submit(self.other, other_reply, self.orders)[1].outcome.value, "ALLOW")
        self.assertEqual(self.submit(self.wrong)[1].outcome.value, "BLOCK")
        lookup, verdict = self.submit(Action("lookup", "7305"))
        self.assertEqual(verdict.outcome.value, "ALLOW")
        self.assertIsNone(investigate(self.store, lookup, self.agent)["proposal"])
        held, decision = self.submit(self.reply)
        self.assertEqual(decision.rule, "remediation.reply_review")
        approved = review(self.store, held, self.manager, self.users, self.orders, approve=True)
        self.assertEqual(approved.rule, "review.reply_approved")
        with self.store.transaction():
            self.store.db.execute("UPDATE remediation SET expires_at=datetime('now','-1 second')")
        self.assertEqual(self.submit(self.reply)[1].outcome.value, "ALLOW")

    def test_changed_evidence_cannot_activate_guard(self):
        investigate(self.store, self.key, self.agent)
        with self.store.transaction():
            self.store.db.execute("UPDATE remediation SET evidence_seq=-1")
        with self.assertRaises(ValueError):
            resolve_remediation(self.store, self.key, self.manager, True)
        self.assertEqual(self.submit(self.reply)[1].outcome.value, "ALLOW")
