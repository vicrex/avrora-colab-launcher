"""Issue signed RAW receipts using authenticated Google Drive checksums."""
import hashlib
import hmac
import json
import os
import re

from tools.avrora_cloud_feedback import DriveApi, canonical
from tools.avrora_loss_review_drive import checked

RAW = "1FaD64OZsbWxTtMRDbYd3LuitaLkRStnk"
RECEIPTS = "13AuKzQ2Ef0H8g7N3n6kRzDq88tuU4x4-"
PREFIX = "AVRORA_RAW_ACK_"
SEGMENT_PATTERN = r"BYBIT_PUBLIC_\d{8}T\d{2}_\d{12,22}\.jsonl\.gz"
SEGMENT = re.compile(SEGMENT_PATTERN)


def files(drive, folder, prefix, pattern):
    result = {}
    token = None
    for _ in range(50):
        params = {
            "q": f"'{folder}' in parents and trashed = false and name contains '{prefix}'",
            "fields": "nextPageToken,files(id,name,size,sha256Checksum)",
            "pageSize": 1000,
        }
        if token:
            params["pageToken"] = token
        page = checked(drive.requests.get(drive.api, params=params,
                       headers=drive._headers(), timeout=40)).json()
        for item in page["files"]:
            if not pattern.fullmatch(item["name"]):
                continue
            if item["name"] in result:
                raise ValueError("DUPLICATE_ARCHIVE_NAME")
            result[item["name"]] = item
        token = page.get("nextPageToken")
        if not token:
            return result
    raise ValueError("ARCHIVE_PAGE_LIMIT")


def receipt(segment, sidecar, raw, key):
    digest = segment.get("sha256Checksum")
    sidecar_sha = hashlib.sha256(raw).hexdigest()
    manifest = json.loads(raw)
    size = int(segment["size"])
    if (not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest)
            or sidecar_sha != sidecar.get("sha256Checksum")
            or manifest.get("schema") != "AVRORA_WS_SEGMENT_SHA256_V1"
            or manifest.get("file") != segment["name"] or manifest.get("sha256") != digest
            or manifest.get("compressed_bytes") != size or size <= 0
            or manifest.get("real") != "OFF" or manifest.get("holdout") != "SEALED"):
        raise ValueError("RAW_CLOUD_CHECKSUM_MISMATCH")
    ack = {"schema": "AVRORA_DESKTOP_RAW_ACK_V1", "segment": segment["name"],
           "size": size, "sha256": digest, "sidecar_sha256": sidecar_sha,
           "segment_drive_id": segment["id"], "sidecar_drive_id": sidecar["id"]}
    return dict(ack, hmac_sha256=hmac.digest(key, canonical(ack), "sha256").hex())


def run(drive, key, limit=80):
    raw = files(drive, RAW, "BYBIT_PUBLIC_", re.compile(SEGMENT_PATTERN+r"(?:\.sha256\.json)?"))
    acks = files(drive, RECEIPTS, PREFIX, re.compile(PREFIX+SEGMENT_PATTERN+r"\.json"))
    count = errors = 0
    for name, segment in sorted(raw.items()):
        ack_name = PREFIX + name + ".json"
        sidecar = raw.get(name + ".sha256.json")
        if not SEGMENT.fullmatch(name) or ack_name in acks or not sidecar:
            continue
        if count + errors >= limit:
            break
        if not segment.get("sha256Checksum") or not sidecar.get("sha256Checksum"):
            continue  # Google Drive is still preparing the object metadata
        try:
            if not 0 < int(sidecar["size"]) <= 4096:
                raise ValueError("RAW_SIDECAR_SIZE")
            response = checked(drive.requests.get(drive.api+"/"+sidecar["id"],
                               params={"alt": "media"}, headers=drive._headers(), timeout=30))
            signed = receipt(segment, sidecar, response.content, key)
            drive.put_verified(RECEIPTS, ack_name, canonical(signed)+b"\n", prefix=PREFIX)
            count += 1
        except (KeyError, TypeError, ValueError, RuntimeError):
            errors += 1
    print("RAW_AUTHENTICATED_ACKS_NEW", count, "REJECTED", errors)
    if errors:
        raise RuntimeError("RAW_ACK_BATCH_CONTAINS_ERRORS")


if __name__ == "__main__":
    key = bytes.fromhex(os.environ["AVRORA_RAW_ACK_KEY_HEX"])
    if len(key) != 32 or os.environ.get("REAL") != "OFF" or os.environ.get("HOLDOUT") != "SEALED":
        raise SystemExit("RAW_ACK_INVALID_CONFIGURATION")
    run(DriveApi(), key)
