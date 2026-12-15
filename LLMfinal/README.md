# EYES

EYES는 시각장애인의 상품 구매를 돕는 웹 서비스와 Android 앱입니다. 상품을 찾고 포장에 적힌 정보를 사용자의 알레르기와 기피 성분에 맞춰 음성으로 안내합니다.

사진 분석에는 Gemini VLM을, 글자 인식에는 PaddleOCR를 사용합니다. 상품 DB 조회와 프로필 대조, 근거 검증, 웹 화면과 Android 앱을 구현했습니다. 사전 학습 모델을 연결한 서비스이며 모델을 별도로 학습하지는 않았습니다.

제출 폴더는 GitHub 저장소 최상위의 [`LLMfinal`](https://github.com/hye-one-05/hye-one-05/tree/main/LLMfinal)입니다.

## 처음 실행하기

**Windows 64비트와 Python 3.12가 필요합니다. 최초 설치에는 인터넷 연결이 필요합니다.**

1. [프로젝트 ZIP](https://github.com/hye-one-05/hye-one-05/archive/refs/heads/main.zip)을 내려받아 압축을 풉니다.
2. 압축을 푼 폴더 안에서 `LLMfinal` 폴더를 엽니다.
3. `run-demo.cmd`를 더블클릭합니다. 필요한 패키지를 설치한 뒤 브라우저가 열립니다.
4. **안내 방식 선택 → 로그인 없이 이용 → 알레르기 선택 → 프로필 저장** 순서로 진행합니다.
5. **예시 체험**을 펼쳐 상품을 고르고 **체험하기**를 누릅니다. 결과 화면에서 개인별 주의사항과 안내 음성을 확인할 수 있습니다.

Python 3.12가 없다면 [공식 설치 페이지](https://www.python.org/downloads/release/python-31210/)의 **Windows installer (64-bit)**로 먼저 설치합니다. 설치할 때 Python launcher와 PATH 항목을 선택합니다.

이 실행은 **API 키 없이 사용하는 저장 분석 재생**입니다. 저장된 상품 관측값과 OCR 문구를 현재 코드로 검증하고 선택한 프로필에 맞춰 안내합니다. 새 사진의 OCR이나 VLM 추론은 실행하지 않습니다. 화면의 설명 카드는 실제 상품 사진과 구분해 표시합니다.

설치가 끝난 뒤에는 `start-demo.cmd`로 바로 실행할 수 있습니다. 브라우저가 열리지 않으면 실행 창에 표시된 `url` 주소를 복사해 엽니다. 포트가 사용 중이면 실행기가 다른 포트를 선택합니다.

터미널을 사용하는 경우 `LLMfinal` 폴더에서 다음과 같이 실행합니다.

```powershell
.\run-demo.cmd
```

## 새 사진 분석하기

카메라나 업로드한 새 사진을 분석하려면 CPU OCR을 추가로 설치합니다. `LLMfinal` 폴더에서 다음 명령을 실행합니다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\start.cmd
```

처음에는 OCR 모델을 내려받습니다. Gemini 분석을 함께 사용하려면 본인의 Gemini Free API 키와 무료등급 확인을 [API 설정](docs/API키_로컬설정.md)에 따라 준비합니다. 개발자의 키와 회원정보는 포함하지 않았으며 유료로 자동 전환하지 않습니다.

앞면에서 상품 후보가 나오면 이름과 맛, 용량을 확인해 선택합니다. 확실하지 않으면 **정밀하게 다시 찾기**를 사용하거나 원재료 표시를 촬영합니다. DB에서 가져온 정보와 현재 포장을 읽은 결과는 화면에서 구분합니다.

## Android 실행하기

앱 설치 파일은 `android/배포/EYES-android.apk`입니다. 휴대폰을 USB로 연결한 뒤 `start-native-android.cmd`를 실행합니다. 저장 예시만 체험하려면 `start-native-android.cmd -Demo`를 사용합니다.

앱의 상품 DB와 분석은 노트북 서버에서 처리하므로 노트북을 켜 두어야 합니다. 개발자 옵션과 USB 디버깅 등 연결 절차는 [Android 실행 안내](android/README.md)에 정리했습니다. 실제 휴대폰의 촬영과 음성, TalkBack 검증은 남아 있습니다.

## 확인용 자료

- [상품 사진](output/pdf/EYES_상품사진.pdf): 과자 봉지 앞면만 담은 3쪽입니다. 다른 화면에 띄우거나 출력해 카메라에 보여 줄 수 있습니다. 웹의 사진 선택에는 PDF를 직접 올릴 수 없습니다.
- [실행 예시](output/pdf/EYES_실행예시.pdf): 개인별 안내와 후보 확인, 용량 차이, VLM 표시영역 사례를 담은 4쪽입니다. 저장 자료를 현재 코드로 재생한 결과이며 실물 촬영 성능 평가와 구분합니다.
- 기존 최종 발표자료는 `presentation` 폴더에 있습니다. 서식과 영상, 노트는 유지했습니다.

## AI 처리와 평가

Gemini `gemini-3.1-flash-lite`는 표시사진의 정보를 정리하고 작은 글씨를 다시 읽을 위치를 고릅니다. 필요한 경우에는 상품 앞면의 후보도 제안합니다. OCR이 실제 표시 문구를 읽고 검증 규칙이 근거를 대조한 뒤 개인별 안내를 만듭니다. DB 조회나 OCR만으로 해결되는 경우와 저장 분석 재생에서는 새 모델을 호출하지 않습니다.

표시사진 8장과 알레르기 40항목을 같은 조건으로 재생한 현재 규칙 결과는 기본 OCR+규칙 29/40, VLM 영역 선택 추가 31/40입니다. 차이는 NH005 한 장에서 밀과 땅콩의 혼입 문구를 추가로 확인한 2항목입니다. 당류는 모든 방식에서 6/8로 같았습니다. 개발에 사용한 AI 참조 표본의 결과이므로 독립적인 사람 평가로 일반화하지 않습니다.

평가 조건과 원래 결과, 현재 규칙의 차이는 [LLM 구현과 평가](docs/LLM_구현과평가.md)에 정리했습니다. 상품 605개는 조회용 DB의 크기이며 사진 평가 표본 수와 다릅니다. 원본 사진 데이터셋 대신 저장 OCR과 모델 응답, 출처 URL과 해시를 제공합니다. 확인용 PDF에는 선별한 상품 사진을 수록했습니다.

`LLMfinal` 폴더에서 다음 명령으로 파일과 서비스, 저장 평가 결과를 검사할 수 있습니다. 외부 모델을 호출하지 않습니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\check_submission.py
```

고정 결과와 현재 규칙을 각각 확인하려면 다음 명령을 사용합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\reproduce_label_results.py
.\.venv\Scripts\python.exe -X utf8 scripts\reproduce_label_results.py --version current
.\.venv\Scripts\python.exe -X utf8 scripts\reproduce_front_results.py
```

## 파일 구성

| 경로 | 내용 |
| --- | --- |
| `app.py`, `src/eyes`, `web` | 서버와 웹 코드 |
| `android` | Android 앱 소스와 APK |
| `prompts` | 모델에 전달하는 프롬프트 |
| `data/products` | HACCP 599개와 제조사 자료 6개를 합친 상품 DB |
| `data/public_demo` | 저장 분석 예시 3개와 PDF 사례의 출처 및 출력 |
| `data/evaluation` | 저장 OCR과 모델 응답, 참조값, 재현 명세와 측정 기록 |
| `scripts`, `tests` | 설치와 실행, 평가 및 검사 코드 |
| `presentation`, `output/pdf` | 발표자료와 확인용 PDF |

웹과 앱의 화면, DB 연결, 개인화와 근거 검증을 구현했습니다. 외부 모델과 라이브러리 및 공공자료의 출처는 `THIRD_PARTY_NOTICES.md`와 [데이터 안내](data/README.md)에 기재했습니다. 세부 실행 확인 기록은 `REPRODUCTION.md`에 있습니다.

## 실행이 안 될 때

| 상황 | 확인할 내용 |
| --- | --- |
| Python 3.12를 찾지 못합니다. | 위 공식 페이지에서 Python 3.12 64비트를 설치한 뒤 실행 창을 다시 엽니다. |
| 설치가 중단됩니다. | 인터넷 연결을 확인하고 `run-demo.cmd`를 다시 실행합니다. 오류가 계속되면 실행 창의 마지막 메시지를 확인합니다. |
| 음성이 들리지 않습니다. | 안내 방식을 선택한 뒤 Windows 볼륨과 브라우저 탭의 음소거를 확인합니다. 화면 중심에서는 듣기 버튼을 누릅니다. |
| 새 사진 분석이 되지 않습니다. | 저장 예시 모드인지 확인한 뒤 위의 새 사진 분석 설치와 본인의 API 설정을 진행합니다. |
