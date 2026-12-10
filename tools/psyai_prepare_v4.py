"""V4 source parity and CPU corpus preflight. No GPU allocated here."""
import ast,json,sys
from pathlib import Path
src=Path("private_psyai")
sys.path.insert(0,str(src/"tools"))
import psyai_gliner_v3_corpus_10000 as corpus
import psyai_gliner_v4_train as v4
nb=json.loads((src/"notebooks/PsyAI_GLiNER_Relex_Training_V4.ipynb").read_text())
assert len(nb["cells"])==12
node=ast.parse("".join(nb["cells"][4]["source"])).body
assignment=next(x for x in node if isinstance(x,ast.Assign) and isinstance(x.targets[0],ast.Name) and x.targets[0].id=="SOURCES")
embedded=json.loads(ast.literal_eval(assignment.value.args[0]))
assert set(embedded)=={"psyai_gliner_gpu_pilot.py","psyai_gliner_gpu_v2.py","psyai_gliner_v3_pilot.py","psyai_gliner_v3_corpus_10000.py","psyai_gliner_v3_train_10000.py","psyai_gliner_v4_challenge.py","psyai_gliner_v4_train.py"}
for p,s in embedded.items():assert s==(src/"tools"/p).read_text(encoding="utf8"),p
data,manifest=corpus.build_full()
new,newmeta=v4.prepare_sets(data,manifest)
print("V4_CPU_CHALLENGE="+json.dumps(newmeta,separators=(",",":")),flush=True)
def setcell(i,text):
    assert nb["cells"][i]["cell_type"]=="code"
    nb["cells"][i]["source"]=text.splitlines(True)
setcell(2,'''WORK=Path('/content/psyai_v4')
assert (WORK/'bootstrap_receipt.json').is_file()
assert not (WORK/'run/results.json').exists()
V3_DIR=WORK/'v3_model'
''')
export_code=Path("tools/psyai_v3_export.py").read_text()
setcell(11,export_code+'''
assert r["status"]=="COMPLETED_SYNTHETIC_V4"
assert v3.digest(WORK/"run/model/model.safetensors")==r["candidate"]["sha256"]
archive=WORK/"v4_model.zip"
with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
    for p in (WORK/"run").rglob("*"):
        if p.is_file():z.write(p,p.relative_to(WORK/"run"))
encrypt(archive,Path("/content/v4.enc"));archive.unlink()
m=split_export("/content/v4.enc")
print("V4_EXPORT="+json.dumps(m,separators=(",",":")),flush=True)
# Full result is persisted inside encrypted model, public logs carry aggregate metrics only.
def slim(m):
    return {k:m[k] for k in ("ner","causes","causes_untyped","coverage","negative_windows","false_cause_windows","false_cause_rate","thresholds","synthetic_cases")}
receipt={k:r[k] for k in ("status","scope","product_acceptance","independent_review","source_weight_sha256","gpu","runtime","fresh_challenge","epochs","steps","training_seconds","elapsed_seconds","decision_on_validation","quality")}
receipt["mining"]={k:v for k,v in r["mining"].items() if k!="groups"}
receipt["mining"]["groups"]={k:{q:v[q] for q in ("requested","actual")} for k,v in r["mining"]["groups"].items()}
receipt["candidate"]={k:r["candidate"][k] for k in ("epoch","step","sha256")}
receipt["candidate"]["thresholds"]=r["candidate"]["choice"]["thresholds"]
receipt["baseline_thresholds"]=r["baseline_choice"]["thresholds"]
for key in ("v3_fixed","v3_calibrated","v4"):
    receipt[key]={k:slim(v) for k,v in r[key].items()}
print("V4_RECEIPT="+json.dumps(receipt,ensure_ascii=True,separators=(",",":")),flush=True)
''')
for c in nb["cells"]:
    if c["cell_type"]=="code":compile("".join(c["source"]),"v4_cell","exec")
Path("v4_run.ipynb").write_text(json.dumps(nb,ensure_ascii=False,indent=2))
Path("delivery").mkdir(exist_ok=True)
Path("delivery/pre_gpu_manifest.json").write_text(json.dumps(newmeta,ensure_ascii=False,indent=2))
print("V4_NOTEBOOK_PARITY_CPU_PASS")
