"""Reprocess the frozen cohort using cached VLM responses and local OCR only."""
import hashlib,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes import verification,pipeline
from eyes.budget import summary
from eyes.personalization import Profile
from eyes.imaging import prepare_image
from eyes.config import MODEL
from eyes.ocr import OCR_VERSION
from eyes.schemas import ProductObservation
from verify_current_service import inference_one,compare,dump,digest
from rescore_assistant_visual import validate_review,uncertainty_sensitivity


def main():
    source_pointer=json.loads((ROOT/'experiments/service_verification/primary.json').read_text(encoding='utf-8'))
    source=(ROOT/source_pointer['directory']).resolve()
    if not source.is_relative_to((ROOT/'experiments/service_verification').resolve()):raise ValueError('Invalid source run')
    protocol=json.loads((source/'frozen_config.json').read_text(encoding='utf-8'))['protocol']
    if protocol!=verification.protocol():raise ValueError('The paired cohort changed')
    original=source/'predictions.jsonl';original_hash=digest(original)
    reference=ROOT/'data/annotations/assistant_visual_service_review_v1.json';reference_hash=digest(reference)
    prior_ref=ROOT/'data/annotations/assistant_reference_adjudication_v4.json';prior_hash=digest(prior_ref)
    budget=summary()['generation_attempts'];profile=Profile(**protocol['profile'])
    directory=ROOT/'experiments/allergen_recovery_v1'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    paths=[*sorted((ROOT/'src/eyes').glob('*.py')),Path(__file__),ROOT/'scripts/verify_current_service.py',ROOT/'scripts/rescore_assistant_visual.py',ROOT/'scripts/comparison_metrics.py',ROOT/'scripts/rescore_adjudicated.py',ROOT/'prompts/extract_product_v2.txt']
    dump(directory/'frozen_config.json',{'protocol':protocol,'source_run':source_pointer['directory'],'files':{p.relative_to(ROOT).as_posix():digest(p) for p in paths},
        'reference_sha256':reference_hash,'max_new_calls':0,'scope':'Cached-response development regression, same nonblind AI reference. No training or independent test.'})
    for p in paths:
        target=directory/'source_snapshot'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    fingerprint=json.dumps({'model':MODEL,'prompt':(ROOT/'prompts/extract_product_v2.txt').read_text(encoding='utf-8'),
        'schema':ProductObservation.model_json_schema(),'ocr':OCR_VERSION},sort_keys=True).encode()
    cached={}
    for sample in protocol['samples']:
        data,_=prepare_image(verification.image_path(sample['id']).read_bytes());key=hashlib.sha256(data+fingerprint).hexdigest()
        path=ROOT/'.local/cache/extractions'/f'{key}.json'
        fact=json.loads(path.read_text(encoding='utf-8'));cached[sample['id']]=(path,fact)
        dump(directory/'input_snapshots'/f"{sample['id']}.json",fact)
    deny=AssertionError('This regression must not call a model or save human reviews')
    rows=[];started=time.perf_counter()
    with patch('eyes.gemini.request_json',side_effect=deny),patch('eyes.baselines.request_json',side_effect=deny),patch('eyes.pipeline.generate_observation',side_effect=deny),patch('eyes.verification.save_review',side_effect=deny):
        for method in protocol['methods']:
            for sample in protocol['samples']:
                result=inference_one(sample,method,profile,False);rows.append(result)
                with (directory/'predictions.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(result,ensure_ascii=False)+'\n')
        if any(r['status']!='complete' for r in rows):raise RuntimeError('Cached cohort incomplete; retain failed run for diagnosis')
    for sid,(path,before) in cached.items():
        after=json.loads(path.read_text(encoding='utf-8'))
        if before['raw_response']!=after['raw_response'] or before['observation']!=after['observation']:raise AssertionError('VLM input changed')
        dump(directory/'processed_snapshots'/f'{sid}.json',after)
    # Reference annotations enter only scoring, after every inference finishes.
    review=json.loads(reference.read_text(encoding='utf-8'));refs=validate_review(review,protocol)
    previous=[json.loads(line) for line in original.read_text(encoding='utf-8').splitlines()]
    before=compare(previous,refs,protocol['profile'],protocol['methods']);after=compare(rows,refs,protocol['profile'],protocol['methods'])
    normalized,accepted=uncertainty_sensitivity(rows,refs)
    sensitivity=compare(normalized,refs,protocol['profile'],protocol['methods'])
    changes=[]
    for row in rows:
        old=next(r for r in previous if (r['id'],r['method'])==(row['id'],row['method']))
        decisions=lambda output:{x['allergen']:x['decision'] for x in output.get('allergen_results',[])}
        a=decisions(old['output']);b=decisions(row['output'])
        for name in set(a)|set(b):
            if a.get(name)!=b.get(name):changes.append({'id':row['id'],'method':row['method'],'allergen':name,'before':a.get(name),'after':b.get(name),
                'evidence':[e for e in row['output'].get('evidence',[]) if e.get('field')=='allergen' and e.get('value')==name and e['status']=='OCR_SUPPORTED']})
    assert digest(original)==original_hash and digest(reference)==reference_hash and digest(prior_ref)==prior_hash
    assert summary()['generation_attempts']==budget
    metrics={'reference_type':'AI_assistant_visual_review_nonblind','evaluation_type':'cached_response_reprocessing',
        'ai_reviewed_products':10,'human_reviewed_products':0,'independent_test':False,'before_comparison':before,'comparison':after,
        'scoped_uncertainty_sensitivity':sensitivity,'accepted_scoped_nonappearance':accepted,'new_gemini_calls':0,
        'budget_generation_attempts_before':budget,'budget_generation_attempts_after':summary()['generation_attempts'],
        'frozen_vlm_responses_unchanged':True,'original_predictions_sha256':original_hash,'reference_sha256':reference_hash,
        'wall_seconds':round(time.perf_counter()-started,3),
        'scope':'Same public development cohort and nonblind AI reference, cached VLM responses plus new local OCR/rules. Post-hoc regression, not new inference, independent accuracy, or physical-camera validation.'}
    dump(directory/'metrics.json',metrics);dump(directory/'changes.json',changes)
    dump(ROOT/'experiments/allergen_recovery_v1/latest.json',{'directory':directory.relative_to(ROOT).as_posix()})
    print(json.dumps({'directory':directory.relative_to(ROOT).as_posix(),'new_gemini_calls':0,'changed_allergy_decisions':len(changes),
        'methods':{m:{k:s[k] for k in ['known_positive_recalled','known_positive_total','known_sugar_recalled','known_sugar_total']} for m,s in after['methods'].items()}},ensure_ascii=False))


if __name__=='__main__':main()
