"""Local enlarged OCR of small warning panels, selected from OCR anchors."""
from .privacy import write_cache
import hashlib,io,json,re,time
from .config import LOCAL
from .ingredient_rows import _load_recognizer, _lock as recognizer_lock

VERSION='allergen-panel-rows-scale3-v3'


def warning_regions(image,lines):
    import numpy as np
    gray=np.asarray(image.convert('L'));regions=[]
    for line in lines:
        text=re.sub(r'\s','',line['text'])
        if line['confidence']<.7 or not ('품목보고번호' in text or '함유' in text):continue
        p=line['polygon'];x0=min(x for x,y in p);x1=max(x for x,y in p);y0=min(y for x,y in p);y1=max(y for x,y in p);h=y1-y0
        if h<8 or h>image.height*.08:continue
        top=max(0,y0-h);bottom=min(image.height,y1+9*h)
        left=max(0,x0-4*h);right=min(image.width,x1+8*h)
        # Require a narrow bordered panel; do not enlarge an unrelated column.
        dark=(gray[top:bottom,left:right]<100).mean(axis=0)
        borders=np.flatnonzero(dark>.8)+left
        before=borders[borders<=x0];after=borders[borders>=x1]
        if not len(before) or not len(after):continue
        a=int(before[-1])+1;b=int(after[0])
        if not 5*h<=b-a<=22*h:continue
        region=[a,max(0,y0-2),b,bottom]
        if any(abs(a-r['box'][0])<h and abs(b-r['box'][2])<h for r in regions):continue
        regions.append({'box':region,'anchor':line['text'],'anchor_height':h})
        if len(regions)>=2:break
    return regions


