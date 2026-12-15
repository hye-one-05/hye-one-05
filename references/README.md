# 프로젝트별 참고 자료

분석에 사용한 데이터, 구현을 참고한 논문과 도구, 관련 연구의 공개 서지 정보를 프로젝트별로 모았습니다.

## 데이터 출처

| 프로젝트 | 원자료 | 활용 범위 |
| --- | --- | --- |
| 뇌교종 XAI | [UCI · Glioma Grading Clinical and Mutation Features](https://doi.org/10.24432/C5R62J) | 임상 특성과 유전자 변이 정보를 이용한 분류 |
| 익숙한 냄새와 쾌적성 | [Zenodo · 후각 평가 자료 v3](https://doi.org/10.5281/zenodo.15657278) · [자료 설명 논문](https://doi.org/10.1038/s41597-025-04644-2) | 참여자별 친숙도와 쾌적성 평가, 변수 정의 |
| EYES | [한국식품안전관리인증원 · HACCP 제품이미지 및 포장지표기정보](https://www.data.go.kr/data/15033307/openapi.do) | 제품 식별과 포장지 표시사항 대조에 쓰는 상품 정보 |
| Tello 손동작 제어 | [HaGRID · 손동작 이미지](https://github.com/hukenovs/hagrid) | 손동작 인식의 보조 학습 자료. 실제 웹캠 평가와 구분 |

## 분석 방법과 도구

| 방법 | 참고한 내용 |
| --- | --- |
| [SHAP TreeExplainer](https://shap.readthedocs.io/en/latest/generated/shap.TreeExplainer.html) | 뇌교종 분류에서 트리 모델의 예측에 각 변수가 기여한 정도를 해석하는 방법 |
| [Bates 외 · Fitting Linear Mixed-Effects Models Using lme4](https://doi.org/10.18637/jss.v067.i01) | 후각 자료에서 같은 참여자의 반복 평가와 냄새별 차이를 모형에 반영하는 방법 |
| [MediaPipe Gesture Recognizer](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer#models) | 손 관절 위치와 손동작 인식 결과를 얻는 모델과 입력 형식 |
| [Scale-Gest](https://arxiv.org/abs/2605.12506) | 기기에서 손동작을 인식할 때 처리 여건에 따라 분석량을 조절하는 아이디어 |

## 관련 연구

[상용차 운행기록과 업체 특성을 활용한 위험 프로파일링](https://vita.hanyang.ac.kr/publication-detail/2026-multidimensional-risk-profiling-for-commercial-vehicle-safety-operations-and-policy-using-.html)에서 학회 발표 정보를 확인할 수 있습니다. 공개 코드에 포함된 가상 집단은 주행거리당 사건 수를 계산하는 방법을 보여 주기 위한 예시입니다.

[학습 노트](https://github.com/hye-one-05/hye-one-05/tree/main/study) · [GitHub 프로필](https://github.com/hye-one-05)
