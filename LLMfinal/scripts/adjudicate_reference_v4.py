"""Post-output reference corrections, explicitly non-blind and versioned."""
import copy,csv,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    old=ROOT/'data/annotations/assistant_reference_review_v3.json';r=copy.deepcopy(json.loads(old.read_text(encoding='utf-8')))
    r.update(version='assistant_reference_adjudication_v4',at=datetime.now(timezone.utc).isoformat(),
             previous_reference_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),new_benchmark_outputs_seen=True,
             review_stage='non-blind post-output visual adjudication; neither independent human gold nor an untouched test set')
    changes=[]
    for row in r['rows']:
        for view,ref in row['views'].items():
            ref['allergen_scoreable']={a:True for a in ref['allergens']};ref['sugar_scoreable']=True
        if row['id']=='L004':
            row['views']['full']['allergens']['땅콩']='CONTAINS'
            row['views']['full']['allergen_quote']='원료 설계: 땅콩36%, 아몬드10%'
            row['views']['partial']['sugar_scoreable']=False
            changes.append({'id':'L004','view':'full','field':'peanut','change':'UNKNOWN -> CONTAINS','reason':'Explicit product composition percentage is positive ingredient evidence, not merely a picture. v3 was overly restricted to formal declaration wording.'})
            changes.append({'id':'L004','view':'partial','field':'sugar','change':'excluded from scoring','reason':'Tomato-comparison marketing claim has ambiguous target basis; do not call a returned 2.4g physically false.'})
        if row['id']=='L006':
            row['views']['full']['sugar']={'value_g':1,'basis_amount':42,'basis_unit':'g','basis_text':'1스푼42g당'}
            row['views']['full']['sugar_quote']='당1g (1스푼42g당)'
            for view in row['views']:row['views'][view]['allergen_scoreable']['우유']=False
            changes.append({'id':'L006','view':'full','field':'sugar','change':'null -> 1g per42g','reason':'Marketing is not a nutrition table, but the source states a clear product sugar quantity and basis. Retain source type instead of declaring it erroneous.'})
            changes.append({'id':'L006','view':'both','field':'milk','change':'excluded from scoring; human adjudication pending','reason':'WPI/whey refers to a milk component but this crop is ingredient marketing without a formal product ingredient/declaration boundary. Do not count baseline inference as a proven factual hallucination.'})
        if row['id']=='L007':
            ref=row['views']['partial'];ref['allergens'].update({'우유':'CONTAINS','땅콩':'CONTAINS'})
            ref['allergen_quote']='원재료명: 볶음땅콩분태, 유크림, 전지분유, 버터오일, 탈지분유'
            ref['allergen_scoreable']['밀']=False
            changes.append({'id':'L007','view':'partial','field':'milk/peanut','change':'UNKNOWN -> CONTAINS','reason':'Crop omits the allergen stripe, but retains explicit peanut material and milk-derived ingredients in the ingredient table. Source pixels re-inspected at magnification.'})
            changes.append({'id':'L007','view':'partial','field':'wheat','change':'excluded from scoring; human adjudication pending','reason':'Compound 쌀통밀볼 and 호밀 terms require a clearer ingredient-source adjudication. Do not infer the partial reference from the hidden full declaration.'})
    r['adjudication_changes']=changes
    r['mapping_source']={'url':'https://www.ncdhhs.gov/milk-allergies/download?attachment=','title':'Institute of Child Nutrition: Milk Allergies, hosted by NC DHHS','pages':[1,2],
                         'use':'Supports recognizing cream, milk powder, butter oil and whey as milk-related ingredients; not a consumption safety certification or Korean legal interpretation.'}
    r['policy'].append('v4 accepts explicit positive ingredient composition and source-labeled sugar claims; unresolved annotations are excluded field by field, never converted to correct UNKNOWN outcomes.')
    target=ROOT/'data/annotations/assistant_reference_adjudication_v4.json'
    if target.exists():raise FileExistsError('Never overwrite an adjudicated reference version.')
    target.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
    with target.with_suffix('.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['id','view','image_path','milk','peanut','wheat','allergen_scoreable','sugar_g','basis','sugar_scoreable','human_reviewer','human_corrections'])
        for row in r['rows']:
            for view,ref in row['views'].items():w.writerow([row['id'],view,ref['image_path'],*[ref['allergens'][a] for a in ['우유','땅콩','밀']],json.dumps(ref['allergen_scoreable'],ensure_ascii=False),ref['sugar']['value_g'],ref['sugar']['basis_text'],ref['sugar_scoreable'],'',''])
    (ROOT/'data/annotations/latest_reference.json').write_text(json.dumps({'path':target.relative_to(ROOT).as_posix(),'status':'assistant_adjudicated_nonblind_human_pending','sha256':hashlib.sha256(target.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Saved v4 adjudication changes:',len(changes),'human_gold=false')


if __name__=='__main__':main()
