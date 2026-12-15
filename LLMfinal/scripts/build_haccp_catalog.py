"""Offline review rules for a bounded metadata collection; explicit --activate."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.haccp_import import stage_response
from eyes.haccp_catalog import build_catalog
from eyes.product_db import Product

def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--activate',action='store_true');args=parser.parse_args()
    folder=ROOT/'.local/catalog/expansion';collection=json.loads((folder/'collection.json').read_text(encoding='utf-8'))
    if args.activate and not collection['complete']:raise ValueError('수집이 중단된 상태입니다. 재개해 완료한 뒤 활성화해 주세요. 후보 검사는 --activate 없이 가능합니다.')
    rows=[];raw_by_hash={}
    for query in collection['queries']:
        for page in query['pages']:
            envelope=json.loads((ROOT/page['file']).read_text(encoding='utf-8'));payload=envelope['payload']
            digest=hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            if digest!=page['sha256']:raise ValueError('Collection page hash mismatch')
            staged=stage_response(payload);raws=payload.get('response',payload)['body']['items'] or []
            if isinstance(raws,dict):raws=raws.get('item',[])
            if isinstance(raws,dict):raws=[raws]
            for row,raw in zip(staged,raws):
                row['retrieved_at']=envelope['retrieved_at'];rows.append(row)
                raw_by_hash[row['raw_record_sha256']]={'retrieved_at':row['retrieved_at'],'record':raw.get('item',raw)}
    target=ROOT/'data/products/haccp_verified.json'
    existing=[Product.model_validate(x) for x in json.loads(target.read_text(encoding='utf-8'))] if target.exists() else []
    products,audit=build_catalog(rows,existing)
    audit.update(created_at=datetime.now(timezone.utc).isoformat(),collection_complete=collection['complete'],
        haccp_requests=collection['requests_prior_runs']+collection['requests_this_run'],probe_requests=6,ai_calls=0,images_downloaded=0,
        queries=[{'kind':x['kind'],'total_reported':x['total_reported'],'pages':len(x['pages']),'complete':x['complete']} for x in collection['queries']],
        activated=args.activate,raw_collection_private=True,review='automatic conservative eligibility; not independent human/current-package verification')
    write(ROOT/'experiments/haccp_expansion/audit.json',audit)
    write(folder/'eligible_catalog.json',products)
    if args.activate:
        write(target,products)
        selected={p['source']['sha256'] for p in products}
        write(ROOT/'data/products/haccp_source_records.json',{key:raw_by_hash[key] for key in sorted(selected) if key in raw_by_hash})
        from eyes.product_db import normalized
        eligible={p['source']['sha256']:p['id'] for p in products}
        identities={}
        for row in rows:
            key=row['raw_record_sha256']
            identities[key]={'name':row['name'],'normalized_name':normalized(row['name']),'quantity':row['quantity'],
                'eligible_ids':[eligible[key]] if key in eligible else []}
        write(ROOT/'data/products/haccp_identity_index.json',list(identities.values()))
        audit['catalog_sha256']=hashlib.sha256(target.read_bytes()).hexdigest();write(ROOT/'experiments/haccp_expansion/audit.json',audit)
    print(json.dumps({k:v for k,v in audit.items() if k!='records'},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
