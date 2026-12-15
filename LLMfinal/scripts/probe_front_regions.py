"""Probe lower-band English quantity OCR and uncertain mixed-script logos."""
import io,json,os,re,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import ocr,front_latin
from eyes.imaging import prepare_image
from PIL import Image
import cv2,numpy as np
rows=json.loads((ROOT/'experiments/front_refine_v5/diagnostic.json').read_text(encoding='utf-8'))
bands=json.loads((ROOT/'experiments/front_refine_v5/probe_bands.json').read_text(encoding='utf-8'))
engine=front_latin._load();det=ocr._load_engine();output=[]
for row,band in zip(rows,bands):
 data,_=prepare_image((ROOT/row['path']).read_bytes());image=np.asarray(Image.open(io.BytesIO(data)).convert('RGB'))[:,:,::-1];regions=[];meta=[];start=time.perf_counter()
 for line in band['values']:
  pts=np.float32(line['polygon']);w=max(np.linalg.norm(pts[1]-pts[0]),np.linalg.norm(pts[2]-pts[3]));h=max(np.linalg.norm(pts[3]-pts[0]),np.linalg.norm(pts[2]-pts[1]));w=round(w*48/max(1,h))
  if w<15:continue
  rect=cv2.warpPerspective(image,cv2.getPerspectiveTransform(pts,np.float32([[0,0],[w,0],[w,48],[0,48]])),(w,48),borderMode=cv2.BORDER_REPLICATE)
  for pad in [0,6]:regions.append(cv2.copyMakeBorder(rect,2,2,pad,pad,cv2.BORDER_REPLICATE));meta.append({'source':line,'pad':pad})
 predictions=list(engine.predict(regions,batch_size=8)) if regions else []
 values=[{'text':p['rec_text'],'confidence':float(p['rec_score']),**m} for p,m in zip(predictions,meta)]
 logos=[]
 for line in row['lines']:
  if not re.search('[0-9]',line['text']) or not re.search('[a-zA-Z]',line['text']) or not .5<=line['confidence']<.9 or len(line['text'])>12:continue
  pts=line['polygon'];x0=min(x for x,y in pts);x1=max(x for x,y in pts);y0=min(y for x,y in pts);y1=max(y for x,y in pts);w=x1-x0;h=y1-y0
  for pad in [.1,.4]:
   left=max(0,round(x0-w*pad));right=min(image.shape[1],round(x1+w*pad));top=max(0,round(y0-h*.6));bottom=min(image.shape[0],round(y1+h*.6));crop=image[top:bottom,left:right];s=min(4,640/max(crop.shape[:2]));crop=cv2.resize(crop,None,fx=s,fy=s,interpolation=cv2.INTER_CUBIC)
   pred=list(det.predict(crop,text_det_box_thresh=.4))[0]
   logos.extend({'text':t,'confidence':float(c),'source':line['text'],'pad':pad,'polygon':[[round(float(x)/s+left),round(float(y)/s+top)] for x,y in p]} for t,c,p in zip(pred['rec_texts'],pred['rec_scores'],pred['rec_polys']))
 result={'index':row['index'],'seconds':round(time.perf_counter()-start,4),'quantities':values,'logos':logos};output.append(result)
 print(json.dumps(result,ensure_ascii=False),flush=True)
(ROOT/'experiments/front_refine_v5/probe_regions.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
