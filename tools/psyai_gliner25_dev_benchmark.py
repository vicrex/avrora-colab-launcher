# Synthetic DEV only; fixture is appended by the trusted launcher at runtime.
import hashlib,json,os,subprocess,sys,time,tempfile,platform,importlib.metadata
from pathlib import Path
MARK="GLINER25_DEV_RECEIPT="
MODEL="fastino/gliner2.5-multi-v1"
REV="7b005274e82da37dcf1f5fd9d6a2ef413c6a004c"
LABELS=["situation","body","emotion","thought","belief","action","goal","resource","exception","outcome","need","intention"]
DESCRIPTIONS=["An explicitly described event, circumstance or interpersonal situation experienced by a person","A reported physical or bodily sensation, such as tension, trembling, pain or a racing heartbeat","An explicitly expressed emotional state, such as fear, anger, sadness, joy, shame or anxiety","An explicitly expressed thought, appraisal or interpretation of a particular situation","An expressed enduring personal belief, assumption or conviction about oneself, other people or the world","An explicitly described behavior or action performed by a person","A desired future result that a person wants to achieve","A personal strength, coping skill, supportive relationship or other source of psychological support","An explicitly described occasion when a recurring problem was absent, reduced or handled differently","An explicitly described result or consequence of an action, event or situation","An explicitly expressed personal or psychological need, such as safety, acceptance, autonomy or support","An explicitly expressed plan, decision or willingness to perform a future action"]
def sha(p):
 h=hashlib.sha256()
 with open(p,"rb") as f:
  for c in iter(lambda:f.read(1048576),b""):h.update(c)
 return h.hexdigest()
def metrics(g,p):
 t=len(g&p);f=len(p-g);n=len(g-p)
 return dict(tp=t,fp=f,fn=n,precision=t/max(1,t+f),recall=t/max(1,t+n),f1=2*t/max(1,2*t+f+n))
def coord(x,txt):
 a,b=x["start"],x["end"]
 if not (isinstance(a,int) and isinstance(b,int) and 0<=a<b<=len(txt) and txt[a:b]==x["text"]):raise ValueError("INVALID_SPAN_COORDINATES")
 return a,b
def eval_profile(model,cases,lab,name,torch):
 start=time.monotonic()
 schema=model.create_schema().entities(lab).relations({"causes":{"threshold":.75}})
 gs=set();ps=set();gr=set();pr=set();gu=set();pu=set();unlinked=0;empty=0;rows=[]
 for c in cases:
  txt=c["text"];cid=c["id"]
  with torch.inference_mode():
   result=model.extract(txt,schema,include_spans=True,include_confidence=True,overlap_policy="allow")
  if "entities" not in result or "relation_extraction" not in result: raise ValueError("MISSING_OUTPUT_SECTION")
  gold={}
  for e in c["gold_spans"]:
   q=e["text"];a=txt.index(q);assert txt.count(q)==1;b=a+len(q); k=(a,b,e["label"]);gold[e["id"]]=k;gs.add((cid,*k))
  pred={}
  for label,es in result["entities"].items():
   assert label in LABELS
   for e in es:
    a,b=coord(e,txt);ps.add((cid,a,b,label));pred.setdefault((a,b),set()).add(label)
  empty+=not pred
  for e in c["gold_relations"]:
   h,t=gold[e["head_span_id"]],gold[e["tail_span_id"]]
   gr.add((cid,h,t));gu.add((cid,h[:2],t[:2]))
  for e in result["relation_extraction"].get("causes",[]):
   h,t=coord(e["head"],txt),coord(e["tail"],txt);pu.add((cid,h,t))
   if h not in pred or t not in pred:unlinked+=1
   for hl in pred.get(h,{"UNLINKED"}):
    for tl in pred.get(t,{"UNLINKED"}):pr.add((cid,(*h,hl),(*t,tl)))
  rows.append(dict(id=cid,entities=sorted([x[1:] for x in ps if x[0]==cid]),relations=sorted([x[1:] for x in pr if x[0]==cid])))
 assert len(gs)==58 and len(gr)==7 and len(cases)==36
 return dict(profile=name,span=metrics(gs,ps),relation=metrics(gr,pr),untyped_relation=metrics(gu,pu),unlinked=unlinked,empty=empty,elapsed=time.monotonic()-start,per_category={l:metrics({x for x in gs if x[-1]==l},{x for x in ps if x[-1]==l}) for l in LABELS})
def main(cases,fixture_sha):
 t=time.monotonic();receipt=dict(status="FAIL",model=MODEL,revision=REV,fixture_sha256=fixture_sha,profiles=[],stage="install",runtime="colab_cpu",python=platform.python_version())
 try:
  subprocess.run([sys.executable,"-m","pip","install","-q","gliner2[local]==2.2.0"],check=True,timeout=240)
  import torch
  from huggingface_hub import snapshot_download
  from gliner2 import AutoExtractor
  torch.set_num_threads(2)
  receipt.update(stage="download",torch=torch.__version__,gliner2=importlib.metadata.version("gliner2"),cpu_count=os.cpu_count())
  with tempfile.TemporaryDirectory(prefix="psyai_gliner25_") as tmp:
   path=snapshot_download(MODEL,revision=REV,local_dir=tmp,allow_patterns=["config.json","encoder_config/config.json","model.safetensors","tokenizer.json","tokenizer_config.json"],token=False)
   receipt.update(stage="load",weights_sha256=sha(Path(path)/"model.safetensors"))
   model=AutoExtractor.from_pretrained(path,map_location="cpu")
   model.eval()
   receipt.update(stage="infer",model_class=type(model).__name__,device=str(next(model.parameters()).device))
   assert receipt["model_class"]=="BoundaryExtractor" and receipt["device"]=="cpu"
   for name,lab in [("plain",LABELS),("descriptions",dict(zip(LABELS,DESCRIPTIONS)))]:
    receipt["profiles"].append(eval_profile(model,cases,lab,name,torch))
   receipt.update(status="COMPLETED_DIAGNOSTIC",stage="done")
 except Exception as e:
  receipt.update(error_type=type(e).__name__)
  # No private texts, model output or credentials printed.
 receipt["wall_seconds"]=time.monotonic()-t
 receipt["receipt_sha256"]=hashlib.sha256(json.dumps(receipt,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
 print(MARK+json.dumps(receipt,ensure_ascii=True,separators=(",",":")),flush=True)
 return 0 if receipt["status"]=="COMPLETED_DIAGNOSTIC" else 1
