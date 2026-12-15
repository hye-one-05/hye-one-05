"""Stage a saved HACCP JSON, or install explicitly reviewed Product records."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.haccp_import import stage_response
from eyes.product_db import Product,load_products,SEED_PATH


def main():
    parser=argparse.ArgumentParser();parser.add_argument('input',type=Path);parser.add_argument('--format',choices=['haccp','reviewed'],default='haccp');args=parser.parse_args()
    if args.input.stat().st_size>4_000_000:raise ValueError('입력은 4MB 이하로 나누어 주세요.')
    payload=json.loads(args.input.read_text(encoding='utf-8-sig'))
    directory=ROOT/'.local/catalog';directory.mkdir(parents=True,exist_ok=True)
    if args.format=='haccp':
        rows=stage_response(payload);target=directory/'staged_haccp.json'
    else:
        rows=[Product.model_validate(x) for x in payload]
        if any(not x.reviewed for x in rows):raise ValueError('검토 완료한 제품만 활성 DB에 넣을 수 있습니다.')
        all_products=load_products();seed_ids={x['id'] for path in [SEED_PATH,SEED_PATH.with_name('haccp_verified.json')] if path.exists() for x in json.loads(path.read_text(encoding='utf-8'))}
        if any(x.id in seed_ids for x in rows):raise ValueError('기본 제조사 자료를 덮어쓰지 않습니다. 별도 제품/버전 ID를 사용해 주세요.')
        if len({x.id for x in rows})!=len(rows):raise ValueError('중복 제품 ID가 있습니다.')
        existing={x.id:x for x in all_products if x.id not in seed_ids};existing.update({x.id:x for x in rows})
        rows=[x.model_dump(mode='json') for x in existing.values()];target=directory/'reviewed.json'
    temp=target.with_suffix('.tmp');temp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(target)
    print(json.dumps({'saved':str(target.relative_to(ROOT)),'records':len(rows),'activated':args.format=='reviewed'},ensure_ascii=False))


if __name__=='__main__':main()
