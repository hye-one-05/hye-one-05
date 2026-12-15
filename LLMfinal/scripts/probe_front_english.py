"""Diagnostic Latin text-line OCR only; no service change or AI API call."""
from pathlib import Path
import io,json,os,re,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.runtime import cache_runtime_root
from eyes.imaging import prepare_image
from PIL import Image
import numpy as np

def main():
    runtime=cache_runtime_root();os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True';os.environ['PADDLE_PDX_CACHE_HOME']=str(runtime/'models/paddlex')
    from paddleocr import TextRecognition
    model=TextRecognition(model_name='en_PP-OCRv5_mobile_rec',model_dir=str(runtime/'models/paddlex/official_models/en_PP-OCRv5_mobile_rec'),device='cpu',cpu_threads=4,enable_mkldnn=False)
    records=json.loads((ROOT/'experiments/front_auto_v2/crop_ocr.json').read_text(encoding='utf-8'));results=[]
    for row in records:
        if not any(x in row['name'] for x in ['덴마크','바나나','서울우유']):continue
        image=Image.open(io.BytesIO(prepare_image((ROOT/'.local/front_lookup'/(row['product_id']+'.jpg')).read_bytes())[0])).convert('RGB')
        boxes=[x for x in row['ocr']['lines'] if re.search('[0-9]',x['text']) and x['confidence']>.6]
        result=[]
        for line in boxes:
            xs=[p[0] for p in line['polygon']];ys=[p[1] for p in line['polygon']];left,right=min(xs),max(xs);top,bottom=min(ys),max(ys)
            regions=[(f,1) for f in [0,.35,.55,.7]]
            weight=lambda text:sum(1.8 if '\uac00'<=c<='\ud7a3' else .5 if c.isspace() else 1 for c in text)
            for match in re.finditer(r'[0-9]+(?:\.[0-9]+)?\s*(?:ml|m|mg|kg|g|l)\b',line['text'],re.I):
                start=weight(line['text'][:match.start()])/weight(line['text']);end=weight(line['text'][:match.end()])/weight(line['text'])
                regions.extend((max(0,start+a),min(1,end+b)) for a,b in [(-.04,.03),(-.02,.02),(0,0),(.02,-.02)])
            for fraction,end_fraction in regions:
                crop=image.crop((round(left+(right-left)*fraction),max(0,top-1),round(left+(right-left)*end_fraction),min(image.height,bottom+1)))
                crop=crop.resize((crop.width*4,crop.height*4))
                prediction=list(model.predict(np.asarray(crop)[:,:,::-1],batch_size=1))[0]
                result.append({'original':line['text'],'fraction':fraction,'end_fraction':end_fraction,'text':prediction['rec_text'],'confidence':float(prediction['rec_score'])})
        results.append({'name':row['name'],'product_id':row['product_id'],'lines':result});print(json.dumps(results[-1],ensure_ascii=False),flush=True)
        (ROOT/'experiments/front_auto_v2/latin_probe.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
