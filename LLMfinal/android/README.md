# EYES Android

Kotlin과 Jetpack Compose로 만든 Android 네이티브 앱이다. 웹과 같은 FastAPI 서버에서 상품 DB와 OCR·VLM 분석을 이용하므로 노트북 서버가 켜져 있어야 한다.

## 기능

안내 방식을 고른 뒤 로그인하거나 게스트로 프로필을 입력한다. 카메라 또는 사진으로 상품을 확인하고 알레르기·기피 성분·당류 기준에 맞는 결과를 듣는다. 비슷한 상품은 후보에서 직접 선택하며 필요한 표시가 부족하면 추가 촬영한다. 관리자 계정은 상품과 회원의 이용 상태, 분석 집계를 관리할 수 있다.

앞면은 빠른 조회로 후보를 먼저 제시하며 추가 검색을 미룬 경우 `정밀하게 다시 찾기`를 선택할 수 있다. 프로필 변경에 실패하면 이전 조건의 안내를 숨기고 같은 분석으로 다시 요청한다.

- **음성 중심:** 화면과 촬영 방법, 결과를 자동으로 안내한다. TalkBack 탐색 중에는 앱의 자동 TTS를 멈춰 겹치지 않게 한다. 결과의 **안내 듣기**는 직접 재생할 수 있다.
- **화면 중심:** **안내 듣기**를 눌러 결과를 듣는다.
- 고대비, 200% 글씨와 48dp 이상 조작 영역을 제공한다. 큰 글씨와 긴 목록은 내부 스크롤로 읽는다.
- 자동 촬영은 안내 음성 재생이 끝나고 프레임이 안정된 상태에서 서버의 촬영 준비 확인을 받았을 때 진행한다. 한국어 TTS가 없어도 직접 촬영할 수 있다.

## 빌드와 실행

### 설치 파일 만들기

EYES 프로젝트 최상위 폴더에서 `build-android.cmd`를 실행한다. JDK 17 또는 21이 필요하다. Android SDK와 Gradle은 `.local/android-runtime`에 설치되며 한글 경로는 AppData의 프로젝트 전용 junction으로 처리한다.

결과 파일은 `android/배포/EYES-android.apk`다. 로컬 설치용 debug 서명 APK이므로 스토어에 배포할 때는 별도 서명이 필요하다.

### USB로 휴대폰 연결

1. 노트북에서 [Python 서버 환경](../README.md#실행)을 준비한다. API 키는 기존 서버 설정에 둔다.
2. 휴대폰의 개발자 옵션에서 USB 디버깅을 켜고 노트북 연결을 허용한다.
3. 휴대폰 한 대를 USB로 연결하고 `start-native-android.cmd`를 실행한다.
4. 앱의 서버 주소는 기본 `http://127.0.0.1:8796`을 사용한다. 실행기가 서버 시작, APK 설치, USB 포트 연결과 앱 실행을 처리한다.

USB 실행 시 이전 Wi-Fi 주소 대신 고정 USB 주소로 연결한다. 노트북의 해당 포트가 사용 중이면 실행기가 선택한 새 서버 포트로 연결한다. API 키와 OCR 없이 저장 분석만 재생하려면 `start-native-android.cmd -Demo`를 사용한다.

같은 사설 Wi-Fi로 연결할 때는 `start.ps1 -Port 8796 -Lan`으로 서버를 열고 앱 설정에 노트북의 사설 IPv4 주소를 입력한다. 외부 서버에는 HTTPS로 연결한다.

| 실행기 | 실행 대상 |
| --- | --- |
| `start-native-android.cmd` | 이 네이티브 앱 |
| `start-android.cmd` | Android Chrome의 모바일 웹 |

## 기술과 데이터 처리

화면은 Jetpack Compose, 촬영은 CameraX를 사용한다. 컴파일·대상 SDK는 36, 최소 SDK는 26이다. 음성 출력은 기기의 한국어 TTS, 프로필 음성 입력은 Android SpeechRecognizer가 맡는다. 상품 DB와 OCR·VLM은 노트북의 FastAPI 서버에서 처리하며 모델과 API 키를 휴대폰에 넣지 않는다.

게스트 프로필·사진·인식 문장·인증 쿠키는 앱 메모리에만 보관한다. 회원 프로필은 서버에 저장하고 앱을 완전히 종료하면 다시 로그인한다. 기기에는 서버 주소와 안내 방식, 대비, 글씨 설정만 저장한다. 서버를 바꾸거나 로그아웃하면 현재 분석과 프로필을 지운다.

카메라는 촬영 화면에서만 사용한다. 마이크는 프로필의 **말하기 시작**에서만 켜지며 최대 20초 뒤에 꺼진다. 인식 내용을 확인하고 **확인하고 적용**을 눌러야 프로필에 반영한다. 인식 중에는 TTS를 멈추며 중지·닫기·적용·화면 이탈 때 마이크를 해제한다. 카메라와 결과 화면에서는 녹음하지 않는다.

외부 AI는 서버의 Free 등급과 UTC 하루 20시도 상한을 따른다. 유료로 자동 전환하지 않는다. 소스를 공유할 때는 API 키와 계정 DB, 로컬 설정과 서명 키를 제외한다.

## 검사

12월15일 VLM 처리 이력 표시까지 보완한 뒤 JVM 단위 검사 52개와 AOSP 35 통합 검사 27개가 통과했다. Android Lint는 오류 0개와 경고 27개였다. 임시 DB와 합성 표시 및 가상 카메라로 기존 흐름과 USB 주소 전환을 확인했다. VLM 사용 상태 구분, 200% 글씨의 처리 이력, 늦은 촬영 응답 차단, 프로필 재요청, 정밀검색 복구를 포함한다. 최신 기록은 `.local/vlm_visibility_20261215/final_verification.json`이며 이전 기록과 구분한다.

- `scripts/build_android.ps1`: APK 빌드, 단위 검사와 Lint
- `scripts/setup_android.ps1 -WithEmulator`: 공식 AOSP Android 35 이미지와 프로젝트 AVD 준비
- `scripts/check_android.ps1`: 프로젝트 에뮬레이터에서 통합 검사

통합 검사를 다시 실행하려면 다음 순서로 진행한다.

1. `scripts/setup_android.ps1 -WithEmulator`를 실행한다. `%LOCALAPPDATA%/EYES-AndroidRuntime/sdk/emulator/`의 `emulator.exe`를 `-avd EYES_API_35 -port 5568 -camera-back emulated -camera-front none -no-metrics` 인자로 실행한다.
2. 별도 터미널에서 `.\.venv\Scripts\python.exe -X utf8 .\scripts\android_fixture_server.py --port 8897`을 실행한다.
3. `scripts/check_android.ps1`을 실행한다. 결과는 `.local/android_20261211/native-tests.log`에 저장된다.

테스트 서버는 실제 API의 로그인과 권한, 분석 소유자 검사를 임시 DB에서 수행하고 합성 예시를 재생한다. 실제 회원과 노트북 웹캠·마이크, 외부 AI는 사용하지 않는다.

## 남은 검증

합성 예시와 가상 카메라 검사는 실제 상품 인식 정확도 평가와 구분한다. 휴대폰의 실물 촬영 품질, 설치된 한국어 음성 엔진과 음성 인식, TalkBack 제스처 및 실제 사용자 검증은 휴대폰 연결 후 진행해야 한다.
