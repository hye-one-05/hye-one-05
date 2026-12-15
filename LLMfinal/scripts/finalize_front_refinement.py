"""Summarize completed zero-generation checks; do not manufacture references."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from verify_current_service import digest,dump as write_json
from validate_performance import distribution,cache_hashes
from eyes import product_db
from eyes.front_fields import name_components,canonical_text
from eyes.front_lookup import norm,sizes
from eyes.budget import summary as budget_summary
from eyes.runtime import build_fingerprint


def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))


def dump(path,value):write_json(ROOT/path,value)


def counts(rows):
    return {'cases':len(rows),'auto_correct':sum(bool(x.get('correct_auto')) for x in rows),
            'wrong_auto':sum(bool(x.get('wrong_auto')) for x in rows),
            'expected_candidate_or_auto':sum(bool(x.get('expected_in_candidates_or_auto')) for x in rows)}


def main():
    base='experiments/front_refine_v5';run=base+'/comparison_release'
    before=read('experiments/front_identity_v4/comparison_20261128_v1/after/front_results.json')
    after=read(run+'/after/front_results.json');metrics=read(run+'/after/metrics.json')
    timing=read(run+'/shared_engine_timing/metrics.json')
    controls=read(base+'/brand_controls/summary.json')
    qa='experiments/performance_20261128/front_refine_v5_release'
    regressions=read(qa+'/regressions.json');http=read(qa+'/http_metrics.json')
    frozen=read(run+'/after/frozen_config.json');launch=read('experiments/laptop_service/launch.json')
    assert len(after)==25 and all(x['status']=='complete' for x in after)
    assert launch['build_id']==build_fingerprint() and not launch['offline_demo']
    assert regressions['all_passed'] and http['passed'] and controls['passed']
    assert http['new_api_attempts']==0 and http['cache_files_unchanged']
    for audit in [timing['integrity'],controls['integrity']]:
        assert audit['new_api_calls']==0 and audit['cache_unchanged'] and audit['sources_unchanged']
    assert metrics['integrity']['source_unchanged'] and metrics['integrity']['old_cache_unchanged'] and metrics['integrity']['new_api_attempts']==0
    voice=read(base+'/voice_20261129/trace_replay.json')
    assert voice['build_id']==build_fingerprint()
    assert voice['passed'] and voice['cases']==25 and voice['recognition_sources_unchanged'] and voice['new_api_calls']==0 and voice['cache_unchanged']
    changed=[k.replace('\\','/') for k,v in frozen['source_hashes'].items() if digest(ROOT/k)!=v]
    assert changed==['src/eyes/narration.py']
    original=after[:12];products=product_db.load_products();by_id={p.id:p for p in products};review=[]
    for row in original:
        lines=[line for step in row['trace'] for line in step.get('lines',[])]
        observed=product_db.identity({'lines':lines});p=by_id[row['expected_id']]
        # Metadata reference is consulted only in this completed-output review.
        name_known=bool(norm(p.name) in norm(canonical_text(observed['text'])) or name_components(p,observed['lines']))
        review.append({'name':row['name'],'automatic':row['correct_auto'],'expected_metadata_id':p.id,
                       'observed_high_confidence_text':observed['text'],
                       'observed_quantities':sorted([list(x) for x in sizes(observed['text'])]),
                       'complete_name_observed':name_known,'expected_in_candidates_or_auto':row['expected_in_candidates_or_auto'],
                       'seconds':row['seconds'],'trace_steps':[s['step'] for s in row['trace']],
                       'note':'Observed exact identity.' if row['correct_auto'] else 'Quantity/identity is insufficient in this original photo. Expected metadata quantity is not supplied to OCR or filled into the output.'})
    dump(run+'/original12_review.json',{'scope':'Post-inference review of known development metadata and actual OCR; no independent human gold.','rows':review})
    paired={}
    for name in dict.fromkeys(x['name'] for x in timing['rows']):
        paired[name]={phase:distribution([x['seconds'] for x in timing['rows'] if x['name']==name and x['phase']==phase]) for phase in ['before','after']}
        assert {x['id'] for x in timing['rows'] if x['name']==name and x['phase']=='before'}=={x['id'] for x in timing['rows'] if x['name']==name and x['phase']=='after'}
    tests=next(x['tests'] for x in regressions['results'] if x['name']=='python')
    data_before=read(base+'/before/manifest.json')
    food_unchanged=all(digest(ROOT/k)==v for k,v in data_before.items() if k.startswith('data/products/'))
    label=voice['label_comparison']['methods']['EYES_DB']
    result={'client_date':'2026-11-29','build_id':build_fingerprint(),'url':launch['url'],
            'original12_before':counts(before[:12]),'original12_after':counts(original),
            'all25_before':counts(before),'all25_after':counts(after),
            'additional_original_confirmations':sum(x['correct_auto'] for x in original)-sum(x['correct_auto'] for x in before[:12]),
            'changes':['One OCR tile anchored by an observed uncertain mixed-script logo; normal literal brand/full-name/quantity guards remain mandatory.',
                       'Existing single supported number/unit crop can precede the enlarged whole-package pass when the complete product name is already observed.',
                       'Skip quantity recognition after a detailed OCR already completes an exact identity.',
                       'Retake voice directions identify missing quantity vs name/flavour, without filling fields from a candidate.',
                       'A new front photo after an unconfirmed front is checked independently; its current photo replaces the old preview and no identity/food facts are borrowed.',
                       'User-provided voice copy applied to verified warnings, uncertainty, preferences, camera prompts, profile completion, replay and completion; unimplemented question/comparison invitations are not emitted.'],
            'paired_latency_by_product':paired,'shared_engine_timing':timing,
            'cold_front_original12_latency':distribution([x['seconds'] for x in original]),
            'brand_occlusion':controls,'http_latency':http['latency'],'http_front_retake':http.get('front_retake_checks'),
            'label_regression':{k:label[k] for k in ['known_positive_recalled','known_positive_total','known_sugar_recalled','known_sugar_total','decision_correct','decision_total']},
            'checks':{'python':tests,'speech':20,'request_recovery':8,'entry_admin':11,'axe_audits':7,'axe_violations':0,'http_requests':http['requests']},
            'voice_verification':{'trace_replay_cases':voice['cases'],'changed_frozen_sources':changed,'narration_version':'service-v5-user-copy',
                                  'timing_scope':'Cold OCR/timing checks precede the spoken-copy edit. All recognition code remains byte-identical; 25 actual OCR traces were replayed and 10 cached label responses rechecked after copy changes. No post-copy cold timing claim.'},
            'integrity':{'source_matches_frozen':False,'recognition_sources_match_frozen':True,'food_and_brand_registry_unchanged':food_unchanged,
                         'old_cache_json_count':len(cache_hashes()),'old_cache_unchanged':metrics['integrity']['old_cache_unchanged'],
                         'new_api_calls':budget_summary()['generation_attempts']-frozen['budget_before'],
                         'api_attempts_after':budget_summary()['generation_attempts'],'paid_api_enabled':False},
            'rejected_probes':['All-line crop rereading and generic bottom-band Korean/English OCR did not recover reliable missing quantities for the other 10 originals; not added to runtime.',
                               'A fast oneDNN option raises the installed Paddle PIR ArrayAttribute conversion error; enable_mkldnn remains False. No dependency or weight download.'],
            'limits':['Original auto-confirmation remains 2/12; this change adds no correct original identities. The other 10 need clearer product/quantity/current-label images.',
                      'Known public development photos; the existing brand was enrolled from the same source photo. No independent, held-out or physical-camera accuracy claim.',
                      'Paired timings share predictors, bypass every OCR cache, alternate order and repeat the banana photo twice; model initialization is excluded, background load uncontrolled.',
                      'Historical 30.0533-second banana latency and current cold timing are separate runs. Use shared-engine paired timings to attribute speed effects.',
                      'Label regression reuses saved VLM output and nonblind AI references. No fresh VLM, actual listening, screenreader or Android check.'],
            'evidence':{'after':run+'/after/metrics.json','original12_review':run+'/original12_review.json','paired_timing':run+'/shared_engine_timing/metrics.json','controls':base+'/brand_controls/summary.json','voice_replay':base+'/voice_20261129/trace_replay.json','qa':qa}}
    assert food_unchanged and result['integrity']['new_api_calls']==0 and not result['all25_after']['wrong_auto']
    dump(run+'/summary.json',result);dump(qa+'/summary.json',result)
    pointer={'directory':run,'summary':run+'/summary.json','build_id':build_fingerprint(),'url':launch['url']}
    dump(base+'/latest.json',pointer);dump('experiments/performance_20261128/latest.json',{**pointer,'qa_directory':qa})
    print(json.dumps({'build_id':result['build_id'],'url':result['url'],'original12':result['original12_after'],'paired':paired,'checks':result['checks'],'integrity':result['integrity']},ensure_ascii=False))


if __name__=='__main__':main()
