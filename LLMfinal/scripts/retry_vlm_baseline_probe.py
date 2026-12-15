"""One supplemental retry of eligible B1 503s within the original 12-call cap.

Do not retry proposed-method failures: those already used the service's retry.
Original failures are retained. No quality metric selects the recovery cases.
"""
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes import baselines
from eyes.personalization import Profile
from eyes.budget import summary
from verify_current_service import FreeGate


def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    root=ROOT/'experiments/vlm_label_probe_20261201';run=root/'run_01'
    original=read(run/'predictions.json');initial=read(run/'summary.json');protocol=read(root/'protocol.json')
    remaining=12-initial['new_free_physical_calls'];assert 0<remaining<=3
    successful_partners={r['id'] for r in original if r['method']=='VLM_OCR_EVIDENCE_NO_DB' and r['status']=='complete'}
    selected=sorted([r['id'] for r in original if r['method']=='VLM_ONLY_B1' and r['status']=='error'
                     and r.get('http_status')==503 and r['id'] in successful_partners])[:remaining]
    out=root/'recovery_01';out.mkdir(exist_ok=False)
    save(out/'protocol.json',{'ids':selected,'max_additional_physical_calls':remaining,
         'total_probe_physical_call_cap':12,'selection':'Baseline 503 only, completed counterpart, case-ID order; no content/quality criterion.',
         'proposed_service_retry_not_nested':True,'network_timeout_seconds':45})
    gate=FreeGate(remaining);before=summary()['generation_attempts'];rows=[]
    def bounded(*args,**kwargs):
        kwargs.setdefault('timeout',45)
        return gate.call(*args,**kwargs)
    with patch('eyes.baselines.request_json',side_effect=bounded):
        for index,sid in enumerate(selected):
            if index:time.sleep(5)
            case=next(c for c in protocol['cases'] if c['id']==sid);start=time.perf_counter();calls=gate.attempts
            try:
                fact=baselines.run_baseline((ROOT/case['path']).read_bytes(),'B1',Profile(**protocol['profile']),max_output_tokens=4096,allow_generation=True)
                row={'status':'complete','output':fact['output'],'cache_hit':fact['cache_hit'],
                     'model':fact['model'],'model_version':fact.get('model_version'),
                     'prompt_sha256':fact.get('prompt_sha256'),'raw_response':fact.get('raw_response'),'usage':fact.get('usage')}
            except Exception as error:
                row={'status':'error','error_type':type(error).__name__,'http_status':getattr(error,'status_code',None),
                     'safe_provider_message':str(error)[:400] if getattr(error,'status_code',None) else None}
            row.update(id=sid,method='VLM_ONLY_B1',wall_seconds=round(time.perf_counter()-start,4),physical_calls=gate.attempts-calls)
            rows.append(row);save(out/'predictions.json',rows)
            print(json.dumps({k:row[k] for k in ['id','status','physical_calls']},ensure_ascii=False),flush=True)
    latest={(r['id'],r['method']):r for r in original}
    for r in rows:latest[(r['id'],r['method'])]=r
    combined=list(latest.values());save(run/'predictions_after_recovery.json',combined)
    result={**initial,'complete':sum(r['status']=='complete' for r in combined),
            'new_free_physical_calls':initial['new_free_physical_calls']+gate.attempts,
            'budget_generation_delta':initial['budget_generation_delta']+summary()['generation_attempts']-before,
            'original_physical_calls':initial['new_free_physical_calls'],'supplementary_physical_calls':gate.attempts,
            'original_failures_preserved':True,'recovery_source':'experiments/vlm_label_probe_20261201/recovery_01',
            'complete_paired_ids':[c['id'] for c in protocol['cases'] if all(latest[(c['id'],m)]['status']=='complete' for m in protocol['methods'])],
            'quota_stopped':initial['quota_stopped'] or gate.quota_stopped,
            'availability_failure_scope':'503 failures and incomplete pairs remain part of the report. No comparison on a silently selected successful subset.'}
    assert result['new_free_physical_calls']<=12
    save(run/'summary_after_recovery.json',result);print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
