# 상품 DB 출처

[`catalog.json`](catalog.json)은 제조사 공개 자료를 정리한 상품 6개이며, [`haccp_verified.json`](haccp_verified.json)은 HACCP 상품 599개의 수집 당시 자료입니다. 이 중 신규 598개는 자동 규칙 검사로 등록했습니다. 파일명의 `verified`는 독립적인 사람 검수나 최신 포장 확인을 뜻하지 않으므로 각 기록의 `review_method`, `match_policy`, `require_label_verification`을 함께 확인해야 합니다.

신규 598개에는 `front_ocr_or_barcode` 조회 정책을 적용했습니다. 앞면의 전체 제품명과 용량 또는 바코드로 연결하며 불확실하면 사용자가 후보를 확인합니다. [`haccp_identity_index.json`](haccp_identity_index.json)은 미등록·보류 제품을 포함한 공공데이터 4,440개 기록의 이름과 용량 색인이며 알레르기 판정에는 사용하지 않습니다. 처리 과정은 [모델과 상품 조회 방식](../../docs/LLM_구현과평가.md#모델과-처리-과정)에서 확인할 수 있습니다.

HACCP 출처는 [한국식품안전관리인증원 제품이미지 및 포장지표기정보](https://www.data.go.kr/data/15033307/openapi.do)입니다. 2026-11-22 수집 당시 무료 API와 메타데이터 이용허락 안내를 확인했습니다. 이미지와 상표의 권리는 별도이므로 상품 DB 확장 때 전체 이미지를 수집하지 않았습니다. 확인용 PDF에 사용한 사진은 해당 PDF에 출처를 따로 표시했습니다.

[`haccp_source_records.json`](haccp_source_records.json)은 등록 상품의 공공데이터 원문과 조회시각을 보존하며 API 인증키는 포함하지 않습니다. JSON 사전의 식별자는 SHA256 해시로 `Product.source.sha256`과 연결합니다. 조회일은 포장 변경 확인일이 아니며 원재료나 알레르기 항목이 비어 있어도 무함유로 판단하지 않습니다. 재현에 포함된 데이터 범위는 [데이터 안내](../README.md)에서 확인할 수 있습니다.
