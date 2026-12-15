"""One diagnostic response capture; excluded from frozen benchmark results."""
from datetime import datetime,timezone
import json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.budget import summary

def main():
    run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out=ROOT/'experiments/ingredient_v5/diagnostic'/run;out.mkdir(parents=True)
    ref=json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))
    image=next(r for r in ref['rows'] if r['id']=='L007')['views']['partial']['image_path']
    pipeline.LOCAL=ROOT/'.local/ingredient_v5_diagnostic'/run
    generate=pipeline.generate_observation
    def capture(*args,**kwargs):
        response=generate(*args,**kwargs)
        (out/'provider_response.json').write_text(json.dumps(response,ensure_ascii=False,indent=2),encoding='utf-8')
        return response
    result={'scope':'one separate diagnostic, not included in benchmark and never used to replace its failed row','max_requests':1,'budget_before':summary()}
    with patch('eyes.pipeline.generate_observation',side_effect=capture):
        try:
            fact=pipeline.extract_image((ROOT/image).read_bytes());result['status']='complete'
            (out/'extraction.json').write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
        except Exception as error:
            result['status']='error';result['error_type']=type(error).__name__
            if hasattr(error,'errors'):result['validation_errors']=error.errors(include_input=False,include_url=False,include_context=False)
    result['budget_after']=summary()
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'directory':out.relative_to(ROOT).as_posix(),**result},ensure_ascii=False))

if __name__=='__main__':main()
