"""Pixel crops around a detected mixed-script logo, without DB text input."""
import io,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import ingredient_rows,front_latin
from eyes.imaging import prepare_image
from PIL import Image
import cv2,numpy as np
rows=json.loads((ROOT/'experiments/front_refine_v5/diagnostic.json').read_text(encoding='utf-8'))
row=rows[7];data,_=prepare_image((ROOT/row['path']).read_bytes());image=np.asarray(Image.open(io.BytesIO(data)).convert('RGB'))[:,:,::-1]
seed=next(x for x in row['lines'] if x['text']=='002U');pts=seed['polygon'];x0=min(x for x,y in pts);x1=max(x for x,y in pts);y0=min(y for x,y in pts);y1=max(y for x,y in pts);w=x1-x0;h=y1-y0
regions=[];meta=[]
for part in [(0,.5),(.5,1),(0,1)]:
 for expansion in [.5,1]:
  box=[max(0,round(x0+w*part[0]-w*.05)),max(0,round(y0-h*.3)),min(image.shape[1],round(x0+w*part[1]+w*.05)),min(image.shape[0],round(y1+h*expansion))]
  a,b,c,d=box;regions.append(image[b:d,a:c]);meta.append({'box':box,'part':part,'expansion':expansion})
output=[]
for lang,engine in [('ko',ingredient_rows._load_recognizer()),('en',front_latin._load())]:
 start=time.perf_counter();preds=list(engine.predict(regions,batch_size=8))
 for p,m in zip(preds,meta):output.append({'language':lang,'text':p['rec_text'],'confidence':float(p['rec_score']),**m})
 print(lang,round(time.perf_counter()-start,4),flush=True)
print(json.dumps(output,ensure_ascii=False,indent=2),flush=True)
(ROOT/'experiments/front_refine_v5/probe_logo_splits.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
