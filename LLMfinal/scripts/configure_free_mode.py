"""Bind an explicit user-confirmed Free project to the current encrypted key."""
import argparse,hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.config import MODEL,FREE_DAILY_CALL_LIMIT,api_mode
from eyes.credentials import load_gemini_api_key

def main():
    parser=argparse.ArgumentParser(description='Run only after confirming Free for this key in Google AI Studio.')
    parser.add_argument('--confirm-free',action='store_true',required=True);parser.parse_args()
    policy={'api_mode':'free','free_tier_confirmed_by_user':True,'confirmation_source':'Explicit --confirm-free from user after checking Google AI Studio',
            'confirmed_at':datetime.now(timezone.utc).isoformat(),'model':MODEL,'credential_sha256':hashlib.sha256(load_gemini_api_key().encode()).hexdigest(),
            'paid_fallback':False,'app_daily_call_limit_utc':FREE_DAILY_CALL_LIMIT}
    target=ROOT/'.local/runtime_policy.json';target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(policy,ensure_ascii=False,indent=2),encoding='utf-8');print('API mode:',api_mode(),'; paid fallback disabled')

if __name__=='__main__':main()
