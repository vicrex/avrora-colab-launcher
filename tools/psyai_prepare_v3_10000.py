"""Verify the frozen 10k corpus and prepare a real executed Colab notebook."""
import ast,json,sys
from pathlib import Path
src=Path("private_psyai")
sys.path.insert(0,str(src/"tools"))
import psyai_gliner_v3_corpus_10000 as corpus
import psyai_gliner_v3_train_10000 as full
nb=json.loads((src/"notebooks/PsyAI_GLiNER_Relex_Training_10000.ipynb").read_text())
assert len(nb["cells"])==16
# Extract embedded source literal without executing notebook.
node=ast.parse("".join(nb["cells"][4]["source"])).body
assignment=next(x for x in node if isinstance(x,ast.Assign) and isinstance(x.targets[0],ast.Name) and x.targets[0].id=="SOURCES")
embedded=json.loads(ast.literal_eval(assignment.value.args[0]))
assert set(embedded)=={"psyai_gliner_gpu_pilot.py","psyai_gliner_gpu_v2.py","psyai_gliner_v3_pilot.py","psyai_gliner_v3_corpus_10000.py","psyai_gliner_v3_train_10000.py"}
for p,s in embedded.items():assert s==(src/"tools"/p).read_text(encoding="utf8"),p
data,manifest=corpus.build_full()
full.attest_corpus(data,manifest)
print("FULL_CPU_CORPUS_PASS="+json.dumps(manifest,separators=(",",":")),flush=True)
def setcell(i,text):
    assert nb["cells"][i]["cell_type"]=="code"
    nb["cells"][i]["source"]=text.splitlines(True)
setcell(2,'''WORK=Path('/content/psyai_v3')
WORK.mkdir(exist_ok=True,parents=True)
EPOCHS=3
assert (WORK/'bootstrap_receipt.json').is_file()
assert not (WORK/'run/results.json').exists()
print("Exact V2 checkpoint restored by the launcher.")
''')
setcell(8,'''V2_DIR=v3.attest_model_dir(WORK/'v2_model')
pilot=json.loads(Path('/content/v3_pilot_selection.json').read_text(encoding='utf8'))
print("V2 model SHA:",v3.digest(V2_DIR/'model.safetensors'))
print("Pilot configuration:",full.selection(pilot))
''')
export_code=Path("tools/psyai_v3_export.py").read_text()
setcell(14,export_code+'''
assert r["status"]=="COMPLETED_SYNTHETIC_10000"
assert r["manifest"]["train"]["rows"]==10000
assert v3.digest(WORK/"run/model/model.safetensors")==r["selected"]["sha256"]
archive=WORK/"v3_10000_model.zip"
with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
    for p in (WORK/"run").rglob("*"):
        if p.is_file() and "best" not in p.parts and "trainer" not in p.parts:z.write(p,p.relative_to(WORK/"run"))
    for p in corpus_dir.glob("*.json"):z.write(p,"corpus/"+p.name)
encrypt(archive,Path("/content/v3.enc"));archive.unlink()
m=split_export("/content/v3.enc")
print("V3_EXPORT="+json.dumps(m,separators=(",",":")),flush=True)
print("V3_RECEIPT="+json.dumps(r,ensure_ascii=True,separators=(",",":")),flush=True)
''')
nb["cells"][0]["source"]=["# PsyAI V3 / фактический Colab запуск на 10 000 примерах\n","10 000 train / 500 validation / 500 locked test. Точные исходные веса V2. Один fit по выбранной на пилоте конфигурации. Корпус синтетический; независимая экспертная разметка не выполнена. Для ручного воспроизведения см. оригинальный notebook.\n"]
for c in nb["cells"]:
    if c["cell_type"]=="code":compile("".join(c["source"]),"full_v3_cell","exec")
Path("v3_run.ipynb").write_text(json.dumps(nb,ensure_ascii=False,indent=2))
Path("delivery").mkdir(exist_ok=True)
Path("delivery/pre_gpu_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print("FULL_NOTEBOOK_SOURCE_PARITY_AND_COMPILE_PASS")
