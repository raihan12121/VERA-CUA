from __future__ import annotations

import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, ValidationError


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "protocol/runtime-v1.schema.json").read_text(encoding="utf-8"))


class RuntimeSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Draft202012Validator.check_schema(SCHEMA)
        cls.validator = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)

    def read_fixture(self, name: str):
        return json.loads((ROOT / "protocol/fixtures" / name).read_text(encoding="utf-8"))

    def test_health_and_window_requests_match_the_contract(self):
        self.validator.validate(self.read_fixture("runtime-health.request.json"))
        self.validator.validate(self.read_fixture("runtime-windows-list.request.json"))
        self.validator.validate(self.read_fixture("runtime-windows-observe.request.json"))

    def test_health_response_matches_the_contract(self):
        self.validator.validate(self.read_fixture("runtime-health.response.json"))

    def test_window_observation_fixtures_match_the_contract(self):
        self.validator.validate(self.read_fixture("runtime-windows-observe.response.json"))

    def test_window_list_response_uses_opaque_target_ids(self):
        self.validator.validate(self.read_fixture("runtime-windows-list.response.json"))

    def test_runtime_status_event_matches_the_contract(self):
        self.validator.validate(self.read_fixture("runtime-status.event.json"))

    def test_request_with_unknown_field_is_rejected(self):
        request = self.read_fixture("runtime-health.request.json")
        request["shellCommand"] = "not allowed"
        with self.assertRaises(ValidationError):
            self.validator.validate(request)

    def test_event_type_requires_its_matching_payload(self):
        event = self.read_fixture("runtime-status.event.json")
        event["payload"] = {"runId": "run-1", "status": "running"}
        with self.assertRaises(ValidationError):
            self.validator.validate(event)


if __name__ == "__main__":
    unittest.main()
