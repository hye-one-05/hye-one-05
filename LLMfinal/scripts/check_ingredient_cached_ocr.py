"""Current adaptive OCR on all eight old observations, no VLM generation."""
from datetime import datetime,timezone
import hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.pipeline import verify_with_detail
from eyes.imaging import prepare_image
from eyes.personalization import Profile,describe
from eyes.budget import summary
from compare_latest import PROFILES,dump
from comparison_metrics import aggregate
from rescore_adjudicated import scoped_score

def main():
    parent=ROOT/'experiments/comparison_v3/20261120T170318Z';historical={}
    for part in ['responses','availability_recovery/responses','quota_followup/responses']:
        for p in (parent/part).glob('*_P1.json'):historical[p.stem]=json.loads(p.read_text(encoding='utf-8'))
    products=[r for r in json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))['rows'] if r['id'] in ['L004','L005','L006','L007']]
    out=ROOT/'experiments/ingredient_v5/cached_ocr'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'src/eyes').glob('*.py')}
    dump(out/'source_hashes.json',hashes)
    before=summary();rows=[];provenance=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('No VLM allowed')):
        for product in products:
            for view,ref in product['views'].items():
                old=historical[f"{product['id']}_{view}_P1"];data=(ROOT/ref['image_path']).read_bytes()
                assert hashlib.sha256(data).hexdigest()==ref['image_sha256'];normalized,_=prepare_image(data)
                had_detail='detail_lines' in old['ocr'];current=verify_with_detail(old,normalized)
                dump(out/'responses'/f"{product['id']}_{view}.json",current)
                provenance.append({'product':product['id'],'view':view,'old_vlm_response':True,'had_detail':had_detail,'has_detail':'detail_lines' in current['ocr']})
                for pid,payload in PROFILES.items():
                    output=describe([current['verified']],Profile(**payload));rows.append({'case_id':f"{product['id']}_{view}_{pid}",'view':view,'output':output,'score':scoped_score(output,ref,payload)})
                print(product['id'],view,'old response plus current OCR complete',flush=True)
    assert summary()['generation_attempts']==before['generation_attempts']
    for name,digest in hashes.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    dump(out/'predictions.json',rows);dump(out/'summary.json',{'scope':'same old eight VLM responses plus current adaptive OCR; supplemental known regression, not new-generation success',
         'new_vlm_calls':0,'outputs':len(rows),'provenance':provenance,'metrics':aggregate(rows),
         'by_view':{v:aggregate([r for r in rows if r['view']==v]) for v in ['full','partial']}})
    print('CACHED_OCR_LOG',out,flush=True)

if __name__=='__main__':main()
