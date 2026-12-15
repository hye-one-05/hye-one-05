# EYES 데이터

| 경로 | 용도 |
| --- | --- |
| `products/catalog.json` | 제조사 자료를 정리한 개발용 상품 6개 |
| `products/haccp_verified.json` | 선별한 HACCP 상품 599개 |
| `products/haccp_source_records.json` | 공공자료 원문과 조회시각 및 출처 해시 |
| `products/haccp_identity_index.json` | 원문 4,440개 기록의 이름과 용량 검색용 색인 |
| `public_demo` | 저장 관측과 OCR 문구로 재생하는 예시 3개 |
| `evaluation/label_regions_20261211` | 표시 8장의 OCR·모델 응답·AI 참조값, 고정 규칙과 현재 규칙의 재현 명세 |
| `manifests`, `annotations` | 수집 및 개발 검수 기록과 출처 |

실제 조회용 상품은 605개입니다. 검색용 색인은 알레르기 판정에 사용하지 않으며 DB 크기도 평가 표본 수로 세지 않습니다. `verified`라는 파일명은 독립적인 사람 검수나 최신 포장 확인을 뜻하지 않으므로 기록의 검수 방법과 출처를 함께 확인해야 합니다.

평가 참조값은 AI가 검수한 개발 자료이며 실제 사용자나 임상 안전성을 검증한 자료가 아닙니다. 참조값은 추론 입력에 전달하지 않습니다. 원본 사진 경로는 수집 이력으로 남겼으며 저장 분석 재생에는 필요하지 않습니다. 원본 사진 데이터셋과 개인 촬영본은 배포하지 않고, 확인용 PDF에 선택한 상품 사진·표시 이미지·출처를 따로 담았습니다. 화면과 API에서도 저장 분석 재생과 새 사진 분석을 구분합니다.

표시 8장은 모두 개발에 사용됐으며 알레르기 참조 40항목은 모두 양성입니다. `python scripts/reproduce_label_results.py`의 기본값은 보존한 당시 규칙으로 A/B/C/D 28/27/30/28(/40)·당류 3/8을 재현합니다. `--version current`는 같은 저장 OCR을 현재 규칙으로 계산해 29/29/31/29(/40)·당류 6/8을 확인합니다. 두 경로 모두 새 모델·OCR 호출이나 사진·회원 DB 읽기는 없으며 원실험과 예상값을 그대로 보존합니다.

출처와 이용 범위는 [상품 DB 출처](products/README.md), 실행 준비와 계산 재현은 [구현과 평가 재현](../docs/LLM_구현과평가.md#api-키-없는-계산-재현) 및 [표시정보 평가 안내](evaluation/label_regions_20261211/README.md)를 참고하면 됩니다.

`evaluation/front_candidates_20261215`에는 저장 기본 OCR 60장과 별도 출처 참조, 고정 검색 코드, 예상 결과가 있습니다. `python scripts/reproduce_front_results.py`로 후보 포함 30→33건을 다시 계산합니다. 같은 폴더의 `timing_observations.json`에는 알려진 개발 사진 12장의 CPU 측정 24회와 조건을 보관합니다. 원본 사진 파일은 포함하지 않으며 저장 OCR 재생과 실제 OCR 시간 측정을 구분합니다.

