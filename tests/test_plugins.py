"""Verify plugin registration and the API path through injected adapters."""

import json
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection

from plugins import PluginRegistry
from server import (
    KeywordKnowledgePlugin,
    LocalMockDestinationPlugin,
    RuleClassifierPlugin,
    classify_ticket,
    create_server,
)


class CountingClassifier:
    name = "counting_rules"
    version = "test"
    description = "Counts classifier calls in a test."

    def __init__(self):
        self.calls = 0

    def classify(self, ticket_text):
        self.calls += 1
        return classify_ticket(ticket_text)


class CountingDestination:
    name = "counting_mock"
    version = "test"
    description = "Counts approved mock writes in a test."

    def __init__(self):
        self.calls = 0

    def write(self, work, entry):
        self.calls += 1
        work.append_write(entry)


class PluginIntegrationTests(unittest.TestCase):
    def test_injected_plugins_run_in_triage_and_approved_write(self):
        with tempfile.TemporaryDirectory() as runtime_dir:
            classifier = CountingClassifier()
            destination = CountingDestination()
            registry = PluginRegistry(classifier, KeywordKnowledgePlugin(), destination)
            app = create_server(port=0, runtime_dir=runtime_dir, plugins=registry)
            thread = threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                ticket = self.request(app.server_port, "/api/triage", {"text": "Where can I download my billing receipt?"})[1]["ticket"]
                self.assertGreater(classifier.calls, 8)
                self.request(app.server_port, "/api/tickets/" + ticket["id"] + "/approve", {
                    "approver": "Support agent", "expected_version": ticket["version"],
                })
                self.assertEqual(destination.calls, 1)
                _, state = self.request(app.server_port, "/api/state")
                self.assertEqual({item["name"] for item in state["plugins"]}, {"counting_rules", "bundled_policy", "counting_mock"})
                self.assertEqual(len(state["mock_writes"]), 1)
            finally:
                app.shutdown()
                thread.join()
                app.server_close()

    def test_registry_rejects_plugins_missing_required_methods(self):
        class InvalidPlugin:
            name = "bad"
            version = "1"
            description = "Missing classify method."

        with self.assertRaisesRegex(ValueError, "must implement classify"):
            PluginRegistry(InvalidPlugin(), KeywordKnowledgePlugin(), LocalMockDestinationPlugin())

    @staticmethod
    def request(port, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as client:
            client.request("GET" if body is None else "POST", path, body, headers)
            response = client.getresponse()
            return response.status, json.loads(response.read())


if __name__ == "__main__":
    unittest.main()
