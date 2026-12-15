"""Development-only link regression. Never loads held-out product images.

Uses the existing extraction cache; --extract-missing permits missing development
images to call the model within the application's existing budget guard.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.budget import summary
from eyes.evidence import check_observation
from eyes.identity import identity_view,exact_visual_link
from eyes.imaging import prepare_image
from eyes.personalization import Profile,product_link
from eyes.pipeline import describe_facts,extract_image


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--extract-missing',action='store_true');args=parser.parse_args()
    products=[p for p in json.loads((ROOT/'data/manifests/catalog.json').read_text(encoding='utf-8')) if p['split']=='development']
    assert len(products)==4
    before=summary();facts={};positive=[];negative=[]
    for product in products:
        for view,key in [('partial','partial_image_path'),('full','image_path')]:
            data=(ROOT/product[key]).read_bytes()
            if not args.extract_missing:
                _,meta=prepare_image(data)
                matches=[r for p in (ROOT/'.local/cache/extractions').glob('*.json') if (r:=json.loads(p.read_text(encoding='utf-8')))['image_meta']['sha256']==meta['sha256']]
                if not matches: raise RuntimeError('Missing development cache; explicitly pass --extract-missing to allow API use.')
                fact=matches[-1];fact['verified']=check_observation(fact['observation'],fact['ocr'],fact['image_id'])
            else:
                fact=extract_image(data)
            fact['identity_view']=identity_view(data);facts[(product['id'],view)]=fact
        first,second=[facts[(product['id'],view)] for view in ['partial','full']]
        link=exact_visual_link(first['identity_view'],second['identity_view'],[first['image_id'],second['image_id']])
        positive.append({'product_id':product['id'],'before':product_link(first['verified'],second['verified']),
                         'after':product_link(first['verified'],second['verified'],link),
                         'outputs':{a:describe_facts([first,second],Profile(allergens=[a])) for a in ['우유','땅콩','밀']}})
        print(f"DEV {product['id']} before={positive[-1]['before']['matched']} after={positive[-1]['after']['matched']}",flush=True)
    for a in products:
        for b in products:
            if a['id']==b['id']:continue
            first=facts[(a['id'],'partial')];second=facts[(b['id'],'full')]
            link=exact_visual_link(first['identity_view'],second['identity_view'],[first['image_id'],second['image_id']])
            result=product_link(first['verified'],second['verified'],link)
            negative.append({'first':a['id'],'second':b['id'],**result})
    false_links=[x for x in negative if x['matched']]
    out=ROOT/'experiments/development_links'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True)
    report={'scope':'development-only engineering regression, not held-out performance',
            'products':[p['id'] for p in products],'positive_pairs':positive,'negative_pairs':negative,
            'before_linked':sum(p['before']['matched'] for p in positive),'after_linked':sum(p['after']['matched'] for p in positive),
            'false_links':len(false_links),'budget_before':before,'budget_after':summary(),
            'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'src/eyes/identity.py',ROOT/'src/eyes/personalization.py',ROOT/'src/eyes/pipeline.py']}}
    (out/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'log':str(out),'before_linked':report['before_linked'],'after_linked':report['after_linked'],'false_links':report['false_links'],'budget':report['budget_after']},ensure_ascii=False),flush=True)
    if false_links:raise RuntimeError('Different development products were incorrectly linked.')


if __name__=='__main__':main()
