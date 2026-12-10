PUBLIC_KEY = "-----BEGIN PUBLIC KEY-----\nMIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAmr5sLPO/tzfY35eqYlcB\n7vLTqP1MBKVPe533ncbUG+p0Q/EarJaD8Lb4PYQY9QZY9Mgc8mhlKC7CNqtzkyQu\nM4M+7zN0iBrqH2W0MSXKuHyOphwS2g0sTf+qpMfG7BCvZMmXfwViNqv9Mf/h49YY\n0QhT80tLq1zyOz8ZgZk5EA3o+LSMWMymJluhqsQQq2jf0IYAhOujr/mAuGi/7t5n\nXzRiFfGlgmPh95ceWxvF8Mzjsap1C95BN68AukH0M2X3j8GVihsT83WITVAaNLwo\nZS/gE/5RHe6Lwz4TQ2tlCz3SLw+37xYwFFNHeQQRs6dLCZg+xB87EbsyYwgd08qL\n63zBYZiGCFMzCCijnk8ezp1BKsp37Z3r9ZZrux98RKTzOCUX/bLIrgXg13wHDhL0\nJQx0MdG+HI0IxKBvdXSvh4Wo91BotEuq/ahPw4VZxzA0pp7KVUAv8/Rr/+22TOad\nYk0QNT0YSOv+HlUtvrspqUkoOM9ANiE7UAvIVfE9lGUjAgMBAAE=\n-----END PUBLIC KEY-----"

def export_v2():
    import struct, zipfile
    from cryptography.hazmat.primitives import serialization, hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    root=V2_ROOT
    result=json.loads((root/"results.json").read_text())
    assert result["status"]=="COMPLETED"
    m=result["models"][0]
    assert m["status"]=="COMPLETED_SYNTHETIC_DIAGNOSTIC" and m["stage1_weights_sha256"]==EXPECTED_STAGE1
    assert file_sha(root/"relex/model/model.safetensors")==m["weights"]["model/model.safetensors"]
    nb=json.loads(NOTEBOOK_JSON)
    summary=["## Фактические результаты внешнего запуска Google Colab","",
        "Запуск GitHub Actions: "+RUN_URL,"",
        "Ниже — измеренные метрики сохранённой модели. Исходные ячейки ноутбука не исполнялись в этом файле: фактический запуск использовал тот же код через Colab CLI.",
        "",f"GPU: {result['gpu']}; шагов: {m['steps']}; время дообучения: {m['training_seconds']:.1f} с.",
        "",f"SHA-256 входных весов: {m['stage1_weights_sha256']}",
        "",f"SHA-256 новых весов: {m['weights']['model/model.safetensors']}","",
        "| Выборка | Span F1 до | Span F1 после | Relation F1 до | Relation F1 после |",
        "|---|---:|---:|---:|---:|"]
    for k in m["after_v2"]:
        a=m["before_v2"][k];z=m["after_v2"][k]
        summary.append(f"| {k} | {a['span']['f1']:.2%} | {z['span']['f1']:.2%} | {a['relation']['f1']:.2%} | {z['relation']['f1']:.2%} |")
    summary+=["","Синтетическая диагностика; соответствие продуктовым требованиям не подтверждено. Журнал обучения и полный JSON находятся в архиве."]
    nb["cells"].insert(1,{"cell_type":"markdown","metadata":{},"id":"actual-external-results","source":[x+"\n" for x in summary]})
    notebook=root/"PsyAI_GLiNER_Relex_Training_5000_results.ipynb"
    save_json(notebook,nb)
    archive=Path("/content/psyai_relex.zip")
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
        for f in (root/"relex").rglob("*"):
            if f.is_file():z.write(f,f.relative_to(root))
        for name in ("results.json","dataset_manifest.json","train.json","validation.json","test.json",notebook.name):
            z.write(root/name,name)
    pub=serialization.load_pem_public_key(PUBLIC_KEY.encode("ascii"))
    secret=os.urandom(32);nonce=os.urandom(12)
    wrapped=pub.encrypt(secret,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    enc=Path("/content/psyai_relex.enc")
    encor=Cipher(algorithms.AES(secret),modes.GCM(nonce)).encryptor()
    with archive.open("rb") as f,enc.open("wb") as w:
        w.write(b"PSYAIE01"+struct.pack(">H",len(wrapped))+wrapped+nonce)
        for x in iter(lambda:f.read(8*1024*1024),b""):w.write(encor.update(x))
        w.write(encor.finalize());w.write(encor.tag)
    archive.unlink()
    m["download_bytes"]=enc.stat().st_size;m["download_sha256"]=file_sha(enc)
    parts=[]
    with enc.open("rb") as f:
        for i,data in enumerate(iter(lambda:f.read(64*1024*1024),b"")):
            name=f"psyai_relex.part{i:03d}"
            Path("/content",name).write_bytes(data)
            parts.append(dict(name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    print("RELEX_PARTS="+json.dumps(dict(parts=parts,size=enc.stat().st_size,sha256=m["download_sha256"]),separators=(",",":")),flush=True)
    print("V2_PUBLIC_RECEIPT="+json.dumps(result,ensure_ascii=True,separators=(",",":")),flush=True)
if __name__=="__main__":
    try:
        rc=run_v2(old_dev_json=OLD_DEV_JSON)
        if rc==0:export_v2()
        raise SystemExit(rc)
    except Exception as e:
        print("V2_FAILURE="+type(e).__name__+":"+str(e)[:200],flush=True)
        raise
