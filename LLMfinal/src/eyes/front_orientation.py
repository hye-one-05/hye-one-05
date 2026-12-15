"""Bounded local recovery of sideways package text; identity evidence only."""
import io,time
from PIL import Image
from . import ocr
from .front_lookup import norm,informative


def sideways_text(reading):
    vertical=total=0
    for line in reading.get('lines',[]):
        points=line.get('polygon',[])
        if line.get('confidence',0)<.45 or len(points)!=4 or len(line.get('text','').strip())<2:continue
        xs,ys=zip(*points);w=max(xs)-min(xs);h=max(ys)-min(ys)
        if max(w,h)<40:continue
        area=w*h;total+=area
        if h>1.3*max(w,1):vertical+=area
    return bool(total and vertical/total>.65)


def should_rotate(reading,match):
    if match.get('product') or match.get('front_candidates') or reading.get('empty_image'):return False
    if match.get('status') in {'conflict','stale','unavailable'} or match.get('resolution')=='catalog_not_found':return False
    for line in reading.get('lines',[]):
        points=line.get('polygon',[])
        if len(points)!=4:continue
        xs,ys=zip(*points);w=max(xs)-min(xs);h=max(ys)-min(ys)
        if h>=40 and h>1.3*max(w,1):return True
    return False


def read_rotation(data,angle):
    if angle not in (90,180,270):raise ValueError('Unsupported OCR rotation')
    started=time.perf_counter();image=Image.open(io.BytesIO(data)).convert('RGB');w,h=image.size
    turns={90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}
    rotated=image.transpose(turns[angle]);stream=io.BytesIO();rotated.save(stream,'JPEG',quality=92)
    result=ocr.read_image(stream.getvalue())
    def point(x,y):
        if angle==90:x,y=w-y,x
        elif angle==270:x,y=y,h-x
        else:x,y=w-x,h-y
        return [min(w,max(0,round(x))),min(h,max(0,round(y)))]
    lines=[{**line,'id':f'R{angle}-{line["id"]}',
            'polygon':[point(x,y) for x,y in line['polygon']],
            'pass_id':'front_orientation','rotation_degrees':angle} for line in result.get('lines',[])]
    return {'lines':lines,'angle':angle,'cache_hit':result.get('cache_hit',False),
            'latency_seconds':round(time.perf_counter()-started,3),'coordinate_space':'normalized_input_pixels'}


def named_candidate(match,observation,products):
    ids={p['id'] for p in match.get('front_candidates',[])};text=norm(observation.get('text',''))
    return any(p.id in ids and any(informative(word) and norm(word) in text for word in p.name.split()) for p in products)
