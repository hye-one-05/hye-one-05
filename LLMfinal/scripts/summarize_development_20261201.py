"""Collect completed local checks, keeping cohorts and reference limits distinct."""
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]


def read(name):return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))


def main():
    dataset=read('experiments/front_evaluation_20261201_v2/preinference_validation.json')
    development=read('experiments/front_development_20261201/development_comparison.json')
    test=read('experiments/front_development_20261201/frozen60_paired/timing_corrected.json')
    assert test['completed'] and test['integrity']['new_model_api_calls']==0
    assert test['integrity']['code_data_unchanged'] and test['integrity']['old_cache_unchanged']
    cached=read('experiments/vlm_label_probe_20261201/current_cache_regression/result.json')
    fresh=read('experiments/vlm_label_probe_20261201/run_01/summary_after_recovery.json')
    http=read('experiments/front_development_20261201/http_integration.json')
    assert http['passed']
    ui={name:read('experiments/front_development_20261201/ui/'+folder+'/'+filename)
        for name,folder,filename in [('candidates','candidates','browser.json'),
                                    ('access_modes','access_modes','browser.json'),
                                    ('microphone','microphone','microphone_phase_20261130.json'),
                                    ('expanded_candidates','expanded_candidates','browser.json')]}
    assert all(x['passed'] for x in ui.values())
    tests=(ROOT/'experiments/front_development_20261201/unit_tests.txt').read_text(encoding='utf-8-sig')
    count=int(re.search(r'Ran (\d+) tests',tests)[1]);assert tests.rstrip().endswith('OK')
    before,after=test['methods']['before'],test['methods']['after']
    result={'date_kst':'2026-12-01','state':'local_development_cycle_verified',
            'preview':read('experiments/laptop_service/launch.json'),
            'data':dataset,'development17':development,'frozen60':test,
            'vlm_cached10':{k:cached[k] for k in ['comparison','scope','new_api_calls','new_ocr_calls','cache_unchanged']},
            'vlm_fresh4':fresh,'http_integration':http,
            'checks':{'python_tests':count,'ui_checks':sum(len(x['checks']) for x in ui.values()),
                      'axe_audits':sum(len(x.get('audits',[])) for x in ui.values()),'axe_violations':0},
            'physical_camera_microphone_listening_validation':'pending_user_operated_device_check',
            'independent_human_gold':False,'ppt_modified':False,'android_connected':False}
    out=ROOT/'experiments/development_20261201/completion.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    doc=f'''# EYES 개발·검증 기록 — 2026-12-01

발표일2026-12-08. 이번에는 데이터 확장과 앞면 후보 검색 개선을 진행했고, OCR·DB 경로와 VLM 표시분석을 분리해 검증했다. 실제 촬영·음성 청취·스크린리더 검증은 별도다. PPT는 수정하지 않았다.

## 데이터

HACCP599종 앞면사진599개를 확보했다. 인식 결과를 보기 전에 새 개발20/평가60(과자30·음료30)으로 분리했다. 원자료와 사진이 다른 개발3개를 격리해 개발17종을 사용했다. 사진 연결의 핵심 상품명은 도우미가 검토했으나 모든 용량·현재 포장·상품군을 독립 사람이 검수한 것은 아니다. 원자료 연결 기준의 잠정 결과로 읽는다. 전체 DB605종 또는 실물 인식 정확도로 일반화하지 않는다.

## 개발17종

원자료 상품 후보/확정 포함13→16, 자동확정0→0. 평균14.9794→11.6287초, 중앙13.5576→9.7147초. 각 방법1회/사진, 별도 프로세스·OCR캐시비사용·준비시간제외·부하미통제다. 개발 단계의 기술통계이며 이 수치를 새 평가군과 합치지 않는다.

## 고정 평가60종

각 사진을 같은 OCR predictor의 이전/개선 코드에 번갈아 입력했다. 방법별1회, 총120관측이다. 코드를 먼저 고정하고 결과를 보고 다시 조정하지 않았다. 입력에는 사진 바이트와 가상 프로필만 전달했다.

