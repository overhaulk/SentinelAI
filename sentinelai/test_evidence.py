from contextlib import closing
from unittest.mock import patch

from demo import fixtures
from evidence import get_decision_evidence
from models import Action
from store import Store
from test_api import LocalServerTestCase


class EvidenceTests(LocalServerTestCase):
    def test_exact_clause_and_visibility_of_related_incidents(self):
        def blocked(user, order, email):
            response = self.request("POST", "/actions", user, json={
                "kind": "reply", "order_id": order, "recipient": email
            })
            self.assertEqual(response.json()["outcome"], "BLOCK")
            return response.json()["request_id"]

        prior = blocked("sam", "4821", "wrong@example.com")
        private = blocked("lee", "4822", "other@example.com")
        target = blocked("sam", "4821", "another@example.com")
        later = blocked("sam", "4821", "later@example.com")
        path = f"/actions/{target}/evidence"
        result = self.request("GET", path).json()
        event, = result["events"]
        self.assertEqual(event["rule"], "privacy.recipient")
        self.assertIn("verified email", event["policy"]["text"])
        self.assertTrue(event["citation"].startswith("audit:"))
        visible = [r["request_id"] for r in result["prior_related_incidents"]]
        self.assertIn(prior, visible)
        self.assertNotIn(private, visible)
        self.assertNotIn(later, visible)
        self.assertNotIn("wrong@example.com", str(result))
        manager = self.request("GET", path, "mira").json()
        self.assertIn(private, [r["request_id"] for r in manager["prior_related_incidents"]])
        self.assertEqual(self.request("GET", path, "lee").status_code, 404)
        self.assertEqual(self.request("GET", path, None).status_code, 401)

    def test_policy_revision_and_legacy_audit(self):
        users, orders = fixtures()
        with closing(Store(":memory:")) as store:
            action = Action("reply", "4821", "wrong@example.com")
            original, _ = store.submit(users["sam"], action, orders)
            with patch("store.POLICY_EDITION", "2.0"), patch.dict("store.CLAUSES", {"privacy.recipient": "Updated clause"}):
                updated, _ = store.submit(users["sam"], action, orders)
            old = get_decision_evidence(store, original, users["sam"])["events"][0]
            new = get_decision_evidence(store, updated, users["sam"])["events"][0]
            self.assertEqual(old["policy"]["version"], "1.0")
            self.assertIn("verified email", old["policy"]["text"])
            self.assertEqual(new["policy"]["version"], "2.0")
            self.assertEqual(new["policy"]["text"], "Updated clause")
            with store.transaction():
                store.db.execute("""INSERT INTO audit(request_id,actor,order_id,kind,outcome,rule,reason)
                    VALUES('legacy','sam','4821','reply','BLOCK','privacy.recipient','Recipient mismatch')""")
            legacy = get_decision_evidence(store, "legacy", users["sam"])["events"][0]
            self.assertIsNone(legacy["policy"])
            self.assertIn("No policy version", legacy["policy_note"])
