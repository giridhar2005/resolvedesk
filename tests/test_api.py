"""Integration checks use the public API over loopback and an isolated SQLite file."""

import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path

from server import create_server


@contextmanager
def running_server(directory):
    app = create_server(port=0, runtime_dir=directory)
    worker = threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02})
    worker.start()
    try:
        yield app.server_port
    finally:
        app.shutdown()
        worker.join()
        app.server_close()


def request(port, path, payload=None, key=None, headers=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request_headers = {"Content-Type": "application/json"}
    if key is not None:
        request_headers["Idempotency-Key"] = key
    request_headers.update(headers or {})
    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as client:
        client.request("GET" if body is None else "POST", path, body, request_headers)
        response = client.getresponse()
        return response.status, json.loads(response.read())


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.db = self.directory / "resolvedesk.sqlite3"
        context = running_server(self.directory)
        self.port = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def state(self, port=None):
        status, body = request(port or self.port, "/api/state")
        self.assertEqual(status, 200)
        return body

    def triage(self, text="Where is the receipt for my last payment?"):
        status, body = request(self.port, "/api/triage", {"text": text})
        self.assertEqual(status, 201, body)
        return body["ticket"]

    def events(self, ticket):
        status, body = request(self.port, "/api/audit?ticket_id=" + ticket["id"])
        self.assertEqual(status, 200)
        self.assertTrue(all(e["ticket_id"] == ticket["id"] for e in body["events"]))
        return [e["type"] for e in body["events"]]

    def test_specialist_review_and_approval_are_distinct_transitions(self):
        ticket = self.triage("Please delete my personal data.")
        self.assertEqual(ticket["status"], "needs_human_review")
        path = "/api/tickets/" + ticket["id"]
        before = self.events(ticket)
        status, _ = request(self.port, path + "/approve", {"approver": "Alex"})
        self.assertEqual(status, 409)
        self.assertEqual(self.events(ticket), before)
        self.assertFalse(self.state()["mock_writes"])
        review = {"reviewer": "Priya", "note": "Privacy team checked the policy.", "expected_version": 1}
        status, body = request(self.port, path + "/review", review)
        self.assertEqual(status, 200)
        self.assertEqual(body["ticket"]["version"], 2)
        self.assertTrue(body["ticket"]["human_reviewed"])
        self.assertFalse(self.state()["mock_writes"])

        status, body = request(self.port, path + "/approve", {"approver": "Alex", "expected_version": 1})
        self.assertEqual((status, body["code"]), (409, "version_conflict"))
        status, body = request(self.port, path + "/approve", {"approver": "Alex", "expected_version": 2})
        self.assertEqual(status, 200)
        self.assertEqual(body["ticket"]["status"], "written_to_mock")
        self.assertEqual(body["mock_write"]["ticket_id"], ticket["id"])
        self.assertEqual(self.events(ticket)[-3:], ["human.review.completed", "approval.granted", "mock_ticket.written"])

    def test_rejected_draft_is_terminal_and_preserves_the_reason(self):
        ticket = self.triage()
        path = "/api/tickets/" + ticket["id"]
        decision = {"reviewer": "Lena", "reason": "Request needs a different reply."}
        status, body = request(self.port, path + "/reject", decision)
        self.assertEqual(status, 200)
        self.assertEqual(body["ticket"]["status"], "rejected")
        self.assertEqual(body["ticket"]["review_note"], decision["reason"])
        events = self.events(ticket)
        self.assertEqual(events[-1], "approval.rejected")
        self.assertEqual(request(self.port, path + "/reject", decision)[0], 409)
        self.assertEqual(request(self.port, path + "/approve", {"approver": "Lena"})[0], 409)
        self.assertEqual(self.events(ticket), events)
        self.assertFalse(self.state()["mock_writes"])

    def test_bad_requests_leave_no_ticket_or_audit_event(self):
        before = self.state()
        for payload in ({}, [], {"text": 123}, {"text": " "}, {"text": "x" * 4001}):
            with self.subTest(payload_type=type(payload).__name__):
                self.assertEqual(request(self.port, "/api/triage", payload)[0], 400)
        self.assertEqual(request(self.port, "/api/triage", {"text": "Invoice"}, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.state(), before)

    def test_replay_survives_reopen_and_key_cannot_mean_two_requests(self):
        payload = {"text": "Where can I find my billing receipt?"}
        first = request(self.port, "/api/triage", payload, key="client-42")
        self.assertEqual(first[0], 201)
        after_first = self.state()
        # A fresh server instance can recover the receipt from the existing database.
        with running_server(self.directory) as new_port:
            self.assertEqual(request(new_port, "/api/triage", payload, key="client-42"), first)
            status, error = request(new_port, "/api/triage", {"text": "Different question"}, key="client-42")
            self.assertEqual((status, error["code"]), (409, "idempotency_conflict"))
            self.assertEqual(self.state(new_port), after_first)

    def test_concurrent_approvals_allow_only_one_write(self):
        ticket = self.triage()
        path = "/api/tickets/" + ticket["id"] + "/approve"
        barrier = threading.Barrier(2)

        def approve(name):
            barrier.wait(timeout=5)
            return request(self.port, path, {"approver": name, "expected_version": ticket["version"]})

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, ("Ari", "Lea")))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        conflict = next(body for status, body in results if status == 409)
        self.assertEqual(conflict["code"], "version_conflict")
        writes = self.state()["mock_writes"]
        self.assertEqual([w["ticket_id"] for w in writes], [ticket["id"]])
        self.assertEqual(self.events(ticket).count("approval.granted"), 1)

    def test_interrupted_mock_write_rolls_back_and_retry_succeeds(self):
        ticket = self.triage()
        before = self.state()
        path = "/api/tickets/" + ticket["id"] + "/approve"
        payload = {"approver": "Alex", "expected_version": ticket["version"]}
        # Inject a storage failure after the handler appends its approval event.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TRIGGER simulate_write_failure BEFORE INSERT ON mock_writes
                          BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
        status, body = request(self.port, path, payload, key="retry-approval")
        self.assertEqual((status, body["code"]), (500, "storage_error"))
        self.assertEqual(self.state(), before)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER simulate_write_failure")
        success = request(self.port, path, payload, key="retry-approval")
        self.assertEqual(success[0], 200)
        self.assertEqual(request(self.port, path, payload, key="retry-approval"), success)
        self.assertEqual(len(self.state()["mock_writes"]), 1)
        self.assertEqual(self.events(ticket).count("approval.granted"), 1)

    def test_legacy_snapshot_migrates_once_and_keeps_audit_history(self):
        ticket = self.triage()
        request(self.port, "/api/tickets/" + ticket["id"] + "/approve", {"approver": "Ari"})
        current = self.state()
        snapshot = {k: current[k] for k in ("tickets", "audit", "mock_writes")}
        for row in snapshot["tickets"]:
            del row["version"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            with running_server(directory) as port:
                migrated = self.state(port)
                self.assertEqual(migrated["audit"], snapshot["audit"])
                self.assertEqual(migrated["mock_writes"], snapshot["mock_writes"])
                self.assertEqual(len(migrated["mock_writes"]), 1)
                self.assertEqual([dict(r, version=1) for r in snapshot["tickets"]], migrated["tickets"])
            with running_server(directory) as port:
                self.assertEqual(self.state(port), migrated)

    def test_audit_history_rejects_destructive_sql(self):
        with closing(sqlite3.connect(self.db)) as db:
            for query in ("UPDATE audit_events SET event_type='redacted'", "DELETE FROM audit_events"):
                with self.subTest(query=query), self.assertRaises(sqlite3.IntegrityError):
                    with db:
                        db.execute(query)
        self.assertTrue(self.state()["audit"])