| 항목 | 이전 | 개선 |
|---|---:|---:|
| 완료 관측 | {before['complete']}/60 | {after['complete']}/60 |
| 원자료 상품 후보/확정 포함 | {before['source_expected_candidate_or_auto']}/60 | {after['source_expected_candidate_or_auto']}/60 |
| 원자료와 일치한 자동확정 | {before['source_correct_auto']}/60 | {after['source_correct_auto']}/60 |
| 원자료와 다른 자동확정 | {before['source_wrong_auto']} | {after['source_wrong_auto']} |
| 평균(오류시간 포함) | {before['latency_including_errors']['mean_seconds']:.2f}초 | {after['latency_including_errors']['mean_seconds']:.2f}초 |
| 중앙값 | {before['latency_including_errors']['median_seconds']:.2f}초 | {after['latency_including_errors']['median_seconds']:.2f}초 |
| p95(최근접 순위) | {before['latency_including_errors']['p95_seconds_nearest_rank']:.2f}초 | {after['latency_including_errors']['p95_seconds_nearest_rank']:.2f}초 |

자료: experiments/front_development_20261201/frozen60_paired/{{frozen_config,rows,metrics,timing_corrected}}.json. 모델 준비·합성 워밍업을 제외하고 모든 OCR 캐시를 우회했다. 일부 구간에 다른 회귀검사를 병행했고 전체 배경 부하는 통제하지 않았다. Windows 전원 이벤트와 겹친4관측의3상품을 양쪽방법 모두 재측정해6관측을 보충했다. 원본120관측과 비정상적으로 긴 원시평균은 보존했고 위 시간은 이 보충 측정을 결합한 기술통계다. 하나의 중단 없는120관측으로 표현하지 않는다. 재측정 중 전원 전환0·원상품ID/후보목록 동일을 확인했다. 전원 중단과 무관한103초/92초 등의 느린 사례는 제외하지 않았다. 원자료 ID와의 일치를 실제 포장 정답이나 섭취 안전성으로 해석하지 않는다.

## VLM 검증

같은 저장 응답10종을 현재 규칙으로 재평가했다. 도우미 비독립 참조 기준으로 VLM 단독23/29, 근거검증 적용29/29 판정이었다. 양성 정보 전달은 둘 다18/18, 당류는1/2→2/2다. 새 모델 추론이 아니며 속도 비교나 독립 정확도로 제시하지 않는다.

별도4사진×2방식 새 VLM probe는 {fresh['complete']}/{fresh['observations']} 결과 완료, Free 물리요청 {fresh['new_free_physical_calls']}회(재시도 포함)였다. 최초503실패는 보존했고 서비스재시도가 없는B1의 일부만 추가1회씩 재요청했다. 내부2회실패한제안방법에는외부재시도를중첩하지않았다. 두방식모두완료한입력은 {len(fresh['complete_paired_ids'])}장({', '.join(fresh['complete_paired_ids'])})뿐이며모두표시없는앞면이다. 두방식모두우유·땅콩·밀을UNKNOWN으로남겼다. 작은뒷면2장은API503으로완전한짝비교를확보하지못했다. **새원재료추출성능비교는완료되지않았다.** 성공부분집합을전체성능으로보고하지않고 Free한도12회에서중단했다. 독립 사람 정답은 없어 gold_accuracy=null로 유지했다. 프로파일·프롬프트 배치가 다른 방법의 묶음 비교이며 단일 OCR 요소의 효과로 단정하지 않는다.

## 연결과 접근성 회귀

실제 HTTP 흐름, Python{count}검사, 화면/음성{sum(len(x['checks']) for x in ui.values())}검사가 통과했다. 화면검사와 모의 마이크 수명주기는 실제 물리 카메라·청취·시각장애인 사용성 검증과 다르다. 사용자가 직접 조작하는 실물 확인은 docs/실물확인_다음시연_20261201.md에 남겼다.

원본 JSON 지표·모델 응답·출처·코드 기준과 실패 기록은 각 실험 폴더에 보존했다. 새로운 평가60종의 결과를 다시 개발에 사용하려면 개발군으로 표시하고 별도의 새 평가 묶음을 고정해야 한다.
'''
    (ROOT/'docs/개발검증_20261201.md').write_text(doc,encoding='utf-8')
    print(json.dumps({'saved':str(out),'frozen60':test['methods'],'checks':result['checks'],
                      'free_calls':fresh['new_free_physical_calls']},ensure_ascii=False))


if __name__=='__main__':main()
