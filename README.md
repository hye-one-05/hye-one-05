# 프로젝트 포트폴리오

## 대표 프로젝트

| 프로젝트 | 시기 | 한 줄 결과 | 결과물 |
|---|---|---|---|
| [뇌교종 XAI](projects/glioma-xai/README.md) | 2026.11 분석·발표자료 (2학기) | 테스트 168건에서 뇌교종 분류 모델의 ROC-AUC는 임상 특성만 사용했을 때 0.8141, 유전자 변이 정보를 더했을 때 0.9265였습니다. | [분석 노트북](projects/glioma-xai/notebooks/Glioma_XAI_Analysis.ipynb) |
| [익숙한 냄새와 쾌적성](projects/odor-familiarity/README.md) | 2026.10.20 학술제 발표자료 | 같은 사람이 익숙함을 10점 더 높게 평가한 냄새는 쾌적성 점수도 평균 4.14점 높았습니다. | [추정치와 신뢰구간](projects/odor-familiarity/README.md#검증과-한계) |
| [DACON 딥보이스 탐지](projects/deepvoice-detection/README.md) | 2026.09.16~09.28 개발·평가 | 공개 음원으로 구성한 검증 입력 48건에서 음악의 생성 여부를 판별하는 균등오류율(EER)이 보조 판별기 추가 후 33.3%에서 16.7%로 낮아졌습니다. | [모델 비교 결과](projects/deepvoice-detection/README.md#음악-판별기-평가) |

## 학교 과제

대표 프로젝트 · [뇌교종 XAI](projects/glioma-xai/README.md)

| 프로젝트 | 시기 | 작업 내용 · 담당 범위 | 결과물 |
|---|---|---|---|
| **대표 · [뇌교종 XAI](projects/glioma-xai/README.md)** | 2026.11 분석·발표자료 (2학기) | 임상 특성만 사용한 모델과 유전자 변이 정보를 추가한 모델을 같은 데이터 분할에서 비교했습니다. SHAP으로 예측에 영향을 준 특성을 해석하고 유전자 중요도 순위가 얼마나 안정적인지 확인했습니다. | [기본 분석 노트북](projects/glioma-xai/notebooks/Glioma_XAI_Analysis.ipynb) · [심화 분석 노트북](projects/glioma-xai/notebooks/Glioma_XAI_Extended.ipynb) |
| [먹어보조](https://github.com/ErenzaL/Meogeobojo) | 2026년 2학기 | 캡스톤 팀에서 음식점 추천 모델링을 맡았습니다. 거리만 반영한 모델과 취향·거리를 함께 반영한 모델의 상위 5개 추천 결과를 비교했습니다. | [팀 서비스 소개](https://github.com/ErenzaL/Meogeobojo#features) |
| [EYES · 시각장애인 상품 구매 보조](projects/eyes-shopping/README.md) | 2026년 2학기 | 상품 DB와 개인 프로필 및 실제 표시의 근거 검증을 연결한 음성 안내 웹서비스를 구현했습니다. 공개 예시는 API 키 없이 실행할 수 있습니다. | [설치와 실행](projects/eyes-shopping/README.md#빠른-실행) · [서비스 코드](projects/eyes-shopping/app.py) |
| [졸업요건 RAG 챗봇](projects/graduation-search/README.md) | 2026년 2학기 | 졸업요건 질문과 규정 문장의 문자 유사도를 계산해 답변의 근거가 될 조항을 찾았습니다. | [검색 코드](projects/graduation-search/src/search.py) · [가상 규정](projects/graduation-search/examples/rules.json) |
| [생성형 AI 관련 한국어 댓글 분석](projects/comment-cleaning/README.md) | 2026년 2학기 | HTML과 URL을 정리하면서 댓글의 문장부호를 보존하는 전처리를 수행했습니다. | [전처리 코드](projects/comment-cleaning/src/clean_comments.py) · [가상 문장](projects/comment-cleaning/examples/comments.json) |
| [분기별 가스 생산량 예측](projects/seasonal-forecast/README.md) | 2026년 2학기 | 호주 분기별 가스 생산량을 계절 ARIMA와 ETS로 예측하고, 학습에서 제외한 마지막 8분기의 오차를 비교했습니다. | [예측 코드](projects/seasonal-forecast/src/demo.py) · [합성 데이터](projects/seasonal-forecast/examples/quarters.csv) |
| [IMAD-Net · 영상 이상행동 탐지](projects/imad-net/README.md) | 2026.06 발표자료 | 팀 프로젝트의 최종 발표를 맡았습니다. 영상 구간별 점수로 경보 시점을 찾는 과정과 이상행동을 놓친 사례를 설명했습니다. | [구간 점수 처리 코드](projects/imad-net/src/demo.py) · [가상 입력](projects/imad-net/examples/segments.csv) |
| [와인 품질 분류](projects/wine-quality/README.md) | 2026년 1학기 | 품질 점수 6점을 기준으로 등급을 나누고, 로지스틱 회귀로 특성과 등급의 관계를 분석했습니다. | [분류 코드](projects/wine-quality/src/demo.py) · [합성 데이터](projects/wine-quality/examples/wine.csv) |
| [스마트폰 움직임 분류](projects/motion-features/README.md) | 2026년 1학기 | 세 축의 가속도를 하나의 크기로 변환하고, 활동 구간별 평균과 RMS 등의 특징을 계산했습니다. | [특징 계산 코드](projects/motion-features/src/features.py) · [가상 센서 기록](projects/motion-features/examples/motion.csv) |
| [매장 결제 키오스크](projects/checkout-kiosk/README.md) | 2025년 1학기 | 성인·학생 인원, 결제 수단, 예약금 납부 여부를 반영해 최종 결제액을 계산했습니다. | [결제 프로그램](projects/checkout-kiosk/src/checkout.py) |
| [Steam 게임 흥행 요인 분석](projects/steam-analysis/README.md) | 2025년 1학기 | 팀 과제로 게임 가격·장르·리뷰의 관계를 살폈습니다. 리뷰 수를 흥행 지표로 삼고 장르별 긍정 리뷰 비율을 비교했습니다. | [R 분석 코드](projects/steam-analysis/src/demo.R) · [가상 게임 데이터](projects/steam-analysis/examples/games.csv) |
| [NEST · 육아 친화 주거 기획](projects/family-housing/README.md) | 2024년 2학기 | 자녀가 자라면서 공동 주거 가구의 돌봄·이주 지원과 기존 주거 가구의 교육비 지원이 어떻게 달라지는지 기획했습니다. | [주거안 비교 화면(HTML)](projects/family-housing/index.html) |
| [PHROG · 개구리 점프 게임](projects/phrog-game/README.md) | 2024년 1학기 | 공개 Scratch 게임을 바탕으로 팀 과제에서 점수 처리와 재시작 동작을 다뤘습니다. | [Scratch 게임 파일](projects/phrog-game/PHROG.sb3) |
| [배송 위치 군집화](projects/delivery-clusters/README.md) | 2024년 1학기 | Orange에서 좌표 입력, k-means 군집화, 산점도와 지도를 연결해 배송 지점의 분포를 살폈습니다. | [Orange 워크플로](projects/delivery-clusters/src/workflow.ows) · [가상 좌표](projects/delivery-clusters/examples/locations.csv) |

## 연구·학술 활동

대표 프로젝트 · [익숙한 냄새와 쾌적성](projects/odor-familiarity/README.md)

| 프로젝트 | 시기 | 작업 내용 · 담당 범위 | 결과물 |
|---|---|---|---|
| [상용차 안전위험 프로파일링](projects/fleet-risk/README.md) | 2026.10.21 ITS 세계총회 포스터 세션 | 공동 연구에서 상용차 운행기록과 운전자·업체 특성을 함께 분석했습니다. 주행거리를 고려해 집단별 위험운전 빈도를 비교했습니다. | [학회 논문 정보](https://vita.hanyang.ac.kr/publication-detail/2026-multidimensional-risk-profiling-for-commercial-vehicle-safety-operations-and-policy-using-.html) · [집계 코드](projects/fleet-risk/src/demo.py) |
| **대표 · [익숙한 냄새와 쾌적성](projects/odor-familiarity/README.md)** | 2026.10.20 학술제 발표자료 | 학술제에서 같은 사람이 평소보다 더 익숙하다고 평가한 냄새에 더 높은 쾌적성 점수를 주는지 분석했습니다. 사람과 냄새에 따른 차이를 혼합모형에 반영하고 참여자 단위로 검증했습니다. | [혼합모형 코드](projects/odor-familiarity/src/fit_mixed.R) · [모형 설계](projects/odor-familiarity/docs/model_specification.md) |
| [Tello 손동작 제어](projects/tello-gesture-control/README.md) | 2026.08.28 최종 세미나 | 연구실에서 웹캠에 잡힌 손동작을 드론 제어 신호로 변환했습니다. 손동작 판정과 장치 제어를 나눠 점검했습니다. | [제어 노트북](projects/tello-gesture-control/notebooks/Tello_ScaleGest_Final_Control.ipynb) · [평가 혼동행렬](projects/tello-gesture-control/results/reference/gesture_confusion_matrix.csv) |
| [Google Flow · 생성 영상의 연속성](projects/video-prompt-study/README.md) | 2026.06.29 세미나 | 연구실 세미나에서 네 가지 프롬프트로 영상을 생성하고, 도미노가 쓰러지는 동안 유리 구슬의 움직임이 어떻게 이어지는지 프레임별로 살폈습니다. | [유리 구슬 실험 GIF](projects/video-prompt-study/media/glass-marble.gif) · [프레임 비교 코드](projects/video-prompt-study/compare_frames.py) |

## 공모전·기타 활동

대표 프로젝트 · [DACON 딥보이스 탐지](projects/deepvoice-detection/README.md)

| 프로젝트 | 시기 | 작업 내용 · 담당 범위 | 결과물 |
|---|---|---|---|
| [다시안부 · 안부 연락 우선순위](projects/city-care/README.md) | 2026.12 시연본 | 개인의 평소 생활 패턴과 최근 변화를 함께 보는 연락 기준을 설계하고, 합성 가구 540곳의 1,080개 상황에서 평가했습니다. | [우선순위 판단 코드](projects/city-care/src/engine.js) · [합성 평가 결과](projects/city-care/src/evaluation.json) |
| [MY MEMO · 바탕 화면 메모](projects/desktop-memo/README.md) | 2026.11 개발·검증 | 개인 개발한 Windows 메모 앱에서 기념일까지의 날짜를 계산하고 이전 형식으로 저장한 일정도 읽을 수 있게 했습니다. | [Windows 앱 다운로드 (ZIP)](https://raw.githubusercontent.com/hye-one-05/project-portfolio/main/projects/desktop-memo/downloads/MY-MEMO-Windows.zip) |
| **대표 · [DACON 딥보이스 탐지](projects/deepvoice-detection/README.md)** | 2026.09.16~09.28 개발·평가 | 음성과 음악이 각각 얼마나 뚜렷한지에 따라 분석 경로를 선택하는 규칙을 설계했습니다. 두 성분이 섞인 파일을 음성 전용으로 잘못 분류하는 조건을 점검했습니다. | [음악 판별기 비교](projects/deepvoice-detection/README.md#음악-판별기-평가) · [경로 선택 예제](projects/deepvoice-detection/examples/component_scores.csv) |
| [가림(GARIM) · 문서 개인정보 마스킹](https://github.com/seoyoung9220/AIoT-GARIM) | 2026.07 | React로 문서 업로드와 개인정보 탐지 결과 화면을 개발하고, 공유 대상에 따른 마스킹 API를 연결했습니다. 팀의 최종 발표자료도 제작했습니다. | [사용자 화면](https://github.com/seoyoung9220/AIoT-GARIM/blob/7e8e7d4a5b0d6e9d24e12970e5928b9349564148/frontend/src/App.jsx) · [API 연동 변경](https://github.com/seoyoung9220/AIoT-GARIM/commit/1cf6029e5d2d1739f34d73cb91f56696dd7805a9) |
| [투자 학습 퀴즈](projects/investment-learning/README.md) | 2026.05 발표자료 | 투자 판단을 연습하는 문항과 채점, 해설, 오답 복습 흐름을 구성했습니다. | [학습 퀴즈(HTML)](projects/investment-learning/index.html) |
| [read.hsk · 관심사 기반 편지 매칭](projects/letter-matching/README.md) | 2025.10 제출자료 | 아이디어 공모전에서 익명 편지로 상대를 찾는 서비스를 기획했습니다. 글에서 찾은 관심사와 추천 이유를 함께 보여줍니다. | [편지 매칭 예시(HTML)](projects/letter-matching/index.html) |
| [가라사대 · 보행 지원 경로](projects/accessible-routes/README.md) | 2024.10 제출자료 | 아이디어 공모전에서 계단과 길의 폭을 고려한 경로 안내를 기획했습니다. 가상 지도에서 이용 조건에 따라 경로를 비교할 수 있습니다. | [경로 탐색 예시(HTML)](projects/accessible-routes/index.html) |
