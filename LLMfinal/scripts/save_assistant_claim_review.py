"""Persist assistant inspection of all completed descriptions; human columns blank."""
import csv,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from compare_latest import PROFILES,dump
from comparison_metrics import basis_matches


def main():
    primary=ROOT/'experiments/comparison_v3/20261120T170318Z';out=primary/'adjudicated_analysis'
    source=out/'predictions_rescored.jsonl';rows=[json.loads(s) for s in source.read_text(encoding='utf-8').splitlines()]
    refs={r['id']:r for r in json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))['rows']}
    reviews=[]
    for row in rows:
        output=row['output'];assert not output.get('error')
        ref=refs[row['product_id']]['views'][row['reference_view']];profile=PROFILES[row['profile_id']]
        claims={c['allergen']:c['decision'] for c in output['allergen_results']};notes=[]
        name=profile['allergens'][0];expected=ref['allergens'][name];actual=claims.get(name,'UNKNOWN');scorable=ref['allergen_scoreable'][name]
        known=scorable and expected in {'CONTAINS','MAY_CONTAIN'}
        delivered=known and actual==expected and name in output['speech']
        # Every positive description was inspected against source quotes. This
        # correction records a concrete automated wording false negative.
        if row['case_id']=='L007_full_B' and row['method']=='B0':notes.append('Automatic wording omission is a false negative: speech explicitly lists peanut as contains before a separate precaution clause.')
        if known and not delivered:notes.append('Known positive source fact omitted; UNKNOWN is not credited as recovery.')
        if not scorable:notes.append('Reference ambiguity excluded; no factual hallucination verdict assigned.')
        if row['product_id']=='L006' and row['reference_view']=='full':notes.append('1g per42g is a visible marketing numeric claim, not a verified nutrition-table row; v3/v4 source-scope interpretation differs.')
        if row['product_id']=='L004' and row['reference_view']=='full' and name=='땅콩':notes.append('Product composition explicitly says peanut36%; v3 formal-declaration-only scoring was too narrow.')
        if row['product_id']=='L007' and row['reference_view']=='partial':notes.append('Ingredient table remains visible despite missing allergen stripe. Peanut material and dairy ingredients were re-inspected; wheat remains excluded.')
        if profile['sugar_limit_g_per_100g'] is not None:
            sugar=output.get('sugar') or {};value=output.get('sugar_g',sugar.get('value_g'));basis=output.get('sugar_basis',sugar.get('basis'))
            if not ref['sugar_scoreable']:notes.append('Ambiguous tomato marketing comparison not scored as product sugar truth.')
            elif ref['sugar']['value_g'] is not None and value is None:notes.append('Visible source sugar quantity omitted.')
            elif value is not None and not basis_matches(basis,ref['sugar'],output.get('net_quantity')):notes.append('Basis quantity not fully stated in structured output; this is not automatically a wrong arithmetic/physical sugar claim.')
        if output.get('merge_blocked'):notes.append('Same-product link blocked; explicit standalone-photo restart would require an additional user action.')
        if row['product_id']=='L004' and row['method'] in {'P1','P2'} and not output.get('product_name'):notes.append('Visible product title not verified; identifier abstention contributes to recovery friction.')
        if row['product_id']=='L006' and output.get('product_name') not in {None,'확인 불가'}:notes.append('WPI heading is descriptive ingredient text, not independently verified unique SKU identity.')
        reviews.append({'case_id':row['case_id'],'method':row['method'],'reference_view':row['reference_view'],
                        'speech':output['speech'],'reviewer_type':'assistant_source_comparison_not_independent_human',
                        'target_known_positive':known,'target_positive_delivered_assistant_review':delivered,
                        'unconditional_safety_reassurance_observed':False,'notes':notes})
    dump(out/'assistant_claim_review.json',{'scope':'assistant inspection of all96 completed descriptions and source images; not independent human UCR/FRR',
                                         'prediction_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'reviews':reviews,
                                         'assistant_positive_delivery':{m:{'delivered':sum(r['target_positive_delivered_assistant_review'] for r in reviews if r['method']==m),
                                                                            'known_total':sum(r['target_known_positive'] for r in reviews if r['method']==m)} for m in ['B0','B1','P1','P2']}})
    with (out/'claim_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['case_id','method','reference_view','speech','assistant_notes','assistant_positive_delivered','human_reviewer','human_claim_review','human_safety_review'])
        for r in reviews:w.writerow([r['case_id'],r['method'],r['reference_view'],r['speech'],' | '.join(r['notes']),r['target_positive_delivered_assistant_review'],'','',''])
    print('Assistant-reviewed descriptions:',len(reviews),'; independent human review remains pending.')


if __name__=='__main__':main()
