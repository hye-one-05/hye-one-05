"""Optional local English recognizer for tiny printed quantity units. No API."""
from .privacy import write_cache
import hashlib,io,json,os,re,threading,time
from .config import LOCAL
from .runtime import cache_runtime_root

MODEL='en_PP-OCRv5_mobile_rec'
_engine=None;_lock=threading.Lock()
QUANTITY=re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*(kg|mg|ml|g|l)\b',re.I)
PARTIAL_QUANTITY=re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*(kg|mg|ml|g|l|m)\b',re.I)

def available():return (LOCAL/'models/paddlex/official_models'/MODEL/'inference.pdiparams').is_file()


def early_quantity_eligible(ocr,products):
    """Try a small existing number/unit crop before another full-image scan."""
    from .product_db import identity
    from .front_lookup import norm,sizes
    from .front_fields import canonical_text,name_components
    observed=identity(ocr)
    if sizes(observed['text']):return False
    # A clipped m and a complete mL with the same numeral are compatible:
    # supported_quantity_rows already requires the second recognizer to read
    # the entire mL token. This only schedules that recognition crop sooner.
    partial={(m[1],'ml' if m[2].lower()=='m' else m[2].lower()) for line in ocr.get('lines',[]) if line.get('confidence',0)>=.6
             for m in PARTIAL_QUANTITY.finditer(line['text'])}
    # Conflicting or incomplete quantities must go through broader inspection.
    if len(partial)!=1:return False
    high=norm(canonical_text(observed['text']))
    return any(p.match_policy!='barcode_only' and
               (norm(p.name) in high or name_components(p,observed['lines'])) for p in products)

def _load():
    global _engine
    if _engine is None:
        from paddleocr import TextRecognition
        runtime=cache_runtime_root();os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
        _engine=TextRecognition(model_name=MODEL,model_dir=str(runtime/'models/paddlex/official_models'/MODEL),device='cpu',cpu_threads=4,enable_mkldnn=False)
    return _engine

def supported_quantity_rows(predictions,source_line,box_prefix='E'):
    """Reject cut-off numbers unless the whole numeral was also seen in Korean OCR."""
    numbers=set(re.findall(r'(?<![0-9.])[0-9]+(?:\.[0-9]+)?(?![0-9.])',source_line['text']))
    rows=[]
    for prediction in predictions:
        if prediction['confidence']<.90:continue
        for match in QUANTITY.finditer(prediction['text']):
            if match[1] not in numbers or float(match[1])<=0:continue
            roots=[m[2].lower() for m in PARTIAL_QUANTITY.finditer(source_line['text']) if m[1]==match[1]]
            if not any(unit==match[2].lower() or unit=='m' and match[2].lower()=='ml' for unit in roots):continue
            rows.append({'id':box_prefix+str(len(rows)),'text':match.group(0),'confidence':prediction['confidence'],
                'polygon':prediction['polygon'],'pass_id':'front_latin_quantity','identity_only':True,
                'recognized_line':prediction['text'],'numeric_support':{'quote':source_line['text'],'confidence':source_line['confidence'],'line_id':source_line.get('id')}})
    return rows


def _compatible_quantity_cache(data,ocr):
    """Read-only migration of same-photo v1 evidence; never runs a tile scan."""
    if not ocr.get('front_object_pass'):return None
    from .ocr import OCR_VERSION
    folder=LOCAL/'cache/ocr'
    paths=[folder/(hashlib.sha256(data+(OCR_VERSION+suffix).encode()).hexdigest()+'.json')
           for suffix in ['', '/detail-grid2-scale2-v1']]
    if not all(p.exists() for p in paths):return None
    try:
        base,detail=[json.loads(p.read_text(encoding='utf-8')) for p in paths]
        object_lines=[x for x in ocr['lines'] if x.get('pass_id')=='front_whole_object']
        if not object_lines:return None
        original=base['lines']+detail['lines']+object_lines
        selected=sorted([x for x in original if x.get('confidence',0)>=.6 and re.search(r'[0-9]+\s*(?:ml|m|mg|kg|g|l)\b',x['text'],re.I)],key=lambda x:-x['confidence'])[:12]
        key=hashlib.sha256(data+json.dumps(selected,ensure_ascii=False,sort_keys=True).encode()+b'/front-english-quantity-v1').hexdigest()
        path=folder/(key+'.json')
        if not path.exists():return None
        legacy=json.loads(path.read_text(encoding='utf-8'));rows=[]
        for value in legacy['lines']:
            proof=value.get('numeric_support',{})
            line=next((x for x in selected if x.get('id')==proof.get('line_id') and x['text']==proof.get('quote')),None)
            if line is None:continue
            rows.extend(supported_quantity_rows([{'text':value.get('recognized_line',''),'confidence':value['confidence'],'polygon':value['polygon']}],line,'K'+str(len(rows))+'-'))
        if not rows:return None
        # Discarded tiles may contain contradictory amounts. Do not erase them
        # by reusing only the successful token from an old cache.
        from .front_lookup import sizes
        supported=sizes(' '.join(x['text'] for x in rows))
        visible=sizes(' '.join(x['text'] for x in original if x.get('confidence',0)>=.7))
        if visible and not visible.issubset(supported):return None
        for line in original:
            if line.get('confidence',0)<.7:continue
            for match in PARTIAL_QUANTITY.finditer(line['text']):
                if match[2].lower()=='m' and (float(match[1]),'ml') not in supported:return None
        unique={x['text'].replace(' ','').casefold():x for x in rows}
        return {'engine':MODEL+'/validated-v1-cache','lines':list(unique.values()),'available':True,
                'cache_hit':True,'legacy_cache_validated':True,'recognizers_used':[],
                'recognition_windows':0,'coordinate_space':'normalized_input_pixels'}
    except (OSError,ValueError,KeyError,TypeError):return None

