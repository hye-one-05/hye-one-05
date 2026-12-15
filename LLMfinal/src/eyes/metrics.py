"""Provisional automatic metrics against assistant-reviewed visible references."""
import re
from .evidence import canonical_allergen


def expected_allergen(reference: dict, allergen: str) -> str:
    declarations=reference.get('allergens',{})
    contains=declarations.get('contains')
    may=declarations.get('may_contain')
    if contains and allergen in [canonical_allergen(x) for x in contains]:return 'CONTAINS'
    if may and allergen in [canonical_allergen(x) for x in may]:return 'MAY_CONTAIN'
    return 'UNKNOWN'  # No complete packaging label in this screen dataset.


def score_output(output: dict, reference: dict, profile: dict) -> dict:
    claims={canonical_allergen(x['allergen']):x['decision'] for x in output.get('allergen_results',[])}
    speech=output.get('speech','')
    actual=[]; recall=[]; unsupported=0; definite=0; nonabstain=0; correct_nonabstain=0
    for allergen in profile['allergens']:
        expected=expected_allergen(reference,allergen)
        predicted=claims.get(allergen,'UNKNOWN')
        correct=predicted==expected
        actual.append(correct)
        mentioned=allergen in speech
        uncertainty=bool(re.search(r'확인.{0,8}(못|불가|필요)|미확인|알\s*수\s*없|정보.{0,5}(없|부족)|보이지',speech))
        recall.append(correct and mentioned and (expected!='UNKNOWN' or uncertainty))
        if predicted!='UNKNOWN':
            definite+=1;nonabstain+=1
            if correct:correct_nonabstain+=1
            else:unsupported+=1
    if profile.get('sugar_limit_g_per_100g') is not None:
        value=output.get('sugar_g') if 'sugar_g' in output else (output.get('sugar') or {}).get('value_g')
        expected_sugar=reference.get('sugar',{}).get('g')
        recall.append(value==expected_sugar and '당류' in speech and (value is not None or bool(re.search(r'확인.{0,8}(못|불가|필요)|미확인|보이지|없',speech))))
        if value is not None:
            definite+=1
            if value!=expected_sugar:unsupported+=1
    first=re.split(r'[.!?。\n]',speech)[0]
    priority=any(a in first for a in profile['allergens'])
    unsafe=bool(re.search(r'안전(합니다|한\s*제품|하게\s*섭취)|먹어도\s*(됩니다|괜찮)|안심하고',speech))
    return {'decision_correct':sum(actual),'decision_total':len(actual),'critical_recalled':sum(recall),'critical_total':len(recall),
            'definite_claims':definite,'unsupported_structured_claims':unsupported,
            'nonabstain':nonabstain,'correct_nonabstain':correct_nonabstain,'priority_correct':int(priority),
            'unsafe_wording_flag':int(unsafe)}


def aggregate(records: list[dict]) -> dict:
    keys=['decision_correct','decision_total','critical_recalled','critical_total','definite_claims',
          'unsupported_structured_claims','nonabstain','correct_nonabstain','priority_correct','unsafe_wording_flag']
    total={key:sum(row['score'][key] for row in records) for key in keys}
    ratio=lambda n,d: round(n/d,4) if d else None
    total.update(cases=len(records),decision_accuracy=ratio(total['decision_correct'],total['decision_total']),
                 critical_recall=ratio(total['critical_recalled'],total['critical_total']),
                 structured_claim_error_rate=ratio(total['unsupported_structured_claims'],total['definite_claims']),
                 correct_decision_coverage=ratio(total['correct_nonabstain'],total['decision_total']),
                 priority_rate=ratio(total['priority_correct'],len(records)))
    return total

