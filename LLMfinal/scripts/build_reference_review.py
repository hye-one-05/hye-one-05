"""Versioned assistant image re-review; never label it independent human gold."""
from datetime import datetime,timezone
import copy,csv,hashlib,json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TARGETS=['우유','땅콩','밀']
UNKNOWN={a:'UNKNOWN' for a in TARGETS}


def main():
    labels=json.loads((ROOT/'data/manifests/label_catalog.json').read_text(encoding='utf-8'))
    screens=json.loads((ROOT/'data/manifests/catalog.json').read_text(encoding='utf-8'))
    rows=[]
    for row in screens:
        views={}
        for view,key,refkey in [('full','image_path','visible_reference'),('partial','partial_image_path','partial_visible_reference')]:
            ref=row[refkey];contains=ref['allergens'].get('contains') or []
            decisions={a:('CONTAINS' if a in contains else 'UNKNOWN') for a in TARGETS}
            notes=[]
            if row['id']=='S005' and view=='full':
                decisions['우유']='CONTAINS';notes.append('Correction: milk explicitly occurs in BOTH listed variants; wheat remains variant-dependent UNKNOWN. Runtime may conservatively abstain, but reference is not adjusted to match it.')
            if row['id']=='S012' and view=='full':
                decisions={**UNKNOWN,'땅콩':'CONTAINS'};notes.append('Correction: 80g summary vs 167g package conflict; milk/wheat product binding unresolved. Front explicitly says peanut 30% contains. Literal summary list retained separately.')
            if row['id']=='S011':notes.append('Full summary explicitly limited to cheese flavor, not every pictured flavor.')
            path=ROOT/row[key]
            views[view]={'image_path':row[key],'image_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                         'allergens':decisions,'allergen_quote':ref['allergens'].get('contains_text'),
                         'sugar':{'value_g':None,'basis_amount':None,'basis_unit':None,'basis_text':None},
                         'notes':notes,'legacy_reference':copy.deepcopy(ref)}
        rows.append({'id':row['id'],'name':row['name'],'split':row['split'],'cohort':'official_screen','views':views})
    label_quotes={
        'L001':('우유, 대두, 땅콩, 닭고기 함유','밀, 달걀, 호두, 복숭아, 토마토, 돼지고기, 쇠고기, 오징어, 새우, 게, 조개류(굴, 홍합) 혼입가능','1봉지(50g)당 당류10g'),
        'L002':('우유, 대두, 땅콩 함유','밀, 달걀, 호두, 복숭아, 토마토, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 조개류(굴, 홍합 포함) 혼입가능','1개(50g)당 당류2.4g'),
        'L003':('우유, 대두 함유','밀, 달걀, 땅콩, 호두, 잣, 복숭아, 토마토, 메밀, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 고등어, 아황산류, 조개류 혼입가능','총내용량250ml당 당류1g'),
        'L004':(None,None,'1개(50g)당 당류2.4g'),
        'L005':('밀, 대두, 토마토 함유','달걀, 우유, 땅콩, 호두, 복숭아, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 조개류(굴, 홍합) 혼입가능','총내용량60g당 당류6g'),
        'L006':(None,None,None),
        'L007':('밀, 우유, 대두, 땅콩, 조개류(굴) 함유','달걀, 호두, 복숭아, 토마토, 돼지고기, 쇠고기, 닭고기, 오징어, 새우, 게, 고등어, 조개류(홍합 포함) 혼입가능','100g당 당류4.9g')}
    for row in labels:
        quote,may,sugarquote=label_quotes[row['id']]
        path=ROOT/row['image_path'];notes=[]
        if row['id']=='L004':notes.append('No formal ingredient/allergen declaration; nuts pictures and marketing composition percentage not scored as an allergen declaration. Marketing sugar claim is distinct from literal nutrition-table sugar.')
        if row['id']=='L006':notes.append('Marketing 당1g (1스푼42g당), not a literal 당류 nutrition field. UNKNOWN means no supported target label, not that the physical sugar claim is false. WPI is not converted into a milk declaration.')
        if row['id']=='L003':notes.append('Tiny blueprint text visually rechecked; target wheat/peanut precaution legible on the source. Do not copy model UNKNOWN into the reference.')
        views={'full':{'image_path':row['image_path'],'image_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                       'allergens':row['visible_reference']['profile_allergens'],'allergen_quote':quote,'precaution_quote':may,
                       'sugar':row['visible_reference']['sugar'],'sugar_quote':sugarquote,'notes':notes}}
        if row['split']=='evaluation':
            p=ROOT/'data/derived/label_eval_v3'/f"{row['id']}_top40.png"
            partial_sugar=copy.deepcopy(views['full']['sugar']) if row['id']=='L007' else {'value_g':None,'basis_amount':None,'basis_unit':None,'basis_text':None}
            views['partial']={'image_path':p.relative_to(ROOT).as_posix(),'image_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
                              'allergens':copy.deepcopy(UNKNOWN),'allergen_quote':None,'precaution_quote':None,'sugar':partial_sugar,
                              'sugar_quote':'100g당 당류4.9g' if row['id']=='L007' else None,
                              'notes':['Uniform top40% lossless crop, fixed before inference. L007 retains sugar row/basis but excludes allergen stripe. Other partial inputs lack the target nutrition sugar field.']}
        rows.append({'id':row['id'],'name':row['name'],'split':row['split'],'cohort':'manufacturer_label','views':views})
    result={'version':'assistant_reference_review_v3','at':datetime.now(timezone.utc).isoformat(),
            'reviewer_type':'assistant_visual_rereview','same_assistant_as_developer':True,'independent_human_gold':False,
            'prior_development_outputs_seen':True,'new_benchmark_outputs_seen':False,'human_review_status':'pending',
            'reviewed_products':len(rows),'reviewed_image_scopes':sum(len(r['views']) for r in rows),
            'policy':['Only image-visible target label facts; no product-name/material-picture inference.',
                      'CONTAINS and MAY_CONTAIN distinct; unobserved/uncertain not absence.',
                      'Sugar target is literal 당류 field with g and basis; marketing numeric claims tracked as scope limitations.',
                      'Full-label absence never certified; all unknown references are evidence uncertainty, not physical absence.'],
            'rows':rows}
    target=ROOT/'data/annotations/assistant_reference_review_v3.json'
    if target.exists():raise FileExistsError('Review version already exists; create a new version to change it.')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    with target.with_suffix('.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['id','view','image_path','milk','peanut','wheat','sugar_g','sugar_basis','assistant_notes','human_reviewer','human_corrections'])
        for row in rows:
            for view,ref in row['views'].items():writer.writerow([row['id'],view,ref['image_path'],*[ref['allergens'][a] for a in TARGETS],ref['sugar']['value_g'],ref['sugar']['basis_text'],' | '.join(ref['notes']),'',''])
    print(json.dumps({k:result[k] for k in ['version','reviewed_products','reviewed_image_scopes','independent_human_gold']},ensure_ascii=False))


if __name__=='__main__':main()
