"""Four predeclared development images, never benchmark/reference input."""
from datetime import datetime,timezone
import hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.pipeline import extract_image
from eyes.personalization import Profile,describe
from eyes.budget import summary
from eyes.gemini import GeminiError
from eyes.observation_parsing import parse_observation


def main():
    folder=ROOT/'experiments/ingredient_v5/development'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');folder.mkdir(parents=True)
    protocol=json.loads((folder.parent/'protocol.json').read_text(encoding='utf-8'));results=[];retry_count=0
    frozen=[*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'prompts/extract_product_v2.txt',Path(__file__)]
    (folder/'source_hashes.json').write_text(json.dumps({p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen},indent=2),encoding='utf-8')
    for p in frozen:
        target=folder/'source_snapshot'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    for row in protocol['cases']:
        data=(ROOT/row['path']).read_bytes();assert hashlib.sha256(data).hexdigest()==row['image_sha256']
        try:
            try:fact=extract_image(data)
            except GeminiError as error:
                if error.status_code not in {None,503} or retry_count>=2:raise
                retry_count+=1;time.sleep(2);fact=extract_image(data)
            (folder/(row['id']+'_extraction.json')).write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
            raw=''.join(p.get('text','') for p in fact['raw_response']['candidates'][0]['content']['parts'] if not p.get('thought'))
            parsed,notes=parse_observation(raw)
            assert parsed==fact['observation'],'Cached development response must validate under current parser'
            decisions={a:describe([fact['verified']],Profile(allergens=[a]))['allergen_results'][0]['decision'] for a in row['expected']}
            result={'id':row['id'],'actual':decisions,'expected':row['expected'],'matches':decisions==row['expected'],
                    'cache_hit':fact['cache_hit'],'parsing_notes':notes,'latency':fact.get('request_latency_seconds',fact['latency_seconds'])}
        except Exception as error:result={'id':row['id'],'error_type':type(error).__name__,'http_status':getattr(error,'status_code',None),'matches':False}
        results.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
        (folder/'checks.json').write_text(json.dumps({'scope':'development crops and explicit synthetic control; not real-camera accuracy','results':results,'budget':summary()},ensure_ascii=False,indent=2),encoding='utf-8')
    print('DEVELOPMENT_LOG',folder,flush=True)


if __name__=='__main__':main()
