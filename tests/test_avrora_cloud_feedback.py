from __future__ import annotations

import hashlib
import json
import os
import unittest
from unittest.mock import patch

from tools.avrora_cloud_feedback import DriveApi, build_handoff, canonical, validate_event


def fixture():
    event = {
        "schema": "AVRORA_LIVE_SIM_TRADE_EVENT_V1",
        "journal_id": "00000000000000000000",
        "seq": 1,
        "event_id": "TEST_ONLY_SHA_STUB",
        "previous_event_sha256": "GENESIS",
        "event_type": "SIM_CLOSE",
        "symbol": "BTCUSDT",
        "utc_ms": 1796617000000,
        "trade_id": "TEST_ONLY:E2E:BTCUSDT",
        "scope": "TEST_ONLY",
        "real": "OFF",
        "holdout": "SEALED",
        "record": {"type": "SIM_CLOSE", "symbol": "BTCUSDT",
                    "trade_id": "TEST_ONLY:E2E:BTCUSDT", "side": "LONG",
                    "entry": 100.0, "exit": 99.0, "net_trade_usdt": -1.0,
                    "reason": "TEST_ONLY_E2E", "scope": "TEST_ONLY",
                    "real": "OFF", "holdout": "SEALED"},
    }
    return canonical(event)


class CloudLocalFeedbackTests(unittest.TestCase):
    def test_private_drive_auth_is_separate_from_colab_adc(self):
        with patch.dict(os.environ, {"AVRORA_COLAB_ADC_JSON_B64": "not-a-drive-token"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "BLOCKED_E2E_AUTH_MISSING"):
                DriveApi()

    def test_synthetic_loss_round_trips_into_non_executable_candidate(self):
        raw = fixture()
        candidate, receipt = build_handoff(raw, "47741199999")
        self.assertEqual(candidate["scope"], "TEST_ONLY")
        self.assertEqual(candidate["source_event_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(candidate["policy"],
                         {"real": "OFF", "holdout": "SEALED", "mode": "TEST_ONLY"})
        self.assertIs(candidate["executable_code"], False)
        self.assertEqual(candidate["test_vector"]["orders_submitted"], 0)
        identity = candidate.pop("candidate_id")
        self.assertEqual(identity, hashlib.sha256(canonical(candidate)).hexdigest())
        candidate["candidate_id"] = identity
        self.assertEqual(receipt["candidate_id"], identity)
        self.assertEqual(receipt["status"], "PASS_TEST_ONLY_EVENT_INGEST_AND_CANDIDATE_RETURN")
        self.assertEqual(receipt["orders_submitted"], 0)
        self.assertEqual(receipt["candidate_sha256"],
                         hashlib.sha256(canonical(candidate)).hexdigest())

    def test_rejects_production_scope_and_real_permission(self):
        event = json.loads(fixture())
        event["scope"] = "WORKING_SIM"
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_SCOPE"):
            validate_event(canonical(event))
        event = json.loads(fixture())
        event["real"] = "ON"
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_SCOPE"):
            validate_event(canonical(event))

    def test_rejects_non_loss_and_non_test_trade_id(self):
        event = json.loads(fixture())
        event["record"]["net_trade_usdt"] = 0.0
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_NOT_LOSS"):
            validate_event(canonical(event))
        event = json.loads(fixture())
        event["trade_id"] = "REAL_TRADE_ID"
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_SCOPE"):
            validate_event(canonical(event))

    def test_rejects_open_or_wrong_schema_event(self):
        event = json.loads(fixture())
        event["event_type"] = "SIM_OPEN"
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_SCOPE"):
            validate_event(canonical(event))
        with self.assertRaisesRegex(ValueError, "BLOCKED_TEST_EVENT_SIZE"):
            validate_event(b"x" * (64_000 + 1))


if __name__ == "__main__":
    unittest.main()
