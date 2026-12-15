"""Read headed ingredient rows without relying on table text detection.

Pixels are only cropped, never rewritten. Regions come from OCR headings,
not a requested ingredient, a profile, a product ID or reference annotations.
"""
from .privacy import write_cache
import hashlib,io,json,re,threading,time
from .config import LOCAL
from .runtime import cache_runtime_root

VERSION='ingredient-row-recognition-v3'
_recognizer=None
_lock=threading.Lock()


def _load_recognizer():
    global _recognizer
    if _recognizer is None:
        from paddleocr import TextRecognition
        _recognizer=TextRecognition(model_name='korean_PP-OCRv5_mobile_rec',
            model_dir=str(cache_runtime_root()/'models/paddlex/official_models/korean_PP-OCRv5_mobile_rec'),
            device='cpu',cpu_threads=4,enable_mkldnn=False)
    return _recognizer


def row_windows(image,lines):
    """At most 48 overlapping recognition windows on bright horizontal tables."""
    import cv2,numpy as np
    windows=[];regions=set()
    for line in lines:
        text=re.sub(r'\s','',line['text'])
        if line['confidence']<.7 or not re.search(r'원재료명|원재료및함량|성분명및함량',text):continue
        p=line['polygon'];x0=min(x for x,y in p);x1=max(x for x,y in p);y0=min(y for x,y in p);y1=max(y for x,y in p);h=y1-y0
        if h<8 or abs(p[1][1]-p[0][1])>max(3,(x1-x0)*.08):continue
        left=max(0,x0);top=max(0,y0);right=min(image.width,round(x0+max((x1-x0)*6,h*35)));bottom=min(image.height,round(y1+h*18))
        region=(left,top,right,bottom)
        if region in regions or right-left<100 or bottom-top<h:continue
        regions.add(region)
        gray=cv2.cvtColor(np.asarray(image.crop(region)),cv2.COLOR_RGB2GRAY)
        if float(np.median(gray))<140:continue
        _,ink=cv2.threshold(gray,0,1,cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
        vertical=ink.mean(axis=0)>.75
        # Stop at a table border to avoid reading another panel as ingredients.
        stops=np.flatnonzero(vertical & (np.arange(ink.shape[1])>max(x1-x0,h*3)))
        if len(stops):right=left+int(stops[0]);ink=ink[:,:int(stops[0])];vertical=vertical[:int(stops[0])]
        if ink.shape[1]<100:continue
        ink[:,vertical]=0;ink[ink.mean(axis=1)>.8,:]=0
        active=ink.sum(axis=1)>=max(4,ink.shape[1]*.01)
        # Dense rows may have only one blank pixel between them. Never close
        # that gap. If glyphs touch, split only at a clear low-ink valley.
        gap=0;indices=np.flatnonzero(active)
        if not len(indices):continue
        spans=[];a=b=int(indices[0])
        for value in indices[1:]:
            value=int(value)
            if value-b<=gap+1:b=value
            else:spans.append((a,b+1));a=b=value
        spans.append((a,b+1));separated=[];counts=ink.sum(axis=1)
        for a,b in spans:
            if b-a<=h*1.25:separated.append((a,b));continue
            count=max(2,round((b-a)/h));cuts=[a];valid=True
            for j in range(1,count):
                center=a+(b-a)*j/count;lo=max(a+1,round(center-h*.25));hi=min(b-1,round(center+h*.25))
                if hi<=lo:valid=False;break
                cut=lo+int(counts[lo:hi].argmin())
                if counts[cut]>max(4,float(counts[a:b].max())*.25):valid=False;break
                cuts.append(cut)
            if valid:
                cuts.append(b);separated.extend(zip(cuts,cuts[1:]))
            elif b-a<=h*1.8:separated.append((a,b))
        for a,b in separated:
            rh=b-a
            if not h*.3<=rh<=h*1.8:continue
            row_top=max(top,top+a-2);row_bottom=min(bottom,top+b+2)
            # Half-window overlap keeps long compound words inside at least
            # one crop instead of treating a clipped suffix as a new word.
            width=min(640,max(220,rh*20));overlap=min(width//2,rh*10);stride=max(1,width-overlap)
            starts=list(range(left,max(left+1,right-width+1),stride));last=max(left,right-width)
            if not starts or starts[-1]!=last:starts.append(last)
            for x in starts:
                end=min(right,x+width)
                windows.append({'box':[x,row_top,end,row_bottom],'partial_left':x>left,'partial_right':end<right,'context_heading':line['text']})
                if len(windows)>=48:return windows
    return windows


def read_ingredient_rows(data,lines):
    from PIL import Image
    import numpy as np
    geometry=[{'text':r['text'],'confidence':r['confidence'],'polygon':r['polygon']} for r in lines if '원재료' in r['text'] or '성분명' in r['text']]
    key=hashlib.sha256(data+VERSION.encode()+json.dumps(geometry,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    path=LOCAL/'cache/ingredient_rows'/f'{key}.json';path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():return {**json.loads(path.read_text(encoding='utf-8')),'cache_hit':True}
    started=time.perf_counter();image=Image.open(io.BytesIO(data)).convert('RGB');windows=row_windows(image,lines);output=[]
    if windows:
        with _lock:
            recognizer=_load_recognizer()
            crops=[np.asarray(image.crop(r['box'])) for r in windows]
            results=recognizer.predict(input=crops,batch_size=4)
            for index,(window,result) in enumerate(zip(windows,results)):
                if not str(result['rec_text']).strip():continue
                x0,y0,x1,y1=window['box']
                output.append({'id':f'R{index+1:03d}','text':str(result['rec_text']),'confidence':round(float(result['rec_score']),4),
                               'polygon':[[x0,y0],[x1,y0],[x1,y1],[x0,y1]],'pass_id':VERSION,
                               'partial_left':window['partial_left'],'partial_right':window['partial_right'],'context_heading':window['context_heading']})
    value={'engine':VERSION,'lines':output,'windows':len(windows),'latency_seconds':round(time.perf_counter()-started,3),'cache_hit':False,'coordinate_space':'normalized_input_pixels'}
    write_cache(path,json.dumps(value,ensure_ascii=False,indent=2));return value
