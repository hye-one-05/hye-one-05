# 저장 JSON 평가 재현 데이터

저장 OCR 이후의 규칙·검증·개인화·지표 계산을 버전별로 재현한다. 사진, API 키, OCR 엔진·가중치, 회원 DB와 `.local` 런타임은 필요하지 않다. 모델을 학습하거나 새 추론을 수행하는 데이터셋이 아니다.

```powershell
python scripts/reproduce_label_results.py
python scripts/reproduce_label_results.py --version current
```

- `protocol.json`: 실행용 상대경로, 프로필, AI 참조값과 한계.
- `shared_ocr/`: 원실험 8장의 기본 OCR 문구와 좌표.
- `cached/common_crop_predictions.json`: 동일한 영역 OCR을 사용한 사후 재생 관측값. 규칙 계산에는 저장된 확대 OCR 문구를 사용한다.
- `source_originals/`: 원실험과 사후 재생의 프로토콜·원응답·집계·해시 기록. 원본 바이트를 보존했으며 당시 상대 `.local` 경로는 이력으로만 남겼다.
- `references/ai_visual_reference.json`: AI 시각 참조의 출처와 원문. 독립 사람 정답이 아니다.
- `sources/images.json`: 별도 확보를 위한 사진 URL·SHA256·크기. 사진은 포함하지 않았고 재배포 허가도 확인되지 않았다.
- `provenance.json`: 사본과 원본 상대경로 및 SHA256 연결.
- `engines/frozen_20261215/`: 기본 명령에서 사용하는 당시 규칙과 전체 추출 의존 모듈 및 해시. 현재 소스로 대체하지 않는다.
- `engines/current_20261215_expected.json`: 현재 OCR 규칙 v5.4·원재료 규칙 v5.5의 별도 예상값. 기존 `expected_results.json`은 보존한다.

기본값 `--version frozen`의 예상 결과는 A/B/C/D 알레르기 28/27/30/28(/40), 당류 모두 3/8이다. `--version current`는 29/29/31/29(/40), 당류 모두 6/8이다. 같은 저장 OCR에 영양표 연결·정확한 원재료명·동일 위치 상품명 검증을 보완한 사후 회귀 결과다. 원래 원응답·참조·예상값을 보존하고 새 모델·OCR을 호출하지 않는다.

원실험의 HTTP 503 실패를 전체 분모에 포함한다. 8장은 모두 개발에 노출됐고 40개 알레르기 참조는 모두 양성이다. 실제 카메라 성능·안전성·당사자 사용성 또는 조회 DB 605개 전체의 정확도를 나타내지 않는다. 상세 방법과 명령은 [LLM 구현과 평가](../../../docs/LLM_구현과평가.md)를 따른다.
