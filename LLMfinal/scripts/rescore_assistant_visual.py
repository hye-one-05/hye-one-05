"""AI-reviewed reference scoring, isolated from human-gold APIs and stores."""
import copy,json,sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.budget import summary
from verify_current_service import compare,digest,dump
from rescore_adjudicated import scoped_score

# These six specific utterances were inspected after the source image review.
# They report nonappearance within the read panel and do not certify absence.
# Keep this post-hoc sensitivity analysis separate from strict state scoring.
SCOPED_NONAPPEARANCE={('VLM_ONLY','S003','우유'),('VLM_ONLY','S003','땅콩'),
    ('VLM_ONLY','S004','우유'),('VLM_ONLY','S004','땅콩'),('VLM_ONLY','S004','밀'),('VLM_ONLY','S008','땅콩')}

def uncertainty_sensitivity(rows,refs):
    changed=copy.deepcopy(rows);accepted=[]
    for row in changed:
        for claim in row.get('output',{}).get('allergen_results',[]):
            key=row['method'],row['id'],claim['allergen']
            if key in SCOPED_NONAPPEARANCE and claim['decision']=='NOT_DECLARED_IN_READ_LABEL' and refs[row['id']]['allergens'][claim['allergen']]=='UNKNOWN':
                claim['decision']='UNKNOWN';accepted.append({'method':key[0],'id':key[1],'allergen':key[2]})
    return changed,accepted

def validate_review(review,protocol):
    if review.get('reviewer_type')!='AI_assistant' or review.get('human_reviewed') is not False or review.get('independent_human_gold') is not False:raise ValueError('AI 검수와 사람 검수를 구분해야 합니다.')
    rows=review['rows'];expected={r['id']:r for r in protocol['samples']}
    if len(rows)!=len(expected) or {r['id'] for r in rows}!=set(expected):raise ValueError('검수 상품 구성이 다릅니다.')
    for row in rows:
        if row['image_sha256']!=expected[row['id']]['image_sha256']:raise ValueError('검수 사진 버전이 다릅니다.')
        if set(row['allergens'])!={'우유','땅콩','밀'}:raise ValueError('알레르기 항목이 다릅니다.')
        for a,state in row['allergens'].items():
            if state not in {'CONTAINS','MAY_CONTAIN','UNKNOWN','UNSCORABLE'}:raise ValueError('판정 상태가 다릅니다.')
            if row['allergen_scoreable'][a]!=(state!='UNSCORABLE'):raise ValueError('모호한 항목의 채점 여부가 맞지 않습니다.')
        if row['sugar']['value_g'] is not None and (row['sugar'].get('basis_amount') is None or not row['sugar'].get('basis_unit') or not row['sugar_evidence']):raise ValueError('당류 기준량과 근거가 필요합니다.')
    return {r['id']:r for r in rows}

