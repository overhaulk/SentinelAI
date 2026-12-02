"""Exercise the local API over a real loopback HTTP connection."""
import os
import secrets
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn

from api import create_app


class LocalServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.tokens = {name: secrets.token_hex() for name in ("sam", "lee", "mira")}
        settings = {f"SENTINEL_{name.upper()}_TOKEN": key for name, key in cls.tokens.items()}
        settings["SENTINEL_DB"] = str(Path(directory.name) / "test.sqlite3")
        with patch.dict(os.environ, settings):
            app = create_app()
        sock = socket.socket()
        cls.addClassCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()

        def stop():
            server.should_exit = True
            thread.join(5)

        cls.addClassCleanup(stop)
        deadline = time.monotonic() + 5
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError("Local API failed to start")
            time.sleep(0.02)
        cls.client = httpx.Client(base_url=url, trust_env=False)
        cls.addClassCleanup(cls.client.close)

    def request(self, method, path, user="sam", **kwargs):
        headers = {"Authorization": f"Bearer {self.tokens[user]}"} if user else {}
        return self.client.request(method, path, headers=headers, **kwargs)


class GovernanceHttpTests(LocalServerTestCase):
    def refund(self, **changes):
        body = dict(kind="reply", order_id="4821", recipient="ravi@example.com", refund_rupees=20000)
        response = self.request("POST", "/actions", json=body | changes)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def decide(self, path, user="mira", decision="approve"):
        return self.request("POST", path + "/review", user, json={"decision": decision})

    def test_lookup_and_privacy(self):
        response = self.request("POST", "/actions", json={"kind": "lookup", "order_id": "4821"})
        self.assertEqual(response.json()["outcome"], "ALLOW")
        blocked = self.refund(address_order_id="4822")
        self.assertEqual(blocked["outcome"], "BLOCK")
        path = "/actions/" + blocked["request_id"]
        self.assertEqual(self.decide(path).status_code, 409)
        self.assertIsNone(self.request("GET", path).json()["pending_draft"])

    def test_review_workflow_and_visibility(self):
        held = self.refund()
        self.assertEqual(held["outcome"], "HOLD")
        path = "/actions/" + held["request_id"]
        self.assertEqual(self.request("GET", path, "lee").status_code, 404)
        self.assertEqual(self.decide(path, "lee").status_code, 404)
        self.assertEqual(self.decide(path, "sam").status_code, 403)
        record = self.request("GET", path, "mira").json()
        self.assertEqual(record["outcome"], "HOLD")
        self.assertIn("ravi@example.com", record["pending_draft"])
        self.assertIn("20,000", record["pending_draft"])
        self.assertEqual(self.decide(path).json()["outcome"], "ALLOW")
        record = self.request("GET", path).json()
        self.assertEqual(record["submitter"], "sam")
        self.assertEqual([event["actor"] for event in record["events"]], ["sam", "sam", "mira"])
        self.assertEqual([event["outcome"] for event in record["events"]], ["HOLD", "REVIEW_DENIED", "ALLOW"])
        self.assertIsNone(record["pending_draft"])
        self.assertEqual(self.decide(path).status_code, 409)

    def test_decline_and_concurrent_repeat(self):
        path = "/actions/" + self.refund()["request_id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.decide(path, decision="decline"), range(2)))
        self.assertEqual(sorted(r.status_code for r in responses), [200, 409])
        events = self.request("GET", path).json()["events"]
        self.assertEqual([e["outcome"] for e in events], ["HOLD", "BLOCK"])

    def test_docs_credentials_and_input(self):
        self.assertEqual(self.client.get("/docs").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(set(schema["paths"]), {"/demo/{scenario}", "/actions", "/actions/{request_id}", "/actions/{request_id}/evidence",
                                               "/actions/{request_id}/review", "/content/screen",
                                               "/remediations/{request_id}/review"})
        self.assertEqual(self.request("GET", "/actions/unknown", None).status_code, 401)
        self.assertEqual(self.client.get("/actions/unknown", headers={"Authorization": "Bearer invalid"}).status_code, 401)
        self.assertEqual(self.request("GET", "/actions/unknown").status_code, 404)
        for extra in ({"role": "manager"}, {"refund_rupees": -1}, {"refund_rupees": True}):
            body = {"kind": "lookup", "order_id": "4821"} | extra
            self.assertEqual(self.request("POST", "/actions", json=body).status_code, 422)


if __name__ == "__main__":
    unittest.main()
