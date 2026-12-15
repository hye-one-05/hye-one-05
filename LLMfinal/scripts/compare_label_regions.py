"""Frozen label-region comparison: stronger shared OCR, equal two-crop budgets."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
from eyes import gemini, label_regions
from eyes.budget import BudgetError, summary as budget_summary
from eyes.config import MODEL, api_mode
from eyes.evidence import verify_with_rule_support
from eyes.imaging import prepare_image
from eyes.ocr import read_image, read_regions, mark_detail_boundaries
from eyes.ingredient_rows import read_ingredient_rows
from eyes.allergen_rows import read_allergen_rows
from eyes.ocr_rules import extract_ocr_observation
from eyes.personalization import Profile, describe
from eyes.narration import refine
from compare_vlm_visual_contribution import final_output, score_alternatives, write
from label_ablation_metrics import aggregate


def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-free-generation', action='store_true')
    args = parser.parse_args()
    protocol = read(args.protocol)
    assert args.allow_free_generation and api_mode() == 'free'
    assert protocol['references_frozen_before_inference'] and len(protocol['cases']) == 8
    out = args.output.resolve()
    assert out.is_relative_to((ROOT/'experiments').resolve())
    out.mkdir(parents=True, exist_ok=False)
    write(out/'frozen_protocol.json', protocol)
    sources = [p for p in (ROOT/'src/eyes').glob('*.py')]
    sources += [Path(__file__).resolve(), ROOT/'scripts/compare_vlm_visual_contribution.py',
                ROOT/'scripts/label_ablation_metrics.py', args.protocol.resolve()]
    hashes = {p: sha(p) for p in sources}
    for p in sources:
        target = out/'source_snapshot'/p.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(p.read_bytes())
    write(out/'source_hashes.json', {p.relative_to(ROOT).as_posix(): h for p,h in hashes.items()})
    immutable = {ROOT/protocol['reference_path']: protocol['reference_sha256']}
    original = gemini.request_json
    events = []; stopped = False

    def bounded(path, body=None, timeout=label_regions.TIMEOUT_SECONDS):
        nonlocal stopped
        if stopped or len(events) >= protocol['max_new_calls']:
            raise BudgetError('Frozen Free request cap or quota stop reached.')
        assert api_mode() == 'free' and timeout == protocol['timeout_seconds']
        event = {'request_sha256': hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()}
        events.append(event); started=time.perf_counter()
        try:
            value = original(path, body, timeout=timeout)
            event['status']='received'
            return value
        except BudgetError:
            events.pop(); stopped=True; raise
        except Exception as error:
            event.update(status='error',error_type=type(error).__name__,http_status=getattr(error,'status_code',None))
            if event['http_status']==429: stopped=True
            raise
        finally:
            event['seconds']=round(time.perf_counter()-started,3)
            write(out/'request_events.json',events)

    profile=Profile(**protocol['profile']); rows=[]; before=budget_summary()['generation_attempts']
    with patch('eyes.gemini.request_json', side_effect=bounded):
        for index, case in enumerate(protocol['cases']):
            image_path=(ROOT/case['path']).resolve()
            assert image_path.is_relative_to(ROOT.resolve()) and sha(image_path)==case['image_sha256']
            immutable[image_path]=case['image_sha256']
            image,meta=prepare_image(image_path.read_bytes())
            previous=case.get('shared_ocr_path')
            if previous:
                path=ROOT/previous; immutable[path]=sha(path); ocr=read(path)
            else:
                base=read_image(image); detail=read_image(image,detailed=True)
                ingredients=read_ingredient_rows(image,base['lines']); warning=read_allergen_rows(image,base['lines'])
                ocr={**base,'detail_lines':detail['lines'],'ingredient_lines':ingredients['lines'],'allergen_lines':warning['lines']}
            ocr['detail_lines']=mark_detail_boundaries(ocr.get('detail_lines',[]),meta['size'])
            write(out/'ocr'/f"{case['id']}.json",ocr)
            base_observation=extract_ocr_observation(ocr).model_dump()
            base_output=final_output(base_observation,copy.deepcopy(ocr),meta['sha256'][:16],profile)
            needs_regions=any(x['decision']=='UNKNOWN' for x in base_output['allergen_results']) or not base_output.get('sugar')
            methods=['A_SHARED','B_LOCAL_CROPS',*(['C_IMAGE_REGIONS','D_TEXT_REGIONS'] if index%2==0 else ['D_TEXT_REGIONS','C_IMAGE_REGIONS'])]
            for method in methods:
                row={'id':case['id'],'split':case['split'],'method':method,'physical_calls':0}
                started=time.perf_counter(); count=len(events)
                try:
                    evidence=copy.deepcopy(ocr); regions=[]; plan=None
                    if method!='A_SHARED' and not needs_regions:
                        row['skipped_reason']='Shared verified facts already cover the registered information; no reference consulted.'
                    elif method=='B_LOCAL_CROPS':
                        regions=label_regions.local_regions(ocr,meta['size'])
                    elif method=='C_IMAGE_REGIONS':
                        fact=label_regions.locate_regions(image,ocr,allow_generation=True)
                        plan=fact['plan']; regions=plan['regions']; row['region_fact']=fact
                    elif method=='D_TEXT_REGIONS':
                        body=label_regions.region_request(image,ocr)
                        body['contents'][0]['parts']=[x for x in body['contents'][0]['parts'] if 'inlineData' not in x]
                        response=gemini.request_json(f'models/{MODEL}:generateContent',body,timeout=label_regions.TIMEOUT_SECONDS)
                        plan=label_regions.RegionPlan.model_validate_json(gemini.response_text(response)).model_dump()
                        regions=plan['regions']; row['raw_response']=response
                    row['regions']=regions
                    if regions:
                        crop=read_regions(image,regions); row['crop_ocr']=crop
                        evidence['detail_lines']=[*evidence.get('detail_lines',[]),*crop['lines']]
                    observation=extract_ocr_observation(evidence).model_dump()
                    if plan and plan['multiple_products']:
                        verified=label_regions.withhold_multiple_products(verify_with_rule_support(observation,evidence,meta['sha256'][:16]))
                        output=describe([verified],profile);output['source_mode']='label'
                        output=refine(output,profile,[{'image_id':meta['sha256'][:16],'observation':observation,'ocr':evidence,'verified':verified}])
                    else:
                        output=final_output(observation,evidence,meta['sha256'][:16],profile)
                    row.update(status='complete',observation=observation,output=output)
                except Exception as error:
                    observation=extract_ocr_observation(ocr).model_dump()
                    output=final_output(observation,copy.deepcopy(ocr),meta['sha256'][:16],profile)
                    row.update(status='local_fallback',error_type=type(error).__name__,http_status=getattr(error,'status_code',None),output=output)
                row['physical_calls']=len(events)-count
                row['wall_seconds_not_comparable']=round(time.perf_counter()-started,3)
                row['score']=score_alternatives(row['output'],case['reference'],profile.model_dump())
                rows.append(row); write(out/'predictions.json',rows)
                print(json.dumps({k:row[k] for k in ['id','split','method','status','physical_calls']},ensure_ascii=False),flush=True)
    assert budget_summary()['generation_attempts']-before==len(events)
    assert all(sha(p)==h for p,h in hashes.items())
    assert all(sha(p)==h for p,h in immutable.items())
    summary={'created_at':datetime.now(timezone.utc).isoformat(),'new_physical_calls':len(events),
      'source_and_reference_hashes_unchanged':True,'independent_human_gold':False,
      'scope':protocol['scope'],'model_or_crop_failures':{m:sum(x['status']=='local_fallback' for x in rows if x['method']==m) for m in ['A_SHARED','B_LOCAL_CROPS','C_IMAGE_REGIONS','D_TEXT_REGIONS']},
      'methods':{m:aggregate([x['score'] for x in rows if x['method']==m]) for m in ['A_SHARED','B_LOCAL_CROPS','C_IMAGE_REGIONS','D_TEXT_REGIONS']},
      'splits':{s:{m:aggregate([x['score'] for x in rows if x['method']==m and x['split']==s]) for m in ['A_SHARED','B_LOCAL_CROPS','C_IMAGE_REGIONS','D_TEXT_REGIONS']} for s in ['development','retained']},
      'caveats':['Six now-exposed development images plus two retained images from the same manufacturer group.',
                 'AI image-only references frozen before original model outputs, not independent human gold.',
                 'All forty allergy labels are positive; no specificity or physical-camera claim.',
                 'C/D have identical prompt, OCR text and coordinates; only image bytes differ.',
                 'B/C/D have at most two additional crops with identical OCR and final rules.',
                 'All three recovery methods skip when shared verified facts already cover the profile; gate never reads references.',
                 'A/B reuse saved original OCR and crop caches can be shared; wall time is not a latency comparison.',
                 'Failed region requests/crops preserve shared verified local facts; all cases remain scored and failure counts are shown separately.',
                 'Model coordinates are untrusted selectors, never food evidence. Only actual crop OCR is verified.']}
    write(out/'summary.json',summary)
    write(out/'input_hashes.json',{p.relative_to(ROOT).as_posix():h for p,h in immutable.items()})
    print(json.dumps({'new_calls':len(events),'methods':{m:{k:v[k] for k in ['decision_correct','decision_total','known_sugar_recalled','known_sugar_total']} for m,v in summary['methods'].items()}},ensure_ascii=False),flush=True)


if __name__=='__main__': main()