def warning_windows(image,regions):
    """Separate dense printed rows using pixel valleys, not expected words."""
    import numpy as np
    windows=[]
    for region_index,region in enumerate(regions):
        x0,y0,x1,y1=region['box'];ink=np.asarray(image.crop(region['box']).convert('L'))<140
        ink[:,ink.mean(axis=0)>.7]=0;ink[ink.mean(axis=1)>.8,:]=0
        counts=ink.sum(axis=1);indices=np.flatnonzero(counts>=3)
        if not len(indices):continue
        spans=[];a=b=int(indices[0])
        for y in indices[1:]:
            y=int(y)
            if y>b+1:spans.append((a,b+1));a=y
            b=y
        spans.append((a,b+1));h=region['anchor_height']
        for a,b in spans:
            cuts=[a]
            if b-a>h*1.5:
                sample=counts[a:min(b,a+3*h)].astype(float)
                candidates=[]
                for period in range(max(8,round(h*.35)),min(round(h*1.1),len(sample)//2)+1):
                    if sample[:-period].std()>0 and sample[period:].std()>0:
                        candidates.append((float(np.corrcoef(sample[:-period],sample[period:])[0,1]),period))
                if not candidates or max(candidates)[0]<.25:continue
                period=max(candidates)[1];cursor=a
                while cursor+period<b-3:
                    center=cursor+period;lo=max(cursor+5,round(center-period*.17));hi=min(b-1,round(center+period*.17))
                    cut=lo+int(counts[lo:hi+1].argmin())
                    if counts[cut]>max(4,counts[cursor:min(b,cut+2)].max()*.45):break
                    cuts.append(cut);cursor=cut
            cuts.append(b)
            for top,bottom in zip(cuts,cuts[1:]):
                if not 6<=bottom-top<=h*1.5:continue
                windows.append({'box':[x0,max(y0,y0+top-1),x1,min(y1,y0+bottom+1)],'anchor':region['anchor'],'region_index':region_index})
                if len(windows)>=32:return windows
    return windows


def read_allergen_rows(data,lines):
    from PIL import Image
    import numpy as np
    image=Image.open(io.BytesIO(data)).convert('RGB');regions=warning_regions(image,lines)
    key=hashlib.sha256(data+VERSION.encode()+json.dumps(regions,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    path=LOCAL/'cache/allergen_rows'/f'{key}.json';path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():return {**json.loads(path.read_text(encoding='utf-8')),'cache_hit':True}
    start=time.perf_counter();output=[];windows=warning_windows(image,regions)
    if windows:
        with recognizer_lock:
            recognizer=_load_recognizer();crops=[]
            for window in windows:
                crop=image.crop(window['box']);crop=crop.resize((crop.width*3,crop.height*3),Image.Resampling.LANCZOS)
                crops.append(np.asarray(crop))
            for index,(window,result) in enumerate(zip(windows,recognizer.predict(input=crops,batch_size=4))):
                if not str(result['rec_text']).strip():continue
                x0,y0,x1,y1=window['box']
                output.append({'id':f'A{index+1:03d}','pass_id':f'{VERSION}-{window["region_index"]}','text':str(result['rec_text']),
                    'confidence':round(float(result['rec_score']),4),'polygon':[[x0,y0],[x1,y0],[x1,y1],[x0,y1]],'context_anchor':window['anchor']})
    result={'engine':VERSION,'lines':output,'regions':regions,'windows':len(windows),'latency_seconds':round(time.perf_counter()-start,3),'cache_hit':False,'coordinate_space':'normalized_input_pixels'}
    write_cache(path,json.dumps(result,ensure_ascii=False,indent=2));return result


def read_region_rows(data, regions):
    """Recognize complete horizontal rows in geometric bright-panel ROIs only.

    No requested word, OCR anchor, product, profile or model text is accepted.
    Partial rows remain diagnostic and must never be consumed as food facts.
    """
    import math
    import cv2
    import numpy as np
    from PIL import Image
    started=time.perf_counter();version='geometric-panel-rows-scale3-v3'
    if not isinstance(regions,list) or len(regions)>2:raise ValueError('At most two regions are allowed.')
    boxes=[]
    for region in regions:
        box=region.get('box') if isinstance(region,dict) else None
        if not isinstance(box,(list,tuple)) or len(box)!=4 or any(
            isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1000 for v in box
        ) or box[0]>=box[2] or box[1]>=box[3]:raise ValueError('Invalid normalized region.')
        boxes.append(list(box))
    with Image.open(io.BytesIO(data)) as original:image=original.convert('RGB')
    prepared=[]
    for box in boxes:
        bounds=[math.floor(box[0]*image.width/1000),math.floor(box[1]*image.height/1000),
                math.ceil(box[2]*image.width/1000),math.ceil(box[3]*image.height/1000)]
        if bounds[2]-bounds[0]<16 or bounds[3]-bounds[1]<16:raise ValueError('Region sides must be at least 16 pixels.')
        if bounds not in prepared:prepared.append(bounds)
    key=hashlib.sha256(data+version.encode()+json.dumps(prepared).encode()).hexdigest()
    path=LOCAL/'cache/region_rows'/f'{key}.json'
    if path.exists():return {**json.loads(path.read_text(encoding='utf-8')),'cache_hit':True}
    accepted=[];masks=[]
    for bounds in prepared:
        gray=np.asarray(image.crop(bounds).convert('L'))
        if float(np.median(gray))<140:continue
        ink=(gray<140).astype('uint8')
        # A full-height interior divider separates columns, not one sentence.
        # Ignore the outer panel borders but never concatenate inner columns.
        margin=max(3,math.ceil(ink.shape[1]*.03))
        if (ink[:,margin:-margin].mean(axis=0)>.7).any():continue
        # Suppress printed panel borders before glyph-size and clipping checks.
        ink[:,ink.mean(axis=0)>.7]=0;ink[ink.mean(axis=1)>.8,:]=0
        count,_,stats,_=cv2.connectedComponentsWithStats(ink,8)
        # Isolated Korean strokes and punctuation are not whole glyphs.
        heights=[int(h) for x,y,w,h,area in stats[1:] if 8<=h<=min(40,gray.shape[0]*.3)
                 and 3<=w<=h*3 and area>=3 and .08<=w/h<=3]
        if not heights:continue
        height=max(8,min(40,round(float(np.median(heights))*1.2)))
        accepted.append({'box':bounds,'anchor':'','anchor_height':height})
        masks.append(ink)
    windows=warning_windows(image,accepted)[:32];lines=[];partial_lines=[]
    if windows:
        crops=[];metadata=[]
        for window in windows:
            x0,y0,x1,y1=window['box'];index=window['region_index'];left,top,right,bottom=accepted[index]['box']
            mask=masks[index][y0-top:y1-top,:]
            # The window polygon intentionally spans the ROI. Only glyph ink
            # touching an interior ROI edge means that text may be truncated.
            partial={
                'partial_left':left>0 and bool(mask[:,:2].any()),
                'partial_right':right<image.width and bool(mask[:,-2:].any()),
                'partial_top':top>0 and y0<=top+1 and bool(mask[:2,:].any()),
                'partial_bottom':bottom<image.height and y1>=bottom-1 and bool(mask[-2:,:].any())}
            crop=image.crop(window['box']);scale=min(3.,1280/max(crop.size))
            crop=crop.resize((max(1,round(crop.width*scale)),max(1,round(crop.height*scale))),Image.Resampling.LANCZOS)
            crops.append(np.asarray(crop));metadata.append((window,partial))
        with recognizer_lock:
            results=_load_recognizer().predict(input=crops,batch_size=4)
            for index,((window,partial),result) in enumerate(zip(metadata,results)):
                text=str(result['rec_text']).strip()
                if not text:continue
                x0,y0,x1,y1=window['box']
                line={'id':f'RR-{key[:12]}-{index+1:03d}','pass_id':f'{version}-{key[:12]}-{window["region_index"]}',
                      'text':text,'confidence':round(float(result['rec_score']),4),
                      'polygon':[[x0,y0],[x1,y0],[x1,y1],[x0,y1]],**partial}
                (partial_lines if any(partial.values()) else lines).append(line)
    result={'engine':version,'lines':lines,'partial_lines':partial_lines,'regions':accepted,'windows':len(windows),
            'cache_hit':False,'latency_seconds':round(time.perf_counter()-started,3),'coordinate_space':'normalized_input_pixels'}
    write_cache(path,json.dumps(result,ensure_ascii=False,indent=2));return result
