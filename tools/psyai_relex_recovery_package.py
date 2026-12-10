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

def recover_diagnostic():
    from gliner import GLiNER
    import torch
    model=GLiNER.from_pretrained(str(ROOT/"relex/model"),map_location="cuda",local_files_only=True)
    model.eval()
    rows=build_data()
    fixture=json.loads(OLD_DEV_JSON)
    cases=[]
    for c in fixture["cases"]:
        ents=[];ids={}
        for e in c["gold_spans"]:
            a=c["text"].index(e["text"])
            assert c["text"].count(e["text"])==1
            ids[e["id"]]=len(ents)
            ents.append(dict(label=e["label"],text=e["text"],start=a,end=a+len(e["text"])))
        rels=[[ids[e["head_span_id"]],ids[e["tail_span_id"]],e["label"]] for e in c["gold_relations"]]
        cases.append(dict(id=c["id"],text=c["text"],entities=ents,relations=rels,family="relation:old_dev",split="old_dev"))
    def cache(cases):
        out=[]
        for i in range(0,len(cases),8):
            batch=cases[i:i+8]
            eo,ro=model.inference([c["text"] for c in batch],LABELS,relations=["causes"],threshold=.4,adjacency_threshold=.4,relation_threshold=.01,flat_ner=False,multi_label=False,batch_size=8)
            assert len(eo)==len(ro)==len(batch)
            for c,es,rs in zip(batch,eo,ro):
                gold=[typed(e,c,e["label"]) for e in c["entities"]]
                pred={typed(e,c,e["label"]) for e in es}
                g={(gold[h],gold[t]) for h,t,_ in c["relations"]}
                p=[]
                for e in rs:
                    h=typed(e["head"],c,e["head"]["type"]);t=typed(e["tail"],c,e["tail"]["type"])
                    p.append(dict(h=h,t=t,s=float(e["score"]),linked=h in pred and t in pred))
                out.append((c,g,p))
        return out
    def measure(data,threshold):
        g=set();p=set();neg=collections.Counter();errors=collections.Counter();families={}
        for c,gs,ps in data:
            cid=c["id"];g.update((cid,*x) for x in gs)
            selected={(x["h"],x["t"]) for x in ps if x["s"]>threshold}
            p.update((cid,*x) for x in selected)
            for h,t in selected-gs:
                if (t,h) in gs:errors["reversed"]+=1
                elif not gs:errors["no_gold_relation"]+=1
                elif any(h[:2]==a[:2] and t[:2]==b[:2] for a,b in gs):errors["wrong_endpoint_type"]+=1
                else:errors["wrong_endpoint_or_extra_edge"]+=1
            f=families.setdefault(c["family"],[0,0,0]);f[0]+=len(selected&gs);f[1]+=len(selected-gs);f[2]+=len(gs-selected)
            if c["family"].startswith("relation:") and not gs:
                neg["rows"]+=1;neg["false_cause_rows"]+=bool(selected)
        return dict(**metric(g,p),negative_controls=dict(neg),false_positive_breakdown=dict(errors),family_counts={k:dict(tp=v[0],fp=v[1],fn=v[2]) for k,v in families.items()})
    val=cache(rows["validation"])
    grid=[.1,.2,.3,.4,.5,.6,.7,.75,.8,.85,.9,.95]
    sweep=[dict(threshold=t,**measure(val,t)) for t in grid]
    # Choose only on validation, prioritize precision >= .90, then recall.
    admissible=[x for x in sweep if x["tp"]>0 and x["precision"]>=.90]
    best=max(admissible,key=lambda x:(x["recall"],x["precision"],x["threshold"])) if admissible else None
    old=cache(cases)
    test=cache(rows["test"])
    direct=score(model,"relex",rows["validation"])["relation"]
    replay=measure(val,.75)
    parity=all(direct[k]==replay[k] for k in ("tp","fp","fn"))
    if not parity:best=None
    old_direct=score(model,"relex",cases)
    result=dict(status="DEV_ONLY",validation_sweep=sweep,selected=best,
        old_dev_fixed=measure(old,.75),synthetic_test_fixed=measure(test,.75),
        validation_direct_fixed=direct,threshold_replay_parity=parity,old_dev_entity=old_direct["span"],old_dev_relation_direct=old_direct["relation"],old_dev_by_label=old_direct["by_label"],old_dev_counts=dict(rows=len(cases),entities=sum(len(c["entities"]) for c in cases),relations=sum(len(c["relations"]) for c in cases)),
        old_dev_selected=measure(old,best["threshold"]) if best else None,synthetic_test_selected=measure(test,best["threshold"]) if best else None)
    # The old 36 and synthetic test have already been seen in prior research; not a new holdout.
    save_json(ROOT/"relex/relation_diagnostic.json",result)
    print("RELATION_DIAGNOSTIC="+json.dumps(result,ensure_ascii=True,separators=(",",":")),flush=True)
    del model
    gc.collect();torch.cuda.empty_cache()
def split_delivery():
    p=Path("/content/psyai_relex.enc")
    if not p.exists():raise RuntimeError("RELEX_EXPORT_MISSING")
    parts=[]
    with p.open("rb") as f:
        for i,data in enumerate(iter(lambda:f.read(64*1024*1024),b"")):
            name=f"psyai_relex.part{i:03d}"
            Path("/content",name).write_bytes(data)
            parts.append(dict(name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    m=dict(parts=parts,size=p.stat().st_size,sha256=file_sha(p))
    print("RELEX_PARTS="+json.dumps(m,separators=(",",":")),flush=True)
if __name__=="__main__":
    rc=main()
    if rc!=0:raise SystemExit(rc)
    try:recover_diagnostic()
    except Exception as e:
        print("RELATION_DIAGNOSTIC_ERROR="+type(e).__name__,flush=True)
    package_private_results()
    split_delivery()
