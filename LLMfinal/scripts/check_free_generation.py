"""One developer-image Free-tier check, no paid mode or resampling."""
from datetime import datetime,timezone
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes import pipeline
from eyes.config import api_mode
from eyes.budget import summary
from eyes.personalization import Profile,describe

def main():
    assert api_mode()=='free','User-confirmed Free project required'
    run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out=ROOT/'experiments/free_mode'/run;out.mkdir(parents=True)
    pipeline.LOCAL=ROOT/'.local/free_mode_validation'/run
    before=summary();result={'scope':'one fresh development-image generation with user-confirmed Free project; not a new benchmark','api_mode':'free','paid_fallback':False,'budget_before':before}
    try:
        fact=pipeline.extract_image((ROOT/'data/derived/ingredient_v5_development/D01.png').read_bytes())
        (out/'extraction.json').write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
        output=describe([fact['verified']],Profile(allergens=['우유','땅콩']))
        result.update(status='complete',cache_hit=fact['cache_hit'],allergen_results=output['allergen_results'],provider_attempts=fact.get('provider_attempts'))
    except Exception as error:result.update(status='error',error_type=type(error).__name__,http_status=getattr(error,'status_code',None),message=str(error)[:500],provider_attempts=getattr(error,'attempts',[]))
    after=summary();assert after['estimated_krw']==before['estimated_krw'] and after['reserved_krw']==before['reserved_krw']
    result['budget_after']=after
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
