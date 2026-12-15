"""Provisional disagreement queue, not human-confirmed errors."""
import json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from verify_current_service import dump

def main():
    latest=json.loads((ROOT/'experiments/service_verification/latest.json').read_text(encoding='utf-8'))
    directory=ROOT/latest['directory'];rows=[json.loads(x) for x in (directory/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    references={x['id']:x['views']['full'] for x in json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))['rows']}
    issues=[]
    for row in rows:
        if row['status']!='complete':continue
        ref=references[row['id']];output=row['output'];claims={x['allergen']:x['decision'] for x in output.get('allergen_results',[])}
        for allergen,expected in ref['allergens'].items():
            if allergen not in {'우유','땅콩','밀'} or not ref.get('allergen_scoreable',{}).get(allergen,True):continue
            predicted=claims.get(allergen,'UNKNOWN')
            if predicted==expected:continue
            kind='known_positive_not_reproduced' if expected in {'CONTAINS','MAY_CONTAIN'} else 'positive_not_in_photo_reference'
            issues.append({'id':row['id'],'method':row['method'],'allergen':allergen,'kind':kind,
                'provisional_reference':expected,'predicted':predicted,'source_mode':output.get('source_mode','vlm_only'),
                'evidence':[x for x in output.get('evidence',[]) if x.get('field')=='allergen' and x.get('value')==allergen],
                'human_review_status':'pending','note':'Reference is nonblind and may be incomplete; DB may supply external facts. Do not label as hallucination/ingredient absence without source review.'})
    dump(directory/'triage.json',{'issues':issues,'counts':{m:dict(Counter(x['kind'] for x in issues if x['method']==m)) for m in ['VLM_ONLY','EVIDENCE_NO_DB','EYES_DB']},
        'scope':'assistant-reference disagreement queue only; not confirmed mistakes, safety evaluation, or model training data'})
    print(json.dumps({'provisional_disagreements':len(issues),'human_confirmed_errors':0}))

if __name__=='__main__':main()
