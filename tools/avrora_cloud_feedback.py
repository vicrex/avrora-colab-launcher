"""Drive-backed TEST_ONLY handoff smoke for the local AVRORA receiver.

The smoke transfers one explicitly synthetic loss event through Drive and
returns a deterministic, non-executable test package. It never runs Colab,
reads production trades, changes a strategy, or submits an order.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

MAX_EVENT_BYTES = 64_000
MAX_PACKAGE_BYTES = 128_000


def canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def validate_event(raw: bytes) -> dict[str, Any]:
    if not raw or len(raw) > MAX_EVENT_BYTES:
        raise ValueError("BLOCKED_TEST_EVENT_SIZE")
    event = json.loads(raw.decode("utf-8"))
    record = event.get("record") if isinstance(event, dict) else None
    if (not isinstance(record, dict)
            or event.get("schema") != "AVRORA_LIVE_SIM_TRADE_EVENT_V1"
            or event.get("event_type") != "SIM_CLOSE"
            or event.get("scope") != "TEST_ONLY"
            or event.get("real") != "OFF"
            or event.get("holdout") != "SEALED"
            or not str(event.get("trade_id", "")).startswith("TEST_ONLY:")
            or record.get("scope") != "TEST_ONLY"
            or record.get("real") != "OFF"
            or record.get("holdout") != "SEALED"
            or record.get("reason") != "TEST_ONLY_E2E"):
        raise ValueError("BLOCKED_TEST_EVENT_SCOPE")
    net = record.get("net_trade_usdt")
    if isinstance(net, bool) or not isinstance(net, (int, float)) or net >= 0:
        raise ValueError("BLOCKED_TEST_EVENT_NOT_LOSS")
    return event


def build_handoff(raw: bytes, run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    event = validate_event(raw)
    if not run_id.isdecimal() or len(run_id) > 24:
        raise ValueError("BLOCKED_TEST_RUN_ID")
    event_sha = hashlib.sha256(raw).hexdigest()
    candidate = {
        "schema": "AVRORA_E2E_TEST_CANDIDATE_V1",
        "scope": "TEST_ONLY",
        "candidate_id": "",
        "source_event_sha256": event_sha,
        "source_trade_id": event["trade_id"],
        "created_by_run_id": run_id,
        "policy": {"real": "OFF", "holdout": "SEALED", "mode": "TEST_ONLY"},
        "test_vector": {"symbol": "BTCUSDT", "side": "LONG",
                        "entry": 100.0, "exit": 99.0,
                        "net_usdt": -1.0, "orders_submitted": 0},
        "executable_code": False,
    }
    candidate["candidate_id"] = hashlib.sha256(canonical({
        key: value for key, value in candidate.items() if key != "candidate_id"
    })).hexdigest()
    receipt = {
        "schema": "AVRORA_CLOUD_LOSS_FEEDBACK_TEST_RECEIPT_V1",
        "status": "PASS_TEST_ONLY_EVENT_INGEST_AND_CANDIDATE_RETURN",
        "scope": "TEST_ONLY", "source_event_sha256": event_sha,
        "source_trade_id": event["trade_id"],
        "candidate_id": candidate["candidate_id"],
        "candidate_schema": candidate["schema"],
        "candidate_sha256": hashlib.sha256(canonical(candidate)).hexdigest(),
        "run_id": run_id, "real": "OFF", "holdout": "SEALED",
        "colab_compute": False, "orders_submitted": 0,
    }
    return candidate, receipt


class DriveApi:
    def __init__(self):
        # Drive access is deliberately separate from the Colab runtime token.
        # Never widen or reuse the Colab credential for private Drive reads.
        encoded = os.environ.get("AVRORA_PRIVATE_DRIVE_ADC_JSON_B64", "")
        if not encoded:
            raise RuntimeError("BLOCKED_E2E_AUTH_MISSING")
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            info = json.loads(base64.b64decode(encoded, validate=True))
            if info.get("type") != "authorized_user":
                raise ValueError("wrong credential type")
            self.credentials = Credentials.from_authorized_user_info(info)
            self.credentials.refresh(Request())
        except Exception as exc:
            raise RuntimeError("BLOCKED_E2E_AUTH_REFRESH") from exc
        import requests
        self.requests = requests
        self.api = "https://www.googleapis.com/drive/v3/files"
        self.upload = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,size"

    def _headers(self):
        return {"Authorization": "Bearer " + self.credentials.token}

    def read_test_event(self, file_id: str) -> bytes:
        if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", file_id):
            raise ValueError("BLOCKED_TEST_EVENT_ID")
        response = self.requests.get(self.api + "/" + file_id, params={"alt": "media"},
                                     headers=self._headers(), timeout=60)
        if response.status_code != 200:
            raise RuntimeError("BLOCKED_E2E_DRIVE_READ_HTTP_" + str(response.status_code))
        raw = response.content
        validate_event(raw)
        return raw

    def put_verified(self, folder_id: str, name: str, data: bytes, *, prefix="AVRORA_E2E_TEST_") -> str:
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", folder_id)
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,240}", name)
                or not name.startswith(prefix) or len(data) > MAX_PACKAGE_BYTES):
            raise ValueError("BLOCKED_E2E_DRIVE_WRITE_INPUT")
        query = f"name = '{name}' and '{folder_id}' in parents and trashed = false"
        listing = self.requests.get(self.api, params={"q": query, "pageSize": 10,
            "fields": "files(id,name,size)"}, headers=self._headers(), timeout=40)
        if listing.status_code != 200:
            raise RuntimeError("BLOCKED_E2E_DRIVE_LIST_HTTP_" + str(listing.status_code))
        existing = listing.json().get("files", [])
        if len(existing) > 1:
            raise RuntimeError("BLOCKED_E2E_DRIVE_DUPLICATE_NAME")
        if existing:
            file_id = existing[0]["id"]
        else:
            delim = "AVRORAE2EBOUNDARY"
            meta = json.dumps({"name": name, "parents": [folder_id],
                               "mimeType": "application/json"}, separators=(",", ":")).encode()
            body = (f"--{delim}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
                    + meta + f"\r\n--{delim}\r\nContent-Type: application/json\r\n\r\n".encode()
                    + data + f"\r\n--{delim}--\r\n".encode())
            response = self.requests.post(self.upload,
                headers={**self._headers(), "Content-Type": f"multipart/related; boundary={delim}"},
                data=body, timeout=90)
            if response.status_code not in (200, 201):
                raise RuntimeError("BLOCKED_E2E_DRIVE_CREATE_HTTP_" + str(response.status_code))
            file_id = response.json()["id"]
        readback = self.requests.get(self.api + "/" + file_id, params={"alt": "media"},
                                     headers=self._headers(), timeout=60)
        if (readback.status_code != 200 or readback.content != data
                or hashlib.sha256(readback.content).digest() != hashlib.sha256(data).digest()):
            raise RuntimeError("BLOCKED_E2E_DRIVE_READBACK")
        return file_id


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event-file-id", required=True)
    ap.add_argument("--output-dir", required=True)
    args = ap.parse_args()
    if os.environ.get("REAL", "OFF") != "OFF" or os.environ.get("HOLDOUT", "SEALED") != "SEALED":
        raise SystemExit("BLOCKED_E2E_SAFETY_ENV")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    try:
        drive = DriveApi()
        raw = drive.read_test_event(args.event_file_id)
        candidate, receipt = build_handoff(raw, run_id)
        candidate_bytes = canonical(candidate) + b"\n"
        receipt_bytes = canonical(receipt) + b"\n"
        candidate_folder = os.environ.get("AVRORA_E2E_CANDIDATE_FOLDER_ID", "")
        receipt_folder = os.environ.get("AVRORA_E2E_RECEIPT_FOLDER_ID", "")
        candidate_name = "AVRORA_E2E_TEST_CANDIDATE_" + candidate["candidate_id"][:16] + ".json"
        receipt_name = "AVRORA_E2E_TEST_RECEIPT_" + str(run_id) + ".json"
        candidate_id = drive.put_verified(candidate_folder, candidate_name, candidate_bytes)
        receipt["candidate_drive_file_id"] = candidate_id
        # Match the local receiver's canonical-object digest. Drive transport
        # separately verifies the uploaded bytes (including the final newline).
        receipt["candidate_sha256"] = hashlib.sha256(canonical(candidate)).hexdigest()
        receipt_bytes = canonical(receipt) + b"\n"
        receipt_id = drive.put_verified(receipt_folder, receipt_name, receipt_bytes)
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / candidate_name).write_bytes(candidate_bytes)
        (out / receipt_name).write_bytes(receipt_bytes)
        # Only TEST_ONLY metadata is logged; no input body or Drive identifiers.
        print("PASS_AVRORA_TEST_ONLY_FEEDBACK", candidate["candidate_id"][:16],
              hashlib.sha256(raw).hexdigest(), "real=OFF", "holdout=SEALED")
    except Exception as exc:
        detail = str(exc)
        if not detail.startswith("BLOCKED_"):
            detail = "BLOCKED_E2E_INTERNAL"
        raise SystemExit(detail) from None


if __name__ == "__main__":
    main()
