PUBLIC_KEY = "-----BEGIN PUBLIC KEY-----\nMIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAmr5sLPO/tzfY35eqYlcB\n7vLTqP1MBKVPe533ncbUG+p0Q/EarJaD8Lb4PYQY9QZY9Mgc8mhlKC7CNqtzkyQu\nM4M+7zN0iBrqH2W0MSXKuHyOphwS2g0sTf+qpMfG7BCvZMmXfwViNqv9Mf/h49YY\n0QhT80tLq1zyOz8ZgZk5EA3o+LSMWMymJluhqsQQq2jf0IYAhOujr/mAuGi/7t5n\nXzRiFfGlgmPh95ceWxvF8Mzjsap1C95BN68AukH0M2X3j8GVihsT83WITVAaNLwo\nZS/gE/5RHe6Lwz4TQ2tlCz3SLw+37xYwFFNHeQQRs6dLCZg+xB87EbsyYwgd08qL\n63zBYZiGCFMzCCijnk8ezp1BKsp37Z3r9ZZrux98RKTzOCUX/bLIrgXg13wHDhL0\nJQx0MdG+HI0IxKBvdXSvh4Wo91BotEuq/ahPw4VZxzA0pp7KVUAv8/Rr/+22TOad\nYk0QNT0YSOv+HlUtvrspqUkoOM9ANiE7UAvIVfE9lGUjAgMBAAE=\n-----END PUBLIC KEY-----"
# Appended to the exact private pilot source after its __main__ guard is removed.
def package_private_results():
    import struct, zipfile
    from cryptography.hazmat.primitives import serialization, hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    if not (ROOT/"results.json").exists():return
    rep=json.loads((ROOT/"results.json").read_text())
    # Deliver only checkpoints which passed reload and native evaluation.
    good={m["kind"] for m in rep["models"] if m["status"]=="COMPLETED_SYNTHETIC_DIAGNOSTIC"}
    for kind in ("boundary","relex"):
        if kind not in good:
            for d in ("model","adapter"):
                shutil.rmtree(ROOT/kind/d,ignore_errors=True)
    pub=serialization.load_pem_public_key(PUBLIC_KEY.encode("ascii"))
    for name in sorted(good):
        archive=Path("/content/psyai_"+name+".zip")
        with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
            for f in (ROOT/name).rglob("*"):
                if f.is_file():z.write(f,f.relative_to(ROOT))
            z.write(ROOT/"results.json","results.json")
            z.write(ROOT/"dataset_manifest.json","dataset_manifest.json")
        secret=os.urandom(32);nonce=os.urandom(12)
        wrapped=pub.encrypt(secret,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
        enc=Path("/content/psyai_"+name+".enc")
        encor=Cipher(algorithms.AES(secret),modes.GCM(nonce)).encryptor()
        with archive.open("rb") as f,enc.open("wb") as w:
            w.write(b"PSYAIE01"+struct.pack(">H",len(wrapped))+wrapped+nonce)
            for x in iter(lambda:f.read(8*1024*1024),b""):w.write(encor.update(x))
            w.write(encor.finalize());w.write(encor.tag)
        archive.unlink()
        print("ENCRYPTED_MODEL_READY",name,enc.stat().st_size,file_sha(enc),flush=True)
    summary=dict(status=rep["status"],gpu=rep["gpu"],vram_bytes=rep["vram_bytes"],runtime=rep["runtime"],dataset=rep["dataset"],models=[])
    for m in rep["models"]:
        row={k:m[k] for k in ("kind","status","error_type","steps","training_seconds","peak_cuda_bytes","weights","before","after","validation_after","trainable_parameters") if k in m}
        if m["kind"] in good:
            p=Path("/content/psyai_"+m["kind"]+".enc")
            row["download_bytes"]=p.stat().st_size;row["download_sha256"]=file_sha(p)
        summary["models"].append(row)
    save_json("/content/psyai_public_receipt.json",summary)
    print("PILOT_PUBLIC_RECEIPT="+json.dumps(summary,ensure_ascii=True,separators=(",",":")),flush=True)
if __name__=="__main__":
    try:
        rc=main()
    finally:
        package_private_results()
    raise SystemExit(rc)
