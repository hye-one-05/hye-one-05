"""Collect bounded, resumable public snack/drink metadata. No AI or image calls."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,sys,time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.haccp_client import fetch_catalog_page,HaccpError
from eyes.haccp_import import stage_response
from eyes.credentials import CredentialError

KINDS=['과자','초콜릿','캔디','음료','가공유','우유','발효유','두유','액상차','과채','주스','쥬스','커피']

def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--max-requests',type=int,default=120);parser.add_argument('--max-records',type=int,default=10000);args=parser.parse_args()
    if not 1<=args.max_requests<=150 or not 1<=args.max_records<=15000:parser.error('Bound collection to 150 requests / 15000 records.')
    folder=ROOT/'.local/catalog/expansion';prior=0
    if (folder/'collection.json').exists():
        previous=json.loads((folder/'collection.json').read_text(encoding='utf-8'))
        prior=previous.get('requests_prior_runs',0)+previous['requests_this_run']
        save(folder/'runs'/f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json",previous)
    manifest={'started_at':datetime.now(timezone.utc).isoformat(),'queries':[],'requests_prior_runs':prior,'requests_this_run':0,'cached_pages':0,'records':0,'bytes':0,'images_downloaded':0,'ai_calls':0,'complete':False,'stop_reason':None}
    def checkpoint():save(folder/'collection.json',manifest)
    try:
        for kind in KINDS:
            query={'kind':kind,'pages':[],'complete':False};manifest['queries'].append(query);page=1;seen=set()
            while True:
                path=folder/'pages'/f'{kind}_{page:03d}.json'
                if path.exists():
                    envelope=json.loads(path.read_text(encoding='utf-8'));payload=envelope['payload'];manifest['cached_pages']+=1
                else:
                    for attempt in range(3):
                        if manifest['requests_this_run']>=args.max_requests:raise RuntimeError('request_limit')
                        manifest['requests_this_run']+=1;checkpoint()
                        try:payload=fetch_catalog_page(product_kind=kind,page=page,rows=100);break
                        except HaccpError as error:
                            # Quota/auth failures are not retried. Resume retains already fetched pages.
                            if attempt==2 or any(code in str(error) for code in ['429','401','403']):raise
                            time.sleep(1)
                    envelope={'retrieved_at':datetime.now(timezone.utc).isoformat(),'query_kind':kind,'page':page,'payload':payload}
                    stage_response(payload)  # Reject provider errors before persisting as a reusable page.
                    save(path,envelope);time.sleep(.2)
                rows=stage_response(payload);body=payload.get('response',payload)['body'];total=int(body.get('totalCount',0))
                digest=hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                if digest in seen:raise RuntimeError('repeated_page')
                seen.add(digest);manifest['records']+=len(rows);manifest['bytes']+=path.stat().st_size
                query['total_reported']=total;query['pages'].append({'page':page,'records':len(rows),'sha256':digest,'file':path.relative_to(ROOT).as_posix()})
                checkpoint();print(json.dumps({'kind':kind,'page':page,'rows':len(rows),'total':total,'requests':manifest['requests_this_run']},ensure_ascii=False),flush=True)
                if manifest['records']>args.max_records:raise RuntimeError('record_limit')
                if manifest['bytes']>60_000_000:raise RuntimeError('byte_limit')
                if not rows or page*100>=total:query['complete']=True;break
                page+=1
        manifest['complete']=True
    except (HaccpError,CredentialError,ValueError,RuntimeError) as error:
        manifest['stop_reason']=str(error);print(json.dumps({'stopped':str(error)},ensure_ascii=False),flush=True)
    finally:manifest['finished_at']=datetime.now(timezone.utc).isoformat();checkpoint()
    return 0 if manifest['complete'] else 1

if __name__=='__main__':sys.exit(main())
