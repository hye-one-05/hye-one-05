"""Offline diagnostic of bounded OCR regions, not evaluation results."""
import argparse,io,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
os.environ['EYES_OFFLINE_DEMO']='1'
os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
from eyes import ocr,ingredient_rows
from eyes.imaging import prepare_image
from eyes.privacy import retention_scope
from PIL import Image
import cv2,numpy as np

parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['lines','bands','mkldnn']);args=parser.parse_args()
rows=json.loads((ROOT/'experiments/front_refine_v5/diagnostic.json').read_text(encoding='utf-8'))
output=[]
with retention_scope(False):
 if args.mode=='mkldnn':
  from paddleocr import PaddleOCR
  from eyes.runtime import cache_runtime_root
  model=cache_runtime_root()/'models/paddlex/official_models'
  data,_=prepare_image((ROOT/rows[7]['path']).read_bytes());pixels=np.asarray(Image.open(io.BytesIO(data)).convert('RGB'))[:,:,::-1]
  for enabled in [False,True]:
   try:
    start=time.perf_counter();engine=PaddleOCR(lang='korean',ocr_version='PP-OCRv5',device='cpu',cpu_threads=4,text_detection_model_name='PP-OCRv5_mobile_det',text_detection_model_dir=str(model/'PP-OCRv5_mobile_det'),text_recognition_model_name='korean_PP-OCRv5_mobile_rec',text_recognition_model_dir=str(model/'korean_PP-OCRv5_mobile_rec'),use_doc_orientation_classify=False,use_doc_unwarping=False,use_textline_orientation=False,enable_mkldnn=enabled,text_det_limit_side_len=1280,text_det_limit_type='max')
    print('initialized',enabled,time.perf_counter()-start,flush=True)
    for repeat in range(3):
     start=time.perf_counter();r=list(engine.predict(pixels))[0];value={'mkldnn':enabled,'repeat':repeat,'seconds':time.perf_counter()-start,'texts':r['rec_texts'],'scores':[float(x) for x in r['rec_scores']]};output.append(value);print(json.dumps(value,ensure_ascii=False),flush=True)
   except Exception as e:print(type(e).__name__,str(e)[:500],flush=True)
 else:
  engine=ingredient_rows._load_recognizer() if args.mode=='lines' else ocr._load_engine()
  for row in rows:
   data,_=prepare_image((ROOT/row['path']).read_bytes());image=np.asarray(Image.open(io.BytesIO(data)).convert('RGB'))[:,:,::-1];regions=[];meta=[];seen=set();start=time.perf_counter()
   if args.mode=='lines':
    for line in row['lines']:
     if line.get('pass_id')=='front_whole_object' or line['confidence']<.45:continue
     pts=np.array(line['polygon'],dtype='float32');w=max(np.linalg.norm(pts[1]-pts[0]),np.linalg.norm(pts[2]-pts[3]));h=max(np.linalg.norm(pts[3]-pts[0]),np.linalg.norm(pts[2]-pts[1]));w=round(w*48/max(1,h))
     if w<10:continue
     rect=cv2.warpPerspective(image,cv2.getPerspectiveTransform(pts,np.float32([[0,0],[w,0],[w,48],[0,48]])),(w,48),borderMode=cv2.BORDER_REPLICATE)
     for pad in [0,6]:
      crop=cv2.copyMakeBorder(rect,2,2,pad,pad,cv2.BORDER_REPLICATE)
      regions.append(crop);meta.append({'source':line,'pad':pad})
    preds=list(engine.predict(regions,batch_size=8)) if regions else []
    values=[{'text':p['rec_text'],'confidence':float(p['rec_score']),**m} for p,m in zip(preds,meta)]
   else:
    x0,y0,x1,y1=row['crop_box'];h=y1-y0;values=[]
    # Generic lower packaging band; no product ID or expected quantity supplied.
    top=round(y0+h*.70);crop=image[top:y1,x0:x1];scale=min(4.,800/max(crop.shape[:2]));crop=cv2.resize(crop,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
    result=list(engine.predict(crop,text_det_thresh=.15,text_det_box_thresh=.35))[0]
    for t,s,p in zip(result['rec_texts'],result['rec_scores'],result['rec_polys']):
     values.append({'text':t,'confidence':float(s),'polygon':[[round(float(x)/scale+x0),round(float(y)/scale+top)] for x,y in p]})
   value={'index':row['index'],'name':row['name'],'seconds':round(time.perf_counter()-start,4),'values':values};output.append(value);print(json.dumps(value,ensure_ascii=False),flush=True)
 (ROOT/f'experiments/front_refine_v5/probe_{args.mode}.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
