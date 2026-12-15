"""Same archived screen observations and v4 labels, old/new deterministic rules."""
from datetime import datetime,timezone
import hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.evidence import check_observation
from eyes.pipeline import describe_facts
from eyes.imaging import prepare_image
from eyes.identity import identity_view
from eyes.personalization import Profile,describe
from compare_latest import PROFILES,dump
from rescore_adjudicated import scoped_score
from comparison_metrics import aggregate

def main():
    reference=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    products=[r for r in json.loads(reference.read_text(encoding='utf-8'))['rows'] if r['id'] in [f'S{i:03}' for i in range(5,13)]]
    oldfile=ROOT/'experiments/screen_regression_v3/20261120T170419Z/predictions.jsonl'
    old=[json.loads(s) for s in oldfile.read_text(encoding='utf-8').splitlines()]
    cache=[(p,json.loads(p.read_text(encoding='utf-8'))) for p in (ROOT/'.local/cache/extractions').glob('*.json')]
    out=ROOT/'experiments/ingredient_v5/screen_regression'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    rows=[];oldrows=[];provenance=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('No fresh generation allowed')):
        for product in products:
            facts={}
            for view,ref in product['views'].items():
                data=(ROOT/ref['image_path']).read_bytes();assert hashlib.sha256(data).hexdigest()==ref['image_sha256']
                _,meta=prepare_image(data);matches=[(p,c) for p,c in cache if c['image_id']==meta['sha256'][:16]]
                assert len(matches)==1,'Ambiguous historical observation'
                p,c=matches[0];verified=check_observation(c['observation'],c['ocr'],c['image_id'])
                facts[view]={**c,'verified':verified,'identity_view':identity_view(data)}
                provenance.append({'product':product['id'],'view':view,'cache_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'old_prompt_sha256':c['prompt_sha256']})
            for pid,payload in PROFILES.items():
                for view,ref in product['views'].items():
                    p1=describe([facts[view]['verified']],Profile(**payload));used=view=='partial' and p1['needs_additional_image']
                    p2=describe_facts([facts['partial'],facts['full']],Profile(**payload)) if used else p1
                    for method,output in [('P1',p1),('P2',p2)]:
                        target=product['views']['full'] if method=='P2' and used else ref
                        row={'case_id':f"{product['id']}_{view}_{pid}",'view':view,'method':method,'output':output,'score':scoped_score(output,target,payload)}
                        rows.append(row)
                        previous=next(r for r in old if r['case_id']==row['case_id'] and r['method']==method)
                        oldtarget=product['views']['full'] if previous['used_second_image'] else ref
                        oldrows.append({**previous,'score':scoped_score(previous['output'],oldtarget,payload)})
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    result={'scope':'eight known official screens; historical VLM/OCR observations, no new inference/zoom; fixed v4 rescoring, no independent gold',
            'new_vlm_calls':0,'outputs':len(rows),'provenance':provenance,
            'old':{m:aggregate([r for r in oldrows if r['method']==m]) for m in ['P1','P2']},
            'v5':{m:aggregate([r for r in rows if r['method']==m]) for m in ['P1','P2']},
            'decision_changes':[{'case_id':r['case_id'],'method':r['method'],'old':o['output'].get('allergen_results'),'new':r['output'].get('allergen_results')}
                                for r,o in zip(rows,oldrows) if r['output'].get('allergen_results')!=o['output'].get('allergen_results')]}
    dump(out/'summary.json',result)
    print(json.dumps({'directory':out.relative_to(ROOT).as_posix(),'outputs':len(rows),'decision_changes':len(result['decision_changes'])}))

if __name__=='__main__':main()
