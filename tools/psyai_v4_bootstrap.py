"""Colab-only bootstrap: fetch the exact encrypted V2 artifact, authenticate and unpack."""
import base64,hashlib,json,shutil,struct,zipfile,os
from pathlib import Path
import requests
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
root=Path("/content/psyai_v4");root.mkdir(parents=True,exist_ok=True)
access=Path("/content/v4_access.json")
expected={"model.safetensors":"f3b77b635b8e37d4680ccce63d833ce9ab70fc48310f1eab892569e593880047"}
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def bootstrap():
    a=json.loads(access.read_text());access.unlink()
    secret=base64.b64decode(a["aes"],validate=True);assert len(secret)==32
    outer=root/"v2_outer.zip";enc=root/"v2.enc";plain=root/"v2_plain.tmp"
    try:
        # The URL is an expiring redirect created with scoped repository access. Do not log it.
        if a["mode"]=="url":
            with requests.get(a["url"],stream=True,timeout=(30,180)) as res:
                if res.status_code!=200:raise RuntimeError("ARTIFACT_HTTP_"+str(res.status_code))
                with outer.open("wb") as w:
                    for part in res.iter_content(8*1024*1024):
                        if part:w.write(part)
            assert sha(outer)=="8fad02c5c1491085b35b4b9e5ba7a2491082ee91976021c2397e25975e462966"
            with zipfile.ZipFile(outer) as z:
                m=[i for i in z.infolist() if i.filename=="v3_model.enc"];assert len(m)==1
                with z.open(m[0]) as src,enc.open("wb") as w:shutil.copyfileobj(src,w,8*1024*1024)
        else:
            assert a["mode"]=="parts"
            with enc.open("wb") as w:
                for i,p in enumerate(a["parts"]):
                    f=Path("/content",f"v2in.part{i:03d}")
                    assert f.stat().st_size==p["size"] and sha(f)==p["sha256"]
                    with f.open("rb") as src:shutil.copyfileobj(src,w,8*1024*1024)
                    f.unlink()
        assert sha(enc)=="eeb078accd7dac14904d5fdcc82c72990821afe21f600688e4a395364fd3d8ec"
        with enc.open("rb") as f:
            assert f.read(8)==b"PSYAIE01";n=struct.unpack(">H",f.read(2))[0];assert n==384
            f.read(n);nonce=f.read(12);start=f.tell();end=enc.stat().st_size-16
            f.seek(end);tag=f.read(16);f.seek(start)
            dec=Cipher(algorithms.AES(secret),modes.GCM(nonce,tag)).decryptor()
            with plain.open("wb") as w:
                left=end-start
                while left:
                    x=f.read(min(left,8*1024*1024));assert x;left-=len(x);w.write(dec.update(x))
                w.write(dec.finalize())
        dest=root/"v3_model";dest.mkdir(exist_ok=True)
        with zipfile.ZipFile(plain) as z:
            for name in ("model.safetensors","gliner_config.json","tokenizer.json","tokenizer_config.json"):
                m=[i for i in z.infolist() if i.filename=="model/"+name];assert len(m)==1
                with z.open(m[0]) as src,(dest/name).open("wb") as w:shutil.copyfileobj(src,w,8*1024*1024)
                if name in expected:assert sha(dest/name)==expected[name],name
            r=json.loads(z.read("results.json"));assert r["status"]=="COMPLETED_SYNTHETIC_10000" and r["selected"]["sha256"]==expected["model.safetensors"]
            assert r["manifest"]["train"]["rows"]==10000
        (root/"bootstrap_receipt.json").write_text(json.dumps({"status":"VERIFIED","files":expected,"retrained":False,"transport":a["mode"]}))
        print("V4_BOOTSTRAP_READY",flush=True)
    finally:
        for f in (outer,enc,plain):f.unlink(missing_ok=True)
        del secret,a
try:
    bootstrap()
except Exception as e:
    # Exceptions can contain signed URLs; report only the class.
    print("V4_BOOTSTRAP_FAILURE="+type(e).__name__,flush=True)