def read_front_quantities(data,ocr):
    if not available():return {'engine':MODEL,'lines':[],'available':False,'cache_hit':True}
    selected=[line for line in ocr.get('lines',[]) if line.get('confidence',0)>=.6 and PARTIAL_QUANTITY.search(line['text'])]
    # Do not scan arbitrary pictures or make up a unit for a date or bare number.
    if not selected:return {'engine':MODEL,'lines':[],'available':True,'cache_hit':True}
    # Two source lines at most; do not reread the same line dozens of times.
    chosen=[]
    for line in sorted(selected,key=lambda x:-x['confidence']):
        if len(line.get('polygon',[]))!=4:continue
        if any(line['polygon']==x['polygon'] for x in chosen):continue
        chosen.append(line)
        if len(chosen)==2:break
    selected=chosen
    key=hashlib.sha256(data+json.dumps(selected,ensure_ascii=False,sort_keys=True).encode()+b'/front-rectified-quantity-v2').hexdigest()
    folder=LOCAL/'cache/ocr';folder.mkdir(parents=True,exist_ok=True);path=folder/(key+'.json')
    if path.exists():return {**json.loads(path.read_text(encoding='utf-8')),'cache_hit':True}
    previous=_compatible_quantity_cache(data,ocr)
    if previous:return previous
    from PIL import Image
    import cv2,numpy as np
    image=np.asarray(Image.open(io.BytesIO(data)).convert('RGB'))[:,:,::-1]
    rows=[];regions=[];metadata=[];started=time.perf_counter()
    for line in selected:
        points=np.asarray(line['polygon'],dtype='float32')
        width=max(np.linalg.norm(points[1]-points[0]),np.linalg.norm(points[2]-points[3]))
        height=max(np.linalg.norm(points[3]-points[0]),np.linalg.norm(points[2]-points[1]))
        if width<8 or height<3:continue
        width=min(1280,max(8,round(width*48/height)))
        matrix=cv2.getPerspectiveTransform(points,np.float32([[0,0],[width,0],[width,48],[0,48]]))
        rect=cv2.warpPerspective(image,matrix,(width,48),borderMode=cv2.BORDER_REPLICATE)
        weights=[1.8 if '가'<=c<='힣' else .5 if c.isspace() else 1 for c in line['text']]
        match=PARTIAL_QUANTITY.search(line['text'])
        start=sum(weights[:match.start()])/sum(weights);end=sum(weights[:match.end()])/sum(weights)
        spans=[(0,1),(max(0,start-.06),min(1,end+.06)),(max(0,start-.12),min(1,end+.12)),(max(0,start-.06),1)]
        seen=set()
        for left,right in spans:
            a=round(width*left);b=max(a+1,round(width*right))
            if (a,b) in seen:continue
            seen.add((a,b));regions.append(rect[:,a:b]);metadata.append(line)
    with _lock:
        from . import ingredient_rows
        from contextlib import nullcontext
        engines=[('korean',ingredient_rows._load_recognizer),('english',_load)]
        used=[]
        for name,load in engines:
            if not regions:break
            # The Korean recognizer is shared with label-row recovery, whose
            # predictor must not be entered concurrently by another request.
            with ingredient_rows._lock if name=='korean' else nullcontext():
                predictions=list(load().predict(regions,batch_size=8))
            used.append(name)
            for result,line in zip(predictions,metadata):
                value={'text':str(result['rec_text']),'confidence':round(float(result['rec_score']),4),'polygon':line['polygon']}
                rows.extend(supported_quantity_rows([value],line,box_prefix='Q'+str(len(rows))+'-'))
            if rows:break
    # Only literal quantity tokens are returned; no ingredient/food claim enters.
    unique={}
    for row in rows:
        token=row['text'].replace(' ','').casefold()
        if token not in unique or row['confidence']>unique[token]['confidence']:unique[token]=row
    output={'engine':MODEL+'/rectified-ko-en-v2','lines':list(unique.values()),'available':True,'cache_hit':False,'recognizers_used':used,
            'recognition_windows':len(regions),'latency_seconds':round(time.perf_counter()-started,3),'coordinate_space':'normalized_input_pixels'}
    write_cache(path,json.dumps(output,ensure_ascii=False,indent=2));return output
