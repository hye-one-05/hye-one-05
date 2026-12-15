"""Install only real, matching generation responses into the app cache."""
import hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.config import MODEL
from eyes.imaging import prepare_image
from eyes.schemas import ProductObservation
from eyes.observation_parsing import parse_observation
from eyes.ocr import OCR_VERSION
from eyes.budget import summary

def main():
    latest=json.loads((ROOT/'experiments/reliability_v6/latest.json').read_text(encoding='utf-8'));source=ROOT/latest['directory']
    refs={r['id']:r for r in json.loads((ROOT/'data/annotations/assistant_reference_adjudication_v4.json').read_text(encoding='utf-8'))['rows']}
    prompt=(ROOT/'prompts/extract_product_v2.txt').read_text(encoding='utf-8');schema=ProductObservation.model_json_schema()
    fingerprint=json.dumps({'model':MODEL,'prompt':prompt,'schema':schema,'ocr':OCR_VERSION},sort_keys=True).encode()
    ph=hashlib.sha256(prompt.encode()).hexdigest();sh=hashlib.sha256(json.dumps(schema,sort_keys=True).encode()).hexdigest()
    dest=ROOT/'.local/cache/extractions';dest.mkdir(parents=True,exist_ok=True);before=summary();records=[]
    with patch('eyes.pipeline.generate_observation',side_effect=AssertionError('Cache install cannot generate')):
        for p in sorted((source/'responses').glob('*.json')):
            key=p.stem;pid,view=key.split('_');ref=refs[pid]['views'][view];original=(ROOT/ref['image_path']).read_bytes()
            assert hashlib.sha256(original).hexdigest()==ref['image_sha256'];data,meta=prepare_image(original)
            fact=json.loads(p.read_text(encoding='utf-8'))
            assert fact['image_meta']['sha256']==meta['sha256'] and fact['prompt_sha256']==ph and fact['schema_sha256']==sh and fact['model']==MODEL
            assert fact['ocr']['engine']==OCR_VERSION
            text=''.join(x.get('text','') for x in fact['raw_response']['candidates'][0]['content']['parts'] if not x.get('thought'))
            parsed,notes=parse_observation(text);assert parsed==fact['observation']
            if key=='L007_partial':assert any(x['allergen']=='땅콩' for x in fact['verified']['allergens']),'Pending OCR fix not verified'
            cache_key=hashlib.sha256(data+fingerprint).hexdigest();path=dest/(cache_key+'.json')
            fact['cache_provenance']={'source_artifact':p.relative_to(ROOT).as_posix(),'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'real_generation_response_reused':True}
            path.write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
            cached=pipeline.extract_image(original);assert cached['cache_hit'];assert cached['observation']==fact['observation']
            records.append({'key':key,'cache_key':cache_key,'source_artifact':p.relative_to(ROOT).as_posix(),'verified':True})
    assert len(records)==8 and summary()['generation_attempts']==before['generation_attempts']
    (ROOT/'experiments/reliability_v6/cache_install.json').write_text(json.dumps({'scope':'matching real image/model/prompt/schema/OCR responses installed; no fabricated cache or new generation','records':records,'new_generation_calls':0},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'installed':len(records),'new_generation_calls':0}))

if __name__=='__main__':main()
