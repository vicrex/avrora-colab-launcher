"""Build the actual executed V3 pilot notebook from the pinned private source."""
import json, pathlib, hashlib, sys, os, copy
from pathlib import Path
src=Path("private_psyai/notebooks/PsyAI_GLiNER_Relex_Training_V3.ipynb")
nb=json.loads(src.read_text())
assert len(nb["cells"])==29
source="\n\n".join("".join(nb["cells"][i]["source"]) for i in [5,7,11,14,16,18,20,22])
assert source==Path("private_psyai/tools/psyai_gliner_v3_pilot.py").read_text()
ns={"__name__":"v3_preflight"}
exec(compile(source,"v3_source","exec"),ns)
d=ns["build"](); manifest=ns["validate"](d)
assert [len(d[k]) for k in ("train","validation","test")]==[320,54,54]
# Check actual content rather than trusting split IDs.
for a in d:
    for b in d:
        if a<b:assert not {c["text"] for c in d[a]}&{c["text"] for c in d[b]}
assert all(c["source_kind"]=="synthetic" and c["rights_status"]=="synthetic" for v in d.values() for c in v)
print("V3_PRE_GPU_DATA="+json.dumps(manifest,ensure_ascii=True,separators=(",",":")))
def setcell(i,text):
    nb["cells"][i]["source"]=text.splitlines(True)
setcell(3,'''WORK=Path("/content/psyai_v3")
MODE="pilot"
EPOCHS=3
INCLUDE_A3=False
assert (WORK/"bootstrap_receipt.json").is_file()
assert not (WORK/"run/results.json").exists()
print("Exact V2 restoration receipt is available; synthetic pilot only.")
''')
setcell(12,'''V2_DIR=attest_model_dir(WORK/"v2_model")
print("V2 SHA-256:",digest(V2_DIR/"model.safetensors"))
print("Checkpoint identity PASS")
''')
# The source notebook is the manual reproducibility route. This copy records actual execution.
setcell(0,"# PsyAI V3 / фактический запуск Colab — диагностический пилот\n\n320 train / 54 validation / 54 locked test. Исходные веса V2 проверяются по SHA-256. В этом автоматизированном варианте архив восстанавливается заранее внутри приватной Colab-сессии. Для ручного воспроизведения используйте исходный ноутбук. 10 000 проверенных окон и экспертная приёмка пока не готовы.\n")
# Execute historical DEV diagnostics only after the new locked test, never as selector.
dev=Path("private_psyai/tests/fixtures/sge_gliner_ru_dev_36_20261209.json").read_text()
oldhelper=Path("private_psyai/tools/psyai_gliner_gpu_v2.py").read_text()
i=oldhelper.index("def original_dev_cases("); j=oldhelper.index("def run_v2(",i)
assert i>=0 and j>i
setcell(25,"".join(nb["cells"][25]["source"])+"\n"+oldhelper[i:j]+ "\nOLD_DEV_JSON="+repr(dev)+'''
old_dev=original_dev_cases(OLD_DEV_JSON)
assert len(old_dev)==36 and sum(len(c["relations"]) for c in old_dev)==7
for c in old_dev:
    c["case_id"]=c["id"]
    c["relations"]=[dict(head=h,tail=t,type=l) for h,t,l in c["relations"]]
v2=load_model(V2_DIR,expected=EXPECTED_V2)
v2dev=summary(evaluate(v2,old_dev,["causes"]))
del v2;gc.collect();torch.cuda.empty_cache()
best=load_model(WORK/"run/model")
sel=r["selected"]
v3dev=summary(evaluate(best,old_dev,sel["reltypes"],sel["thresholds"]["entity"],sel["thresholds"]["relation"]))
del best;gc.collect();torch.cuda.empty_cache()
r["old_dev_36"]={"before":v2dev,"after":v3dev,"role":"historical diagnostic only"}
save_json(WORK/"run/results.json",r)
print("Historical DEV 36:",v2dev["causes"],"->",v3dev["causes"])
''')
export_code=Path("tools/psyai_v3_export.py").read_text()
setcell(27,export_code+'''
assert r["status"]=="COMPLETED_SYNTHETIC_PILOT"
assert digest(WORK/"run/model/model.safetensors")==r["selected"]["sha256"]
archive=WORK/"v3_model.zip"
with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
    for p in (WORK/"run").rglob("*"):
        if p.is_file() and "best" not in p.parts and "trainer" not in p.parts:
            z.write(p,p.relative_to(WORK/"run"))
    for split in data:z.write(WORK/f"{split}_canonical.json",f"corpus/{split}.json")
encrypt(archive,Path("/content/v3.enc"));archive.unlink()
m=split_export("/content/v3.enc")
print("V3_EXPORT="+json.dumps(m,separators=(",",":")),flush=True)
print("V3_RECEIPT="+json.dumps(r,ensure_ascii=True,separators=(",",":")),flush=True)
''')
setcell(28,"## Экспорт\n\nВыполненный notebook сохраняется средствами Colab CLI. Архивы модели и notebook защищены ключом владельца; SHA-256 частей проверяется при выгрузке. Результат является исследовательским, не релизом PsyAI.")
# Ensure all cells compile before renting GPU.
for c in nb["cells"]:
    if c["cell_type"]=="code":compile("".join(c["source"]),"v3_notebook_cell","exec")
Path("v3_run.ipynb").write_text(json.dumps(nb,ensure_ascii=False,indent=2))
Path("delivery").mkdir(exist_ok=True)
Path("delivery/pre_gpu_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print("V3_NOTEBOOK_SOURCE_PARITY_AND_COMPILE_PASS")
