"""Colab-only bootstrap: fetch the exact encrypted V2 artifact, authenticate and unpack."""
import base64,hashlib,json,shutil,struct,zipfile,os
from pathlib import Path
import requests
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
root=Path("/content/psyai_v3");root.mkdir(parents=True,exist_ok=True)
access=Path("/content/v3_access.json")
expected={"model.safetensors":"3726f16da831cea7f5656ffcc5b187be5715df10fc819a0120542445f23cbbe1","tokenizer_config.json":"03c500010381262d3cdc30986a190ed419591bf2f2435b988c7699aa0c7026d1","tokenizer.json":"c2da3b8f8664e805d7e88475817e0ce67055725db8baee653f17b360f9494b62","gliner_config.json":"6ae1e41a020d91aaa7f1d7c14d077f39149ba2c48fe35e5a52efeee21efe693d"}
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
            assert sha(outer)=="685b9b1496ae50fa6cf13c349b85eac7254bb7063ea0c34e231c556bab038ea6"
            with zipfile.ZipFile(outer) as z:
                m=[i for i in z.infolist() if i.filename=="psyai_relex.enc"];assert len(m)==1 and m[0].file_size==1295280036
                with z.open(m[0]) as src,enc.open("wb") as w:shutil.copyfileobj(src,w,8*1024*1024)
        else:
            assert a["mode"]=="parts"
            with enc.open("wb") as w:
                for i,p in enumerate(a["parts"]):
                    f=Path("/content",f"v2in.part{i:03d}")
                    assert f.stat().st_size==p["size"] and sha(f)==p["sha256"]
                    with f.open("rb") as src:shutil.copyfileobj(src,w,8*1024*1024)
                    f.unlink()
        assert sha(enc)=="8393b46142ec5f89fb2d57fe984425ec62528382e5c5a980f1384cd907271394"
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
        dest=root/"v2_model";dest.mkdir(exist_ok=True)
        with zipfile.ZipFile(plain) as z:
            for name,digest in expected.items():
                m=[i for i in z.infolist() if i.filename=="relex/model/"+name];assert len(m)==1
                with z.open(m[0]) as src,(dest/name).open("wb") as w:shutil.copyfileobj(src,w,8*1024*1024)
                assert sha(dest/name)==digest,name
            m=[i for i in z.infolist() if i.filename=="validation.json"];assert len(m)==1
            with z.open(m[0]) as src,(root/"v2_validation.json").open("wb") as w:shutil.copyfileobj(src,w)
        (root/"bootstrap_receipt.json").write_text(json.dumps({"status":"VERIFIED","files":expected,"retrained":False,"transport":a["mode"]}))
        print("V3_BOOTSTRAP_READY",flush=True)
    finally:
        for f in (outer,enc,plain):f.unlink(missing_ok=True)
        del secret,a
try:
    bootstrap()
except Exception as e:
    # Exceptions can contain signed URLs; report only the class.
    print("V3_BOOTSTRAP_FAILURE="+type(e).__name__,flush=True)
