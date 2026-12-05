"""Keep the published OpenAPI contract syntactically valid and route-complete."""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class OpenApiContractTests(unittest.TestCase):
    def test_contract_is_valid_json_and_covers_every_api_route(self):
        contract = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))

        self.assertEqual(contract["openapi"], "3.1.0")
        self.assertEqual(
            set(contract["paths"]),
            {
                "/api/health",
                "/api/state",
                "/api/evaluation",
                "/api/audit",
                "/api/triage",
                "/api/tickets/{ticket_id}/review",
                "/api/tickets/{ticket_id}/approve",
                "/api/tickets/{ticket_id}/reject",
            },
        )
        self.assertEqual(
            {path: set(operations) for path, operations in contract["paths"].items()},
            {
                "/api/health": {"get"},
                "/api/state": {"get"},
                "/api/evaluation": {"get"},
                "/api/audit": {"get"},
                "/api/triage": {"post"},
                "/api/tickets/{ticket_id}/review": {"post"},
                "/api/tickets/{ticket_id}/approve": {"post"},
                "/api/tickets/{ticket_id}/reject": {"post"},
            },
        )

    def test_every_local_reference_resolves(self):
        contract = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))

        def walk(value):
            if isinstance(value, dict):
                if "$ref" in value:
                    self.assertTrue(value["$ref"].startswith("#/"), value["$ref"])
                    target = contract
                    for part in value["$ref"][2:].split("/"):
                        target = target[part.replace("~1", "/").replace("~0", "~")]
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(contract)


if __name__ == "__main__":
    unittest.main()