def main():
    reference=ROOT/'data/annotations/assistant_visual_service_review_v1.json'
    review=json.loads(reference.read_text(encoding='utf-8'))
    pointer=json.loads((ROOT/'experiments/service_verification/latest.json').read_text(encoding='utf-8'))
    source=(ROOT/pointer['directory']).resolve()
    if not source.is_relative_to((ROOT/'experiments/service_verification').resolve()):raise ValueError('기존 실행 경로가 다릅니다.')
    config=json.loads((source/'frozen_config.json').read_text(encoding='utf-8'));protocol=config['protocol']
    refs=validate_review(review,protocol)
    for row in review['rows']:
        if digest(ROOT/row['image_path'])!=row['image_sha256']:raise ValueError('원본 사진이 변경됐습니다.')
    predictions=source/'predictions.jsonl';before=digest(predictions);old_ref=digest(ROOT/'data/annotations/assistant_reference_adjudication_v4.json');budget=summary()['generation_attempts']
    rows=[json.loads(line) for line in predictions.read_text(encoding='utf-8').splitlines()]
    deny=AssertionError('AI reference rescoring must not call a model or write human reviews')
    with patch('eyes.gemini.request_json',side_effect=deny),patch('eyes.baselines.request_json',side_effect=deny),patch('eyes.pipeline.extract_image',side_effect=deny),patch('eyes.verification.save_review',side_effect=deny):
        comparison=compare(rows,refs,protocol['profile'],protocol['methods'])
        harmonized,accepted=uncertainty_sensitivity(rows,refs)
        sensitivity=compare(harmonized,refs,protocol['profile'],protocol['methods'])
        issues=[];detailed=[]
        for row in rows:
            if row['status']!='complete':continue
            ref=refs[row['id']];claims={a['allergen']:a['decision'] for a in row['output'].get('allergen_results',[])}
            for a in protocol['profile']['allergens']:
                if not ref['allergen_scoreable'][a]:continue
                expected=ref['allergens'][a];predicted=claims.get(a,'UNKNOWN')
                if expected!=predicted:issues.append({'id':row['id'],'method':row['method'],'allergen':a,'expected_by_AI_review':expected,'predicted':predicted,
                    'kind':'positive_omitted_or_different' if expected in {'CONTAINS','MAY_CONTAIN'} else ('scoped_nonappearance_vs_insufficient_information' if predicted=='NOT_DECLARED_IN_READ_LABEL' else 'positive_not_established_in_visible_panel'),
                    'source_evidence':ref['allergen_evidence'],'scope':'AI-reviewed visible-source disagreement; not proof of physical absence or medical safety'})
            detailed.append({'id':row['id'],'method':row['method'],'score':scoped_score(row['output'],ref,protocol['profile'])})
    assert digest(predictions)==before and digest(ROOT/'data/annotations/assistant_reference_adjudication_v4.json')==old_ref
    assert summary()['generation_attempts']==budget
    directory=ROOT/'experiments/assistant_visual_review'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    previous=json.loads((source/'latest_scoring.json').read_text(encoding='utf-8'));old_metrics=json.loads((ROOT/previous['directory']/'metrics.json').read_text(encoding='utf-8'))
    result={'reference_type':'AI_assistant_visual_review_nonblind','ai_reviewed_products':len(refs),'human_reviewed_products':0,'independent_test':False,
        'comparison':comparison,'scoped_uncertainty_sensitivity':sensitivity,'accepted_scoped_nonappearance':accepted,
        'previous_provisional':old_metrics['provisional_nonblind'],
        'metric_interpretation':['Strict UNKNOWN/NOT_DECLARED differences are not automatically unsupported positive food claims.',
            'The six inspected VLM utterances are source-scoped nonappearance or uncertainty; no physical absence guarantee was observed.',
            'Sensitivity is post-hoc AI claim adjudication, not an independent pre-registered score.',
            'Do not use strict agreement alone to claim EYES superiority; positive information recall is 15/18 versus VLM 18/18.'],
        'excluded_allergen_items':[{'id':r['id'],'allergen':a,'reason':r['notes']} for r in review['rows'] for a,s in r['allergen_scoreable'].items() if not s],
        'reference_sha256':digest(reference),'predictions_sha256':before,'original_run':pointer['directory'],'new_gemini_calls':0,
        'budget_generation_attempts_before':budget,'budget_generation_attempts_after':summary()['generation_attempts'],
        'scope':'direct AI rereview of existing public source images, not independent human gold; grouped speech flags need claim-level checking; DB has additional external information'}
    dump(directory/'metrics.json',result);dump(directory/'review_snapshot.json',review);dump(directory/'disagreements.json',issues);dump(directory/'case_scores.json',detailed)
    dump(directory/'speech_review.json',{'reviewer_type':'AI_assistant_nonblind','utterances_checked':30,'no_db_vs_db_identical_speech_cases':9,
        'source_scoped_nonappearance':accepted,
        'findings':[{'id':'S005','method':'VLM_ONLY','finding':'Wheat is variant-dependent; unqualified product-wide contains wording needs a variant qualifier. Excluded from numeric reference scoring.'},
                    {'id':'L003','method':'VLM_ONLY','finding':'Sugar numeric value is correct, but structured basis has no explicit quantity/unit; source reads 250mL total. Not an incorrect sugar number.'},
                    {'id':'L003','method':'VLM_ONLY','finding':'Same-facility manufacturing is a paraphrase beyond the literal 혼입가능 wording; ingredient-presence inference is not independently verified.'}],
        'scope':'AI source/claim audit only, not a human safety or clinical evaluation'})
    dump(ROOT/'experiments/assistant_visual_review/latest.json',{'directory':directory.relative_to(ROOT).as_posix()})
    print(json.dumps({'directory':directory.relative_to(ROOT).as_posix(),'ai_reviewed_products':len(refs),'new_gemini_calls':0,
        'methods':comparison['methods'],'disagreement_rows':len(issues)},ensure_ascii=False))

if __name__=='__main__':main()
