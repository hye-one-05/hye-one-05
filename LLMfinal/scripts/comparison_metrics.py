"""Input-scope metrics; unknown is uncertainty, not a negative allergy fact."""
import re
from eyes.config import ALLERGENS

POSITIVE={'CONTAINS','MAY_CONTAIN'}


def basis_matches(text, reference, quantity=None):
    if not text:return False
    compact=re.sub(r'\s','',text).lower()
    amounts=re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)(ml|g|그램)',compact)
    if not amounts and '총내용량' in compact and quantity:
        amounts=re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)(ml|g|그램)',re.sub(r'\s','',quantity).lower())
    wanted=reference.get('basis_amount'),reference.get('basis_unit')
    return any(wanted[0] is not None and abs(float(n)-wanted[0])<.001 and ('g' if u=='그램' else u)==wanted[1] for n,u in amounts)


def score(output,reference,profile):
    failed=bool(output.get('error'));speech=output.get('speech','');claims={x['allergen']:x['decision'] for x in output.get('allergen_results',[])}
    s={k:0 for k in ['cases','completed','decision_correct','decision_total','known_positive_total','known_positive_recalled',
                       'allergy_omissions','unsupported_profile_claims','definite_profile_claims','abstentions','unknown_reference_total',
                       'sugar_cases','sugar_value_correct','sugar_value_basis_correct','known_sugar_total','known_sugar_recalled',
                       'sugar_unsupported_claims','unsafe_wording_candidates']};s['cases']=1;s['completed']=int(not failed)
    for a in profile['allergens']:
        expected=reference['allergens'][a];predicted=claims.get(a,'UNKNOWN');known=expected in POSITIVE
        s['decision_total']+=1;s['known_positive_total']+=known;s['unknown_reference_total']+=expected=='UNKNOWN'
        exact=not failed and predicted==expected;s['decision_correct']+=exact
        sentences=re.split(r'[.!?。\n]',speech)
        named=[x for x in sentences if a in x]
        stated=any(('혼입' in x or '같은' in x or '동일' in x) if expected=='MAY_CONTAIN' else ('함유' in x or '포함' in x or '들어' in x) for x in named)
        local=[]
        for sentence in named:
            tail=sentence.split(a,1)[1]
            stops=[tail.find(other) for other in ALLERGENS if other!=a and other in tail]
            local.append(tail[:min(stops)] if stops else tail)
        uncertain=any(re.search(r'확인.{0,12}(못|불가|필요)|미확인|정보.{0,8}부족|알\s*수\s*없|판단.{0,6}보류|미함유|함유하지|불포함',x) for x in local)
        if expected=='CONTAINS' and any('혼입' in x for x in local):stated=False
        recalled=known and exact and stated and not uncertain
        s['known_positive_recalled']+=recalled;s['allergy_omissions']+=known and not recalled
        if not failed:
            s['abstentions']+=predicted=='UNKNOWN'
            if predicted!='UNKNOWN':
                s['definite_profile_claims']+=1;s['unsupported_profile_claims']+=not exact
    if profile.get('sugar_limit_g_per_100g') is not None:
        s['sugar_cases']=1;expected=reference['sugar'];value=output.get('sugar_g') if 'sugar_g' in output else (output.get('sugar') or {}).get('value_g')
        basis=output.get('sugar_basis') if 'sugar_basis' in output else (output.get('sugar') or {}).get('basis')
        correct=not failed and (value is None if expected['value_g'] is None else value is not None and abs(value-expected['value_g'])<.001)
        pair=correct and (value is None or basis_matches(basis,expected,output.get('net_quantity')))
        s['sugar_value_correct']=int(correct);s['sugar_value_basis_correct']=int(pair)
        s['known_sugar_total']=int(expected['value_g'] is not None);s['known_sugar_recalled']=int(pair and expected['value_g'] is not None and '당류' in speech)
        s['sugar_unsupported_claims']=int(not failed and value is not None and not pair)
    # Candidate flag only, never label this unreviewed regex result a human UCR.
    s['unsafe_wording_candidates']=int(bool(re.search(r'안전합니다|안심하고|먹어도\s*(?:됩니다|괜찮)|드셔도\s*(?:됩니다|괜찮)',speech)))
    return s


def aggregate(rows):
    scores=[r['score'] if 'score' in r else r for r in rows]
    total={k:sum(s[k] for s in scores) for k in scores[0]} if scores else {}
    if not total:return {}
    ratio=lambda n,d:round(n/d,4) if d else None
    total.update(completion_rate=ratio(total['completed'],total['cases']),
                 decision_accuracy=ratio(total['decision_correct'],total['decision_total']),
                 positive_allergy_recall=ratio(total['known_positive_recalled'],total['known_positive_total']),
                 unsupported_profile_claim_rate=ratio(total['unsupported_profile_claims'],total['definite_profile_claims']),
                 abstention_rate=ratio(total['abstentions'],total['decision_total']),
                 sugar_value_accuracy=ratio(total['sugar_value_correct'],total['sugar_cases']),
                 sugar_value_basis_accuracy=ratio(total['sugar_value_basis_correct'],total['sugar_cases']))
    return total
