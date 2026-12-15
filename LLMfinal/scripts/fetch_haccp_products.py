"""Download a small public product response into private review staging only."""
from pathlib import Path
import argparse,json,sys
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.haccp_client import fetch_products,HaccpError
from eyes.haccp_import import stage_response
from eyes.credentials import CredentialError


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--query',required=True);parser.add_argument('--rows',type=int,default=5);args=parser.parse_args()
    try:payload=fetch_products(args.query,args.rows);staged=stage_response(payload)
    except (HaccpError,CredentialError,ValueError) as error:
        print(str(error));return 1
    folder=ROOT/'.local/catalog/haccp_probes'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');folder.mkdir(parents=True,exist_ok=True)
    (folder/'response.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'staged.json').write_text(json.dumps(staged,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'saved':str(folder.relative_to(ROOT)),'query':args.query,'records':len(staged),'activated':False,'products':[{'name':x['name'],'quantity':x['quantity'],'missing_fields':x['missing_fields']} for x in staged]},ensure_ascii=False));return 0


if __name__=='__main__':sys.exit(main())
