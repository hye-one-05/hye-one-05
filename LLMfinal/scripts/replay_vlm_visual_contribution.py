"""Reprocess unchanged fresh-run responses after shared parser fixes, offline."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes.imaging import prepare_image
from eyes.ocr_rules import extract_ocr_observation
from eyes.observation_parsing import parse_observation, VERSION
from eyes.personalization import Profile
from eyes.gemini import response_text
from label_ablation_metrics import aggregate
from compare_vlm_visual_contribution import final_output,score_alternatives,write

def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--mark-detail-boundaries',action='store_true')
    parser.add_argument('--include-rule-support',action='store_true')
    args=parser.parse_args();source=args.source.resolve();out=args.output.resolve()
    if not source.is_relative_to((ROOT/'experiments').resolve()) or not out.is_relative_to((ROOT/'experiments').resolve()):
        raise ValueError('Read/write experiment artifacts inside the project experiments directory.')
    protocol=read(source/'frozen_protocol.json');old=read(source/'predictions.json');profile=Profile(**protocol['profile'])
    immutable={p:sha(p) for p in source.rglob('*') if p.is_file()}
    reference=ROOT/'.local/development_20261210/vlm_new_highres/references_blind.json'
    immutable[reference]=sha(reference)
    assert immutable[reference]==protocol['reference_provenance']['reference_file_sha256']
    for c in protocol['cases']:
        p=ROOT/c['path'];immutable[p]=sha(p)
        assert immutable[p]==c['image_sha256']
    files=[ROOT/'src/eyes'/f'{name}.py' for name in ['ocr','ocr_rules','observation_parsing','ingredient_evidence','evidence','personalization','nutrition','narration','schemas','config','catalog_allergy','gemini']]
    files+=[ROOT/'scripts'/f'{name}.py' for name in ['compare_vlm_visual_contribution','comparison_metrics','label_ablation_metrics','rescore_adjudicated','replay_vlm_visual_contribution']]
    source_hashes={p:sha(p) for p in files}
    out.mkdir(parents=True,exist_ok=False)
    write(out/'frozen_protocol.json',protocol)
    write(out/'source_hashes.json',{str(p.relative_to(ROOT)):h for p,h in source_hashes.items()})
    for p in files:
        dest=out/'source_snapshot'/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes())
    rows=[]
    denied=AssertionError('Offline replay cannot call a model, OCR engine, or product DB.')
    with patch('eyes.gemini.request_json',side_effect=denied),patch('eyes.ocr._load_engine',side_effect=denied):
        for case in protocol['cases']:
            evidence=read(source/'ocr'/f"{case['id']}.json")
            _,meta=prepare_image((ROOT/case['path']).read_bytes())
            if args.mark_detail_boundaries:
                from eyes.ocr import mark_detail_boundaries
                evidence['detail_lines']=mark_detail_boundaries(evidence.get('detail_lines',[]),meta['size'])
            for prior in [r for r in old if r['id']==case['id']]:
                row={'id':case['id'],'method':prior['method'],'physical_calls':0,'raw_response_reused':prior['method']!='A_RULES'}
                try:
                    if prior['method']=='A_RULES':
                        observation=extract_ocr_observation(copy.deepcopy(evidence)).model_dump();notes=[]
                    else:
                        observation,notes=parse_observation(response_text(prior['raw_response']))
                    output=final_output(observation,copy.deepcopy(evidence),meta['sha256'][:16],profile,
                                        include_rule_support=args.include_rule_support and prior['method']!='A_RULES')
                    row.update(status='complete',observation=observation,parsing_version=VERSION,parsing_notes=notes,output=output)
                except Exception as error:
                    row.update(status='error',error_type=type(error).__name__,output={'error':type(error).__name__})
                row['score']=score_alternatives(row['output'],case['reference'],profile.model_dump())
                rows.append(row)
                write(out/'predictions.json',rows)
    assert all(sha(p)==h for p,h in immutable.items())
    assert all(sha(p)==h for p,h in source_hashes.items())
    differences=[]
    for row in rows:
        prior=next(p for p in old if (p['id'],p['method'])==(row['id'],row['method']))
        changes={k:{'before':prior['output'].get(k),'after':row['output'].get(k)} for k in ['allergen_results','sugar','net_quantity'] if prior['output'].get(k)!=row['output'].get(k)}
        if changes:differences.append({'id':row['id'],'method':row['method'],'changes':changes})
    summary={'created_at':datetime.now(timezone.utc).isoformat(),'source_run':source.relative_to(ROOT).as_posix(),
             'scope':'Post-hoc development regression of six now-exposed official images. Unchanged raw C/D responses and shared OCR; rules re-extracted with current fixes. Not a new held-out model trial.',
             'new_model_calls':0,'new_ocr_calls':0,'raw_primary_run_and_references_unchanged':True,
             'shared_boundary_metadata':args.mark_detail_boundaries,
             'shared_verified_rule_support_for_models':args.include_rule_support,
             'reference_provenance':protocol['reference_provenance'],'independent_human_gold':False,
             'primary_before':read(source/'summary.json')['all_attempts'],
             'after':{m:aggregate([r['score'] for r in rows if r['method']==m]) for m in ['A_RULES','C_IMAGE_OCR','D_OCR_TEXT']},
             'output_changes':differences,
             'caveats':['The fixes address errors exposed by these six pictures; these pictures are now development data.',
                        'Same nonblind-to-image but output-blind-before-original-run AI references, not independent human gold.',
                        'All thirty allergen references are positive; no specificity or physical-camera usability claim.',
                        'Any score corrections are separate from the immutable primary run.']}
    write(out/'summary.json',summary)
    write(out/'input_hashes.json',{str(p.relative_to(ROOT)):h for p,h in immutable.items()})
    print(json.dumps({'output':out.relative_to(ROOT).as_posix(),'new_model_calls':0,'new_ocr_calls':0,
        'methods':{m:{k:metrics[k] for k in ['decision_correct','decision_total','known_positive_recalled','known_positive_total','known_sugar_recalled','known_sugar_total']} for m,metrics in summary['after'].items()}},ensure_ascii=False))

if __name__=='__main__':main()
