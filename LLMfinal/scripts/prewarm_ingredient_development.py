"""Bounded new-prompt checks of development-only complete images for UI replay."""
from datetime import datetime,timezone
import json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.pipeline import extract_image
from eyes.gemini import GeminiError
from eyes.budget import summary

def main():
    rows=json.loads((ROOT/'data/manifests/catalog.json').read_text(encoding='utf-8'))
    labels=json.loads((ROOT/'data/manifests/label_catalog.json').read_text(encoding='utf-8'))
    if isinstance(labels,dict):labels=labels['products']
    jobs=[('S002_partial',next(r for r in rows if r['id']=='S002')['partial_image_path']),
          ('S001_full',next(r for r in rows if r['id']=='S001')['image_path'])]
    jobs += [(pid+'_full',next(r for r in labels if r['id']==pid)['image_path']) for pid in ['L001','L002']]
    out=ROOT/'experiments/ingredient_v5/development_prewarm'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    results=[];retries=0
    for key,path in jobs:
        try:
            try:fact=extract_image((ROOT/path).read_bytes())
            except GeminiError as error:
                if error.status_code not in {None,503} or retries>=2:raise
                retries+=1;time.sleep(2);fact=extract_image((ROOT/path).read_bytes())
            (out/(key+'.json')).write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
            result={'key':key,'status':'complete','cache_hit':fact['cache_hit'],'finish_reason':fact['raw_response']['candidates'][0]['finishReason'],
                    'ingredient_mentions':len(fact['observation']['ingredient_mentions']),'seconds':fact.get('request_latency_seconds',fact['latency_seconds'])}
        except Exception as error:result={'key':key,'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None)}
        results.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
        (out/'checks.json').write_text(json.dumps({'scope':'development images only; prewarm for cache-only browser replay','results':results,'budget':summary()},ensure_ascii=False,indent=2),encoding='utf-8')
    print('PREWARM_LOG',out,flush=True)

if __name__=='__main__':main()
