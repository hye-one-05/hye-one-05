"""Development-only row recognition before applying it to the known failure."""
from datetime import datetime,timezone
import json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.imaging import prepare_image
from eyes.ocr import read_image
from eyes.ingredient_rows import read_ingredient_rows
from eyes.evidence import check_observation
from eyes.personalization import Profile,describe

def main():
    out=ROOT/'experiments/reliability_v6/development'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    protocol=json.loads((ROOT/'experiments/ingredient_v5/development/protocol.json').read_text(encoding='utf-8'));records=[]
    generation=sorted((ROOT/'experiments/ingredient_v5/development').glob('*/checks.json'))[-1].parent
    for row in protocol['cases']:
        if row['id'] not in ['D01','D02','D03']:continue
        original=(ROOT/row['path']).read_bytes();assert hashlib.sha256(original).hexdigest()==row['image_sha256']
        data,_=prepare_image(original);base=read_image(data);result=read_ingredient_rows(data,base['lines'])
        (out/(row['id']+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        fact=json.loads((generation/(row['id']+'_extraction.json')).read_text(encoding='utf-8'))
        headings=[r for r in base['lines'] if '원재료' in r['text'] or '성분명' in r['text']]
        checked=check_observation(fact['observation'],{'lines':headings,'ingredient_lines':result['lines']},fact['image_id'])
        actual={a:describe([checked],Profile(allergens=[a]))['allergen_results'][0]['decision'] for a in row['expected']}
        r={'id':row['id'],'windows':result['windows'],'lines':len(result['lines']),'seconds':result['latency_seconds'],'actual':actual,'expected':row['expected'],'matches':actual==row['expected']};records.append(r);print(json.dumps(r,ensure_ascii=False),flush=True)
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'src/eyes').glob('*.py')}
    (out/'source_hashes.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
    (out/'summary.json').write_text(json.dumps({'scope':'development crops only, no new VLM call','records':records},indent=2),encoding='utf-8');print('DEVELOPMENT',out,flush=True)

if __name__=='__main__':main()
