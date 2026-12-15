"""One instrumented availability probe, not a replacement benchmark."""
from datetime import datetime,timezone
import hashlib,json,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.budget import summary

def main():
    run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out=ROOT/'experiments/reliability_v6/provider_probe'/run;out.mkdir(parents=True)
    ref=json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))
    row=next(r for r in ref['rows'] if r['id']=='L007')['views']['partial'];image=(ROOT/row['image_path']).read_bytes()
    assert hashlib.sha256(image).hexdigest()==row['image_sha256']
    pipeline.LOCAL=ROOT/'.local/reliability_v6/provider_probe'/run
    generate=pipeline.generate_observation
    def capture(*args,**kwargs):
        response=generate(*args,**kwargs);(out/'provider_response.json').write_text(json.dumps(response,ensure_ascii=False,indent=2),encoding='utf-8');return response
    result={'scope':'one fresh availability probe on pending known case, before modifications; not benchmark replacement','max_requests':1,'budget_before':summary()}
    (out/'config.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    start=time.perf_counter()
    with patch('eyes.pipeline.generate_observation',side_effect=capture):
        try:
            fact=pipeline.extract_image(image);result['status']='complete'
            (out/'extraction.json').write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
        except Exception as error:
            result.update(status='error',error_type=type(error).__name__,http_status=getattr(error,'status_code',None),message=str(error)[:1200])
    result.update(seconds=round(time.perf_counter()-start,3),budget_after=summary())
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'directory':out.relative_to(ROOT).as_posix(),**result},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
