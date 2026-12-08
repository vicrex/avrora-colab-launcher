"""Bounded, idempotent cloud reviews; never publishes strategy candidates."""
import hashlib
import json
import os
import re

from tools.avrora_cloud_feedback import DriveApi
from tools.avrora_loss_review import canonical, review

EVENTS = '1o36f5onFpJ46GrBd4DSxMKnOqSeL4CwX'
REVIEWS = '1Pylu_37HNxpAP-X9YZxcndFmT2EhRDg-'


def checked(response):
    if not response.ok:
        raise RuntimeError('DRIVE_HTTP_' + str(response.status_code))
    return response


def scan(drive, max_pages=10):
    page = None
    for _ in range(max_pages):
        params = {'q': "'" + EVENTS + "' in parents and trashed = false",
                  'fields': 'nextPageToken,files(id,name)', 'pageSize': 100,
                  'orderBy': 'createdTime desc'}
        if page:
            params['pageToken'] = page
        data = checked(drive.requests.get(drive.api, params=params,
                       headers=drive._headers(), timeout=40)).json()
        yield from data.get('files', [])
        page = data.get('nextPageToken')
        if not page:
            return
    raise RuntimeError('DRIVE_SCAN_PAGE_LIMIT')


def run(drive):
    examined = written = 0
    for item in scan(drive):
        if not re.fullmatch(r'AVRORA_SIM_TRADE_EVENT_[a-f0-9]{20}_[0-9]{12}_[a-f0-9]{12}\.json', item.get('name', '')):
            continue
        response = checked(drive.requests.get(drive.api+'/'+item['id'], params={'alt':'media'},
                           headers=drive._headers(), timeout=60))
        raw = response.content
        try:
            result = review(raw)
        except ValueError as exc:
            if str(exc) in ('INVALID_WORKING_SIM_EVENT', 'INVALID_LOSS_VALUES'):
                continue
            raise
        examined += 1
        name = 'AVRORA_LOSS_REVIEW_' + result['source_event_sha256'] + '.json'
        data = canonical(result) + b'\n'
        query = "name = '" + name + "' and '" + REVIEWS + "' in parents and trashed = false"
        found = checked(drive.requests.get(drive.api, params={'q': query, 'fields':'files(id,name)', 'pageSize':10},
                        headers=drive._headers(), timeout=40)).json().get('files', [])
        if len(found) > 1:
            raise RuntimeError('DUPLICATE_REVIEW')
        if found:
            file_id = found[0]['id']
        else:
            meta = json.dumps({'name':name, 'parents':[REVIEWS], 'mimeType':'application/json'}).encode()
            boundary = 'avrora_review_boundary'
            body = (('--'+boundary+'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n').encode()+meta+
                    ('\r\n--'+boundary+'\r\nContent-Type: application/json\r\n\r\n').encode()+data+
                    ('\r\n--'+boundary+'--\r\n').encode())
            uploaded = checked(drive.requests.post(drive.upload, data=body, timeout=90,
                               headers={**drive._headers(), 'Content-Type':'multipart/related; boundary='+boundary})).json()
            file_id = uploaded['id']
            written += 1
        actual = checked(drive.requests.get(drive.api+'/'+file_id, params={'alt':'media'},
                         headers=drive._headers(), timeout=60)).content
        if hashlib.sha256(actual).digest() != hashlib.sha256(data).digest():
            raise RuntimeError('REVIEW_READBACK_MISMATCH')
    return examined, written


if __name__ == '__main__':
    if os.environ.get('REAL') != 'OFF' or os.environ.get('HOLDOUT') != 'SEALED':
        raise SystemExit('BLOCKED_SAFETY_ENV')
    count, created = run(DriveApi())
    print('SIM_LOSS_REVIEWS_VERIFIED', count, 'NEW', created)
