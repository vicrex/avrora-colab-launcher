"""Read-only review of a hash-linked AVRORA working SIM loss event."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False).encode('utf-8')


def review(raw: bytes) -> dict:
    if not raw or len(raw) > 64000:
        raise ValueError('INVALID_EVENT_SIZE')
    event = json.loads(raw)
    record = event.get('record', {})
    if (event.get('schema') != 'AVRORA_LIVE_SIM_TRADE_EVENT_V1'
            or event.get('scope') != 'WORKING_SIM' or event.get('real') != 'OFF'
            or event.get('holdout') != 'SEALED' or event.get('event_type') != 'SIM_CLOSE'
            or record.get('type') != 'SIM_CLOSE' or record.get('real') != 'OFF'
            or record.get('actual_order') is not False
            or record.get('trade_id') != event.get('trade_id')
            or record.get('symbol') != event.get('symbol')
            or record.get('utc_ms') != event.get('utc_ms')):
        raise ValueError('INVALID_WORKING_SIM_EVENT')
    previous = event.get('previous_event_sha256', '')
    digest = hashlib.sha256(previous.encode('utf-8') + b'\n' + canonical(record)).hexdigest()
    if event.get('event_id') != digest:
        raise ValueError('JOURNAL_EVENT_HASH_MISMATCH')
    def number(name):
        value = record.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('INVALID_' + name.upper())
        return float(value)
    entry, exit_, notional = (number(k) for k in ('entry', 'exit', 'notional'))
    gross, fee_in, fee_out, net = (number(k) for k in ('gross_usdt', 'fee_entry_usdt', 'fee_exit_usdt', 'net_trade_usdt'))
    side = record.get('side')
    if entry <= 0 or exit_ <= 0 or notional <= 0 or fee_in < 0 or fee_out < 0 or side not in ('LONG', 'SHORT') or net >= 0:
        raise ValueError('INVALID_LOSS_VALUES')
    expected_gross = notional * (exit_ - entry) / entry * (1 if side == 'LONG' else -1)
    if not math.isclose(gross, expected_gross, rel_tol=1e-8, abs_tol=1e-8) or not math.isclose(net, gross-fee_in-fee_out, rel_tol=1e-8, abs_tol=1e-8):
        raise ValueError('PNL_MISMATCH')
    return {'schema': 'AVRORA_SIM_LOSS_REVIEW_V1', 'scope': 'WORKING_SIM_RESEARCH_ONLY',
            'source_event_sha256': hashlib.sha256(raw).hexdigest(), 'journal_event_sha256': digest,
            'source_trade_id': event['trade_id'], 'symbol': event['symbol'], 'side': side,
            'entry': entry, 'exit': exit_, 'stop': record.get('stop'), 'target': record.get('target'),
            'gross_usdt': gross, 'fees_usdt': fee_in+fee_out, 'net_excluding_funding_usdt': net,
            'exit_reason': record.get('reason'), 'funding': 'UNKNOWN',
            'market_path': 'NOT_EVALUATED', 'candidate': None,
            'conclusion': 'LOSS_RECORDED_CAUSE_AND_STRATEGY_REQUIRE_INDEPENDENT_RESEARCH',
            'real': 'OFF', 'holdout': 'SEALED', 'orders_submitted': 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('event', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = review(args.event.read_bytes())
    args.output.write_bytes(canonical(result) + b'\n')


if __name__ == '__main__':
    main()
