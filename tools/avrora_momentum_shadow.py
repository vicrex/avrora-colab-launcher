"""Check an authenticated replay associated with a verified SIM loss."""
import hashlib
import hmac
import json
import math
import os
import re

from tools.avrora_cloud_feedback import DriveApi, canonical
from tools.avrora_loss_review_drive import REVIEWS, checked

CANDIDATES = '1cj2JnnyYT554wCFbrbxT3cVPp69kJgAr'
INPUT = 'AVRORA_MOMENTUM_INPUT_'
DECISION = 'AVRORA_MOMENTUM_DECISION_'
SYMBOLS = {'BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT', 'LINKUSDT', 'NEARUSDT'}


def signature(key, payload):
    return hmac.digest(key, b'AVRORA_MOMENTUM_SHADOW_V1\n'+canonical(payload), 'sha256').hex()


def decide(raw, key):
    body = json.loads(raw)
    proof = body.pop('hmac_sha256', '')
    if not isinstance(proof, str) or not hmac.compare_digest(proof, signature(key, body)):
        raise ValueError('MOMENTUM_INPUT_AUTHENTICATION_FAILED')
    src = body['source_event_sha256']
    study = body['study']
    seq = body['source_seq']
    if (body.get('schema') != 'AVRORA_MOMENTUM_INPUT_V1' or not re.fullmatch('[a-f0-9]{64}', src)
            or type(seq) is not int or seq <= 0
            or study.get('schema') != 'AVRORA_MOMENTUM_HISTORICAL_EXIT_COMPARISON_V1'
            or study.get('real') != 'OFF' or study.get('holdout') != 'SEALED'):
        raise ValueError('MOMENTUM_INPUT_SCHEMA_FAILED')
    def score(cohort, cost, hold):
        value = cohort['net_usdt'][cost][str(hold)]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('MOMENTUM_INVALID_SCORE')
        return value
    dev = study['metrics']['development']
    chosen = max((6, 9), key=lambda hold: score(dev, '40', hold))
    def passes(cohort):
        return (type(cohort['signals']) is int and cohort['signals'] >= 30
                and set(cohort['symbols']) == SYMBOLS
                and all(score(cohort,cost,chosen)>max(0,score(cohort,cost,13)) for cost in ('25','40')))
    accepted = all(passes(study['metrics'][phase]) for phase in ('development', 'validation'))
    if accepted != study.get('screen_pass') or chosen != study.get('chosen_on_development_m15'):
        raise ValueError('MOMENTUM_INDEPENDENT_GATE_MISMATCH')
    return {'schema':'AVRORA_MOMENTUM_DECISION_V1','source_event_sha256':src,'source_seq':seq,
            'input_sha256':hashlib.sha256(raw).hexdigest(),
            'decision':'ACCEPT_SHADOW' if accepted else 'REJECT',
            'reason':'BOTH_HISTORY_PERIODS_PASS' if accepted else 'BASELINE_OR_COST_GATE_FAILED',
            'hold_m15':chosen if accepted else None,'scope':'SHADOW_SIM','real':'OFF','holdout':'SEALED'}


def lookup(drive, query, page_size):
    return checked(drive.requests.get(drive.api, params={'q':query,'pageSize':page_size,
                   'fields':'files(id,name,size)','orderBy':'createdTime desc'},
                   headers=drive._headers(), timeout=40)).json()['files']


def raw_file(drive, file, limit):
    if not 0 < int(file['size']) <= limit:
        raise ValueError('MOMENTUM_DRIVE_FILE_SIZE')
    return checked(drive.requests.get(drive.api+'/'+file['id'], params={'alt':'media'},
                   headers=drive._headers(), timeout=40)).content


def run(drive, key):
    parent = f"'{REVIEWS}' in parents and trashed = false"
    results = {'ACCEPT_SHADOW':0, 'REJECT':0, 'WAIT_FOR_LOSS_REVIEW':0}
    for file in lookup(drive, f"{parent} and name contains '{INPUT}'", 20):
        if not re.fullmatch(INPUT+r'[a-f0-9]{64}\.json', file['name']):
            continue
        decision = decide(raw_file(drive, file, 128_000), key)
        sha = decision['source_event_sha256']
        if file['name'] != INPUT+sha+'.json':
            raise ValueError('MOMENTUM_INPUT_FILENAME_MISMATCH')
        matches = lookup(drive, f"{parent} and name = 'AVRORA_LOSS_REVIEW_{sha}.json'", 2)
        if not matches:
            results['WAIT_FOR_LOSS_REVIEW'] += 1
            continue
        if len(matches) != 1:
            raise ValueError('MOMENTUM_LOSS_REVIEW_DUPLICATED')
        loss = json.loads(raw_file(drive, matches[0], 16_384))
        if (loss.get('schema')!='AVRORA_SIM_LOSS_REVIEW_V1' or loss.get('source_event_sha256')!=sha
                or loss.get('net_excluding_funding_usdt',0)>=0):
            raise ValueError('MOMENTUM_LOSS_REVIEW_MISMATCH')
        signed = dict(decision, hmac_sha256=signature(key, decision))
        drive.put_verified(CANDIDATES, DECISION+sha+'.json', canonical(signed)+b'\n', prefix=DECISION)
        results[decision['decision']] += 1
    return results


if __name__ == '__main__':
    key = bytes.fromhex(os.environ['AVRORA_RAW_ACK_KEY_HEX'])
    if len(key)!=32 or os.environ.get('REAL')!='OFF' or os.environ.get('HOLDOUT')!='SEALED':
        raise SystemExit('MOMENTUM_INVALID_CONFIGURATION')
    print('AVRORA_MOMENTUM_SHADOW_RESULTS',json.dumps(run(DriveApi(),key),sort_keys=True))
