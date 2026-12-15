"""Save the final evidence and project memory only after every check passes."""
import hashlib,json,sys,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from eyes.runtime import build_fingerprint
from eyes.budget import summary as budget_summary
from validate_performance import distribution,cache_hashes
from verify_current_service import dump,digest


def read(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))


def main():
    base=Path('experiments/front_speed_v3');final=base/'comparison_20261128_v3'
    qa=Path(sys.argv[1]);assert (ROOT/qa).resolve().is_relative_to((ROOT/'experiments/performance_20261128').resolve())
    before=read(base/'comparison_20261128_v1/before/front_results.json')
    after=read(final/'after/front_results.json');metrics=read(final/'after/metrics.json')
    frozen=read(final/'after/frozen_config.json');shared=read(final/'shared_engine_timing/metrics.json')
    regression=read(qa/'regressions.json');http=read(qa/'http_metrics.json');ui=read(qa/'entry_admin/checks.json')
    assert regression['all_passed'] and http['passed'] and http['new_api_attempts']==0
    assert shared['brightness_retest']['matched_id']==shared['brightness_retest']['expected_id']
    assert read(final/'shared_engine_timing/power_check.json')['standby_event_count']==0
    assert all(digest(ROOT/name)==sha for name,sha in frozen['source_hashes'].items())
    original_cache=read('experiments/performance_20261128/20261127T150616846210Z/cache_manifest_before.json')
    assert cache_hashes()==original_cache and budget_summary()['generation_attempts']==208
    launch=read('experiments/laptop_service/launch.json')
    health=json.loads(urllib.request.urlopen(launch['url']+'/api/health',timeout=10).read())
    assert health['build_id']==build_fingerprint() and health['api_mode']=='free' and not health['offline_demo']
    assert not any(any(r['model_state_after'].values()) for r in http['responses'] if r['case']=='unreadable_frame')
    key=lambda r:(r['split'],r['name'])
    old={key(r):r for r in before};paired=[(old[key(r)],r) for r in after if old[key(r)]['condition']=='empty_cache']
    timing={'n':len(paired),'before':distribution([x['seconds'] for x,y in paired]),'after':distribution([y['seconds'] for x,y in paired]),
            'scope':'Same 12 photos, no OCR caches in either method; initialization excluded, serial separate processes, uncontrolled background load.'}
    timing['median_reduction_fraction']=round(1-timing['after']['median_seconds']/timing['before']['median_seconds'],4)
    counts=lambda rows:{'positive_images':sum(not r['must_abstain'] for r in rows),
                        'correct_auto':sum(r['correct_auto'] for r in rows),
                        'correct_candidate_or_auto':sum(r['expected_in_candidates_or_auto'] for r in rows),
                        'wrong_auto':sum(r['wrong_auto'] for r in rows)}
    original=lambda rows:[r for r in rows if r['split'] in ['development','extra_source']]
    assert all(r['status']=='complete' and not r['wrong_auto'] for r in after)
    label=metrics['label_comparison']['methods']['EYES_DB']
    assert label['known_positive_recalled']==label['known_positive_total']==18
    assert label['known_sugar_recalled']==label['known_sugar_total']==2
    report={'date_kst':'2026-11-28','build_id':health['build_id'],'url':launch['url'],
      'changes':['Adaptive whole-package OCR before optional detail recovery; catalog loaded once per request.',
       'Perspective-corrected quantity crops with existing Korean/English recognizers, strict literal number/unit checks.',
       'Literal bilingual product words and faster fuzzy candidate search; unknown/generic identity remains pending.',
       'Constant frames request a retake before loading OCR.',
       'Validated same-image legacy quantity cache reuse; different photos, units and contradictory tiles rejected.'],
      'before':counts(before),'after':counts(after),
      'original12_before':counts(original(before)),'original12_after':counts(original(after)),
      'paired_uncached_latency':timing,
      'shared_engine_crosscheck_final':shared,
      'shared_engine_note':'Final build, same predictor objects, alternating order, per-case UTC and process CPU timestamps. The sleep-affected brightness observation is retained separately and repeated after the awake timing pass.',
      'sleep_affected_record':read(final/'after/long_duration_event.json'),
      'sleep_free_crosscheck_power':read(final/'shared_engine_timing/power_check.json'),
      'blank_first_call_before':read(base/'comparison_20261128_v1/before/blank_first_call.json'),
      'blank_first_call_after':metrics['blank_first_call'],
      'label_regression':{k:label[k] for k in ['known_positive_recalled','known_positive_total','known_sugar_recalled','known_sugar_total','decision_correct','decision_total','unsafe_wording_candidates']},
      'checks':{'python':next(r['tests'] for r in regression['results'] if r['name']=='python'),
        'speech':20,'request_recovery':8,'entry_admin_ui':len(ui['checks']),'axe_audits':len(ui['audits']),
        'axe_violations':sum(len(a['violations']) for a in ui['audits']),'page_errors':ui['page_errors'],
        'http_requests':http['requests'],'http_passed':http['passed']},
      'http_latency':http['latency'],
      'integrity':{'final_source_unchanged':True,'cache_files_unchanged':len(original_cache),'new_api_calls':0,'total_api_attempts':208,'paid_api_enabled':health['paid_api_enabled']},
      'preserved_intermediate_results':['experiments/front_speed_v3/comparison_20261128_v1','experiments/front_speed_v3/comparison_20261128_v2','experiments/performance_20261128/front_speed_v3_final'],
      'limits':['All 25 are development/regression cases; 8 added photos became debugging data after the first candidate omission. No independent human gold or held-out accuracy claim.',
       '23 positive photos include 3 transformed copies; two additional cases are synthetic quantity negatives. Original 12 auto-confirmations remain 1/12.',
       'Cached VLM responses and a nonblind AI reference were reused for 10 label photos, not fresh model inference.',
       'Physical camera, actual speech listening, screenreader and Android validation remain undone.',
       'Timing was measured on the current laptop without background-load control. Do not treat it as a production SLA.',
       'V3 brightness_085 recorded 2072.7209 wall seconds during user-confirmed lid closure/sleep, corroborated by Windows Modern Standby events. It is preserved without correction; see the separate timed retest. V2 also had a 47.2426-second outlier. No worst-case latency guarantee.',
       'A V1 candidate omission was recovered with selective detail OCR. The unnecessary lower-band pass was removed. An older coordinate unit-test fixture was changed from blank to visible text to exercise the geometry branch.'],
      'evidence':{'before':'experiments/front_speed_v3/comparison_20261128_v1/before/metrics.json',
        'after':(final/'after/metrics.json').as_posix(),'qa':qa.as_posix(),'paired_timing_controls':(final/'shared_engine_timing/metrics.json').as_posix()}}
    dump(final/'summary.json',report);dump(qa/'summary.json',report)
    dump(base/'latest.json',{'directory':final.as_posix(),'summary':(final/'summary.json').as_posix(),'qa':qa.as_posix(),'build_id':health['build_id'],'new_api_calls':0})
    section=f'''## 앞면 인식·새 사진 처리 개선 및 재검증 (2026-11-28)

최신 소스 build `{health['build_id']}`, 실행 주소 {launch['url']}/. `start.cmd`/`start-laptop.cmd`는 현재 소스의 서버를 재사용한다. 기존 서버를 종료하지 않았다. 근거는 `experiments/front_speed_v3/latest.json`의 summary와 QA다. 기존 모델과 무료 로컬 CPU만 사용했으며 새 Gemini API 0회, 누적 208 유지다. 기존 OCR/VLM 캐시 JSON 302개의 바이트가 불변이다. HACCP 공개 앞면 8장은 기존 공개 메타데이터 URL에서 내려받았고 DB 원문/정답/모델 응답은 수정하지 않았다.

전체 OCR→4구역 OCR→상품 확대를 늘 실행하던 경로를 전체→상품 확대→기울기 보정 용량 줄로 바꿨다. 후보가 전혀 없을 때만 정밀 4구역을 보완한다. 후보 누락 회귀(쿠키&크림에몽)를 복구했고 효과가 없던 하단 재검사는 제거했다. 기존 한국어/영어 인식 모델로 같은 숫자와 단위를 확인하며 단위 변경·잘린 숫자를 거부한다. 영어 제품 단어의 문자 그대로 대응과 후보 검색 계산을 보완하고 DB는 요청마다 한 번 읽는다. 단색 화면은 OCR 로딩 전에 재촬영 안내한다. 같은 사진·같은 OCR 근거가 검증된 과거 용량 캐시만 읽어서 기존 예시의 지연도 복구했다. 사진 변경/단위 변경/모순된 타일의 캐시 재사용은 거부한다.

25사례(상품 원본20종·변형3·용량 방해2), 양성 사진23장에서 자동 확정 {report['before']['correct_auto']}→{report['after']['correct_auto']}, 정답 후보 또는 확정 {report['before']['correct_candidate_or_auto']}→{report['after']['correct_candidate_or_auto']}, 잘못된 자동 확정 0→0이다. 원본12종 자동 확정은 여전히1/12, 후보 포함은11/12→12/12다. 추가8종의 원본 자동 확정은0/8이다. 용량/상품 구분 근거가 없는 사진의 조건을 완화하지 않는다. 처음에는 미사용이던 추가8장은 V1 누락 보완에 사용했으므로 최종 결과는 모두 개발 회귀이며 독립 평가가 아니다. V1/V2 실패·중간 수치와 소스는 보존한다.

동일12사진 신규 OCR 중앙값 {timing['before']['median_seconds']:.4f}→{timing['after']['median_seconds']:.4f}초, 약 {timing['median_reduction_fraction']*100:.1f}% 감소다(양쪽 캐시 없음, 초기화 별도). 별도의 같은 OCR 엔진을 공유한 대표4장 교차 측정은{shared['before']['median_seconds']:.4f}→{shared['after']['median_seconds']:.4f}초로{shared['median_reduction_fraction']*100:.2f}% 감소했다. 최종 소스·동일 엔진·교차 순서로 측정했고 UTC/CPU 시간도 기록했다. 배경 부하는 통제하지 않았다. V3의 밝기 변형 사진2072.7209초에는 사용자 확인 덮개 닫기·절전과 Windows 506/507 대기 기록(22:17~22:51)이 포함돼 있다. 원본 수치를 삭제하거나 추정 차감하지 않고 해당 사진의 별도 재검사 {shared['brightness_retest']['seconds']:.4f}초를 함께 기록한다. 이 변형 사진은 사전에 고정한 주 비교12장 밖이었으며 결과를 보고 제거한 것이 아니다. V2의47.2426초 지연 사례도 보존한다. 단색 화면 첫 처리21.5423→{metrics['blank_first_call']['seconds']:.4f}초이며 개선판은 OCR을 로딩하지 않았다. 실제 HTTP 빈 화면 첫 요청은 {http['responses'][0]['seconds']:.4f}초였다.

공개 표시10종+기존 비블라인드 AI 검수 기준의 알레르기18/18·당류 값/기준량2/2를 유지했다(저장 VLM 응답 재처리, 새 추론 아님). Python{report['checks']['python']}·음성20·요청8·진입/관리자UI11·axe7(위반0) 및 실제 HTTP12회를 통과했다. 빈 화면3회 모두 모델 로딩이 없었고 임시 사진 종료 후404·잘못된 입력 거절을 확인했다. 최초 좌표 검사에서 사용하던 흰 사진은 새 무정보 화면 제외 동작에 맞춰 글자 있는 fixture로 변경했으며 과거 실패 로그를 보존했다. 실제 웹캠·청취·스크린리더·Android·독립 사람 정답 검증은 미완료다. PPT와 과제 최종 보고서는 만들거나 수정하지 않았다.

'''
    for name in ['docs/PROJECT_MEMORY.md','docs/결정사항.md']:
        path=ROOT/name;text=path.read_text(encoding='utf-8');title,rest=text.split('\n',1)
        path.write_text(title+'\n\n'+section+rest.lstrip('\n'),encoding='utf-8')
    path=ROOT/'AGENTS.md';text=path.read_text(encoding='utf-8');title,rest=text.split('\n',1)
    note=f'- 최신 성능 개선은 `experiments/front_speed_v3/latest.json`을 따른다(2026-11-28). build {health["build_id"]}, 정상 Free 서비스 {launch["url"]}/. 새 API0/누적208·캐시302 불변. 기본 4구역 제거/후보 없을 때 복구, 기울기 보정 숫자·단위 읽기, 단색 조기 안내, 같은 사진·근거의 과거 캐시 검증 재사용을 구현했다. 개발 양성23사진 자동3→4·후보포함19→20, 방해2포함25사례 오확정0. 원본12종 자동1/12는 그대로다. 동일12사진 신규 OCR 중앙 {timing["before"]["median_seconds"]:.2f}→{timing["after"]["median_seconds"]:.2f}초, 공유 엔진 대표4장{shared["before"]["median_seconds"]:.2f}→{shared["after"]["median_seconds"]:.2f}초. 절전 확인2072.7초 원기록/별도 재검사도 보존. 소표본·배경 부하 미통제·느린 이상치·학습에 사용한 추가8종과 V1/V2 회귀를 보존한다. 알레르기18/18·당류2/2는 기존사진/저장VLM/AI검수 개발회귀이며 독립/실물/새추론/안전성 검증 아님. Python{report["checks"]["python"]}·음성20·요청8·UI11·axe7 위반0·HTTP12 통과. 실제 촬영·청취·스크린리더·Android 미검증 유지. 아래 이전 상태는 이력으로 본다.\n\n'
    path.write_text(title+'\n\n'+note+rest.lstrip('\n'),encoding='utf-8')
    guide=ROOT/'docs/노트북_서비스_사용.md';text=guide.read_text(encoding='utf-8');title,rest=text.split('\n',1)
    guide.write_text(title+f'\n\n2026-11-28 성능 개선판 실행 주소: {launch["url"]}/. 이전 주소 대신 이 주소 또는 `start-laptop.cmd`를 사용한다. 최신 수치는 `experiments/front_speed_v3/latest.json`을 따른다.\n\n'+rest.lstrip('\n'),encoding='utf-8')
    print(json.dumps({'summary':(final/'summary.json').as_posix(),'build':health['build_id'],'url':launch['url'],'before':report['before'],'after':report['after'],'paired_latency':timing,'checks':report['checks']},ensure_ascii=False))

if __name__=='__main__':main()
