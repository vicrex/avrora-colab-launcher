import hashlib
import json
import unittest
from unittest.mock import Mock

from tools.avrora_loss_review import canonical, review
from tools.avrora_loss_review_drive import run


def event():
    record = {'type': 'SIM_CLOSE', 'real': 'OFF', 'actual_order': False,
              'trade_id': 'trade-1', 'symbol': 'SOLUSDT', 'utc_ms': 10,
              'side': 'SHORT', 'entry': 100.0, 'exit': 101.0, 'notional': 100.0,
              'gross_usdt': -1.0, 'fee_entry_usdt': .1, 'fee_exit_usdt': .1,
              'net_trade_usdt': -1.2, 'reason': 'STOP_QUOTE'}
    previous = 'a' * 64
    return {'schema': 'AVRORA_LIVE_SIM_TRADE_EVENT_V1', 'scope': 'WORKING_SIM',
            'real': 'OFF', 'holdout': 'SEALED', 'event_type': 'SIM_CLOSE',
            'trade_id': 'trade-1', 'symbol': 'SOLUSDT', 'utc_ms': 10,
            'record': record, 'previous_event_sha256': previous,
            'event_id': hashlib.sha256(previous.encode()+b'\n'+canonical(record)).hexdigest()}


class LossReviewTests(unittest.TestCase):
    def test_valid_loss_does_not_claim_candidate_or_market_path(self):
        result = review(canonical(event()))
        self.assertEqual(result['net_excluding_funding_usdt'], -1.2)
        self.assertIsNone(result['candidate'])
        self.assertEqual(result['market_path'], 'NOT_EVALUATED')

    def test_tampering_fails_hash_check(self):
        e = event()
        e['record']['exit'] = 102
        with self.assertRaisesRegex(ValueError, 'JOURNAL_EVENT_HASH_MISMATCH'):
            review(canonical(e))

    def test_incorrect_pnl_is_rejected_even_with_valid_hash(self):
        e = event()
        e['record']['gross_usdt'] = -2.0
        e['event_id'] = hashlib.sha256(e['previous_event_sha256'].encode()+b'\n'+canonical(e['record'])).hexdigest()
        with self.assertRaisesRegex(ValueError, 'PNL_MISMATCH'):
            review(canonical(e))

    def test_production_or_test_fixture_is_rejected(self):
        e = event()
        e['scope'] = 'TEST_ONLY'
        with self.assertRaisesRegex(ValueError, 'INVALID_WORKING_SIM_EVENT'):
            review(canonical(e))

    def test_cloud_review_is_idempotent_and_checks_bytes(self):
        raw = canonical(event())
        output = canonical(review(raw)) + b'\n'
        def response(body=None, data=None):
            r = Mock(ok=True, status_code=200, content=body)
            r.json.return_value = data
            return r
        drive = Mock(api='https://example.invalid/files', upload='https://example.invalid/upload')
        drive._headers.return_value = {}
        drive.requests.get.side_effect = [
            response(data={'files':[{'id':'input', 'name':'AVRORA_SIM_TRADE_EVENT_aaaaaaaaaaaaaaaaaaaa_000000000001_bbbbbbbbbbbb.json'}]}),
            response(body=raw), response(data={'files':[{'id':'existing'}]}), response(body=output)]
        self.assertEqual(run(drive), (1, 0))
        drive.requests.post.assert_not_called()

    def test_cloud_refuses_mismatched_existing_output(self):
        raw = canonical(event())
        def response(body=None, data=None):
            r = Mock(ok=True, status_code=200, content=body)
            r.json.return_value = data
            return r
        drive = Mock(api='https://example.invalid/files', upload='https://example.invalid/upload')
        drive._headers.return_value = {}
        drive.requests.get.side_effect = [
            response(data={'files':[{'id':'input', 'name':'AVRORA_SIM_TRADE_EVENT_aaaaaaaaaaaaaaaaaaaa_000000000001_bbbbbbbbbbbb.json'}]}),
            response(body=raw), response(data={'files':[{'id':'existing'}]}), response(body=b'mismatch')]
        with self.assertRaisesRegex(RuntimeError, 'REVIEW_READBACK_MISMATCH'):
            run(drive)


if __name__ == '__main__':
    unittest.main()
