"""Offline common row-OCR replay of immutable image/text region selections."""
import argparse
import copy
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes.imaging import prepare_image
from eyes.ocr import read_regions
from eyes.ocr_rules import extract_ocr_observation
from eyes.personalization import Profile
from compare_vlm_visual_contribution import final_output,score_alternatives,write
from label_ablation_metrics import aggregate


def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();source=args.source.resolve();out=args.output.resolve()
    assert source.is_relative_to(ROOT/'experiments') and out.is_relative_to(ROOT/'experiments')
    protocol=read(source/'frozen_protocol.json');old=read(source/'predictions.json')
    assert len(old)==32 and len(protocol['cases'])==8
    immutable={p:sha(p) for p in source.rglob('*') if p.is_file()}
    reference=ROOT/protocol['reference_path'];immutable[reference]=sha(reference)
    assert immutable[reference]==protocol['reference_sha256']
    files=list((ROOT/'src/eyes').glob('*.py'))+[Path(__file__).resolve(),ROOT/'scripts/compare_vlm_visual_contribution.py',ROOT/'scripts/label_ablation_metrics.py']
    hashes={p:sha(p) for p in files}
    out.mkdir(parents=True,exist_ok=False);write(out/'frozen_protocol.json',protocol)
    for path in files:
        target=out/'source_snapshot'/path.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
    write(out/'source_hashes.json',{p.relative_to(ROOT).as_posix():h for p,h in hashes.items()})
    profile=Profile(**protocol['profile']);rows=[]
    with patch('eyes.gemini.request_json',side_effect=AssertionError('No model calls in replay')), \
         patch('eyes.ocr._load_engine',side_effect=AssertionError('Reuse existing detector OCR only')):
        for case in protocol['cases']:
            path=ROOT/case['path'];immutable[path]=sha(path);assert immutable[path]==case['image_sha256']
            image,meta=prepare_image(path.read_bytes());base=read(source/'ocr'/f"{case['id']}.json")
            for prior in [r for r in old if r['id']==case['id']]:
                row={k:copy.deepcopy(prior[k]) for k in ['id','split','method','status','physical_calls']}
                row.update(physical_calls=0,model_response_reused=True,regions=prior.get('regions',[]))
                if not row['regions']:
                    row['output']=copy.deepcopy(prior['output'])
                    if prior.get('error_type'):row.update(error_type=prior['error_type'],http_status=prior.get('http_status'))
                else:
                    evidence=copy.deepcopy(base);crop=read_regions(image,row['regions'])
                    evidence['detail_lines']=[*evidence.get('detail_lines',[]),*crop['lines']]
                    observation=extract_ocr_observation(evidence).model_dump()
                    row.update(crop_ocr=crop,observation=observation,output=final_output(observation,evidence,meta['sha256'][:16],profile))
                row['score']=score_alternatives(row['output'],case['reference'],profile.model_dump())
                rows.append(row);write(out/'predictions.json',rows)
                print(json.dumps({k:row[k] for k in ['id','method','status']},ensure_ascii=False),flush=True)
    assert all(sha(p)==h for p,h in immutable.items())
    assert all(sha(p)==h for p,h in hashes.items())
    methods=['A_SHARED','B_LOCAL_CROPS','C_IMAGE_REGIONS','D_TEXT_REGIONS']
    paired=[c['id'] for c in protocol['cases'] if all(
        not next(r for r in old if r['id']==c['id'] and r['method']==m).get('error_type')
        in {'GeminiError','BudgetError','PaidApiDisabledError','CredentialError'} for m in ['C_IMAGE_REGIONS','D_TEXT_REGIONS'])]
    summary={'created_at':datetime.now(timezone.utc).isoformat(),'source_run':source.relative_to(ROOT).as_posix(),
      'scope':'Post-hoc common geometric row-OCR replay; six exposed development plus two retained public images, AI references, not independent human or real camera accuracy.',
      'new_model_calls':0,'new_detector_calls':0,'new_local_row_ocr_allowed':True,'original_sources_and_references_unchanged':True,
      'methods':{m:aggregate([r['score'] for r in rows if r['method']==m]) for m in methods},
      'splits':{s:{m:aggregate([r['score'] for r in rows if r['method']==m and r['split']==s]) for m in methods} for s in ['development','retained']},
      'paired_transport_success_ids':paired,
      'paired_transport_success':{m:aggregate([r['score'] for r in rows if r['method']==m and r['id'] in paired]) for m in methods},
      'original_model_or_crop_failures':read(source/'summary.json')['model_or_crop_failures'],
      'primary_before_row_ocr':read(source/'summary.json')['methods'],
      'caveats':['Row algorithm developed on NH005. Apply the identical frozen algorithm to B/C/D without model/GT text injection.',
                 'All forty allergy references are positive; no specificity or clinical-safety estimate.',
                 '503 failures remain in primary scores; paired transport-success sensitivity is secondary.',
                 'Cached model and detector results are reused. No fresh-photo latency or new inference accuracy claim.']}
    write(out/'summary.json',summary);write(out/'input_hashes.json',{p.relative_to(ROOT).as_posix():h for p,h in immutable.items()})
    print(json.dumps({'new_model_calls':0,'methods':{m:{k:v[k] for k in ['decision_correct','decision_total','known_sugar_recalled','known_sugar_total','unsupported_positive_decisions']} for m,v in summary['methods'].items()}},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
