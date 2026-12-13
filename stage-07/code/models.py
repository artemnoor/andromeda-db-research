from pathlib import Path
import requests,json,time,hashlib
for model in ['intfloat/multilingual-e5-small','Qwen/Qwen2.5-0.5B-Instruct']:
 d=Path('lab')/model.split('/')[-1];d.mkdir(exist_ok=True)
 url='https://huggingface.co/'
 meta=Path('input')/(d.name+'.json')
 if not meta.exists():
  r=requests.get(url+'api/models/'+model+'?blobs=true',timeout=40);r.raise_for_status()
  info=r.json()
  files={t['rfilename']:t.get('lfs',{}).get('sha256','') for t in info['siblings'] if t['rfilename'] in ['config.json','model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','sentencepiece.bpe.model','merges.txt','vocab.json','generation_config.json']}
  meta.write_text(json.dumps(dict(model=model,sha=info['sha'],files=files),indent=2))
 info=json.loads(meta.read_text())
 for f,sha in info['files'].items():
  p=d/f
  if p.is_file():continue
  for i in range(3):
   try:
    with requests.get(url+model+'/resolve/'+info['sha']+'/'+f+'?download=true&step='+str(i),stream=True,timeout=60) as r:
     print(model,f,r.status_code,flush=True)
     r.raise_for_status()
     h=hashlib.sha256()
     with (d/'part').open('wb') as o:
      for b in r.iter_content(2**20):o.write(b);h.update(b)
     if sha:assert h.hexdigest()==sha
     (d/'part').replace(p)
     break
   except Exception as e:print(type(e).__name__);time.sleep(2)
