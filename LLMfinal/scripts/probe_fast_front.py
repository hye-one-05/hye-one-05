"""Check short early quantity and one anchored-logo tile on known photos."""
import io,json,os,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
os.environ['EYES_OFFLINE_DEMO']='1';os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import ocr,front_latin
from eyes.privacy import retention_scope
from eyes.imaging import prepare_image
from validate_performance import EmptyOCRCache
from PIL import Image
import numpy as np
rows=json.loads((ROOT/'experiments/front_refine_v5/diagnostic.json').read_text(encoding='utf-8'));results=[]
with retention_scope(False),patch.object(front_latin,'LOCAL',EmptyOCRCache(ROOT/'experiments/front_refine_v5/empty_probe')):
 for i in [7,4]:
  row=rows[i];data,_=prepare_image((ROOT/row['path']).read_bytes());base={'lines':[x for x in row['lines'] if x.get('pass_id')!='front_whole_object']}
  start=time.perf_counter();q=front_latin.read_front_quantities(data,base);print('quantity',i,time.perf_counter()-start,json.dumps(q,ensure_ascii=False),flush=True);results.append({'index':i,'quantity':q})
 row=rows[7];data,_=prepare_image((ROOT/row['path']).read_bytes());image=Image.open(io.BytesIO(data)).convert('RGB');seed=next(x for x in row['lines'] if x['text']=='002U');w=round(image.width*.6);h=round(image.height*.6);left=min(image.width-w,min(x for x,y in seed['polygon']));top=min(image.height-h,min(y for x,y in seed['polygon']));crop=image.crop((left,top,left+w,top+h)).resize((w*2,h*2))
 start=time.perf_counter();r=list(ocr._load_engine().predict(np.asarray(crop)[:,:,::-1]))[0]
 values=[{'text':t,'confidence':float(c),'polygon':[[round(float(x)/2+left),round(float(y)/2+top)] for x,y in p]} for t,c,p in zip(r['rec_texts'],r['rec_scores'],r['rec_polys'])]
 results.append({'tile_box':[left,top,left+w,top+h],'seconds':time.perf_counter()-start,'values':values});print(json.dumps(results[-1],ensure_ascii=False),flush=True)
(ROOT/'experiments/front_refine_v5/probe_fast.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
