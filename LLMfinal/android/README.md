# EYES Android

Kotlin과 Jetpack Compose로 만든 Android 네이티브 앱입니다. 상품 DB와 OCR·VLM 분석은 웹과 같은 FastAPI 서버에서 처리하므로 앱을 사용하는 동안 노트북 서버를 켜 두어야 합니다.

## USB로 실행하기

아래 명령은 EYES 프로젝트 최상위 폴더의 PowerShell에서 실행합니다. JDK 17 또는 21을 설치하고 `JAVA_HOME`을 설정해야 합니다. Android SDK와 Gradle은 처음 실행할 때 `.local/android-runtime`에 설치합니다. 한글 경로는 AppData의 프로젝트 전용 junction으로 처리합니다.

1. 노트북에서 [Python 서버 환경](../README.md#처음-실행하기)을 준비합니다. 실제 사진을 분석할 때 필요한 API 키는 서버에 설정합니다.
2. 휴대폰의 개발자 옵션에서 USB 디버깅을 켜고 노트북 연결을 허용합니다.
3. 휴대폰 한 대를 USB로 연결한 뒤 다음 명령을 실행합니다.

   ```powershell
   .\start-native-android.cmd
   ```

실행기가 서버 시작, APK 설치, USB 포트 연결과 앱 실행을 처리합니다. 앱은 `http://127.0.0.1:8796`으로 연결합니다. 노트북의 8796 포트가 사용 중이면 실행기가 새 서버 포트로 연결하며, 앱의 주소는 그대로 유지합니다. 이전에 사용한 Wi-Fi 주소도 USB 주소로 바꿉니다.

API 키와 OCR 설치 없이 저장 분석을 확인하려면 서버 환경을 데모 방식으로 준비하고 다음 명령을 실행합니다. 저장된 결과를 재생하므로 새 사진을 분석하지는 않습니다.

```powershell
.\start-native-android.cmd -Demo
```

같은 사설 Wi-Fi에서 실행하려면 다음 명령으로 서버를 열고 앱 설정에 노트북의 사설 IPv4 주소를 입력합니다. 외부 서버에는 HTTPS로 연결합니다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Port 8796 -Lan
```

| 실행기 | 실행 대상 |
| --- | --- |
| `start-native-android.cmd` | 이 네이티브 앱 |
| `start-android.cmd` | Android Chrome의 모바일 웹 |

## APK 빌드

프로젝트 최상위 폴더에서 실행합니다.

```powershell
.\build-android.cmd
```

결과 파일은 `android/배포/EYES-android.apk`입니다. 로컬 설치용 debug 서명 APK이며 스토어 배포에는 별도 서명이 필요합니다.

## 앱 사용

안내 방식을 선택하고 로그인하거나 게스트로 프로필을 입력합니다. 카메라 또는 사진으로 상품을 확인하면 알레르기·기피 성분·당류 기준에 맞는 결과를 안내합니다. 비슷한 상품은 후보에서 직접 선택하고 표시가 부족하면 추가로 촬영합니다. 관리자 계정에서는 상품, 회원 이용 상태와 분석 집계를 관리합니다.

앞면은 빠른 조회로 후보를 먼저 보여 줍니다. 추가 검색이 남아 있으면 **정밀하게 다시 찾기**를 선택할 수 있습니다. 프로필 변경에 실패하면 이전 조건의 안내를 숨기고 같은 분석으로 다시 요청합니다.

- **음성 중심:** 화면과 촬영 방법, 결과를 자동으로 안내합니다. TalkBack 탐색 중에는 앱의 자동 TTS를 멈춥니다. 결과의 **안내 듣기**는 직접 재생할 수 있습니다.
- **화면 중심:** **안내 듣기**를 눌러 결과를 듣습니다.
- 고대비, 200% 글씨와 48dp 이상 조작 영역을 제공합니다. 큰 글씨와 긴 목록은 내부 스크롤로 읽습니다.
- 자동 촬영은 안내 음성 재생 완료, 안정된 프레임, 서버의 촬영 준비 확인을 모두 충족해야 진행합니다. 한국어 TTS가 없어도 직접 촬영할 수 있습니다.

## 기술과 데이터 처리

화면은 Jetpack Compose, 촬영은 CameraX를 사용합니다. 컴파일·대상 SDK는 36, 최소 SDK는 26입니다. 음성 출력은 기기의 한국어 TTS, 프로필 음성 입력은 Android SpeechRecognizer를 사용합니다. 모델과 API 키는 휴대폰에 넣지 않습니다.

게스트 프로필·사진·인식 문장·인증 쿠키는 앱 메모리에만 보관합니다. 회원 프로필은 서버에 저장하며 앱을 완전히 종료하면 다시 로그인해야 합니다. 기기에는 서버 주소와 안내 방식, 대비, 글씨 설정만 저장합니다. 서버를 바꾸거나 로그아웃하면 현재 분석과 프로필을 지웁니다.

카메라는 촬영 화면에서만 사용합니다. 마이크는 프로필의 **말하기 시작**을 눌렀을 때만 켜지며 최대 20초 뒤에 꺼집니다. 인식 내용을 확인하고 **확인하고 적용**을 눌러야 프로필에 반영합니다. 인식 중에는 TTS를 멈추며 중지·닫기·적용·화면 이탈 때 마이크를 해제합니다. 카메라와 결과 화면에서는 녹음하지 않습니다.

외부 AI는 서버의 Free 등급과 UTC 하루 20시도 상한을 따릅니다. 유료로 자동 전환하지 않습니다. 소스를 공유할 때는 API 키, 계정 DB, 로컬 설정과 서명 키를 제외해야 합니다.

## 검사

12월 15일 VLM 처리 이력 표시를 보완한 뒤 JVM 단위 검사 52개와 AOSP 35 통합 검사 27개가 통과했습니다. Android Lint는 오류 0개, 경고 27개였습니다. 임시 DB, 합성 표시와 가상 카메라로 기존 흐름과 USB 주소 전환을 확인했습니다. 검사에는 VLM 사용 상태 구분, 200% 글씨의 처리 이력, 늦은 촬영 응답 차단, 프로필 재요청과 정밀검색 복구가 포함됩니다. 최신 기록은 `.local/vlm_visibility_20261215/final_verification.json`입니다.

- `scripts/build_android.ps1`: APK 빌드, 단위 검사와 Lint를 실행합니다.
- `scripts/setup_android.ps1 -WithEmulator`: 공식 AOSP Android 35 이미지와 프로젝트 AVD를 준비합니다.
- `scripts/check_android.ps1`: 프로젝트 에뮬레이터에서 통합 검사를 실행합니다.

통합 검사를 다시 실행하려면 다음 순서로 진행합니다. 명령은 모두 프로젝트 최상위 폴더에서 실행합니다.

1. 에뮬레이터를 준비하고 실행합니다.

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_android.ps1 -WithEmulator
   & "$env:LOCALAPPDATA\EYES-AndroidRuntime\sdk\emulator\emulator.exe" -avd EYES_API_35 -port 5568 -camera-back emulated -camera-front none -no-metrics
   ```

2. 별도 터미널에서 테스트 서버를 실행합니다.

   ```powershell
   .\.venv\Scripts\python.exe -X utf8 .\scripts\android_fixture_server.py --port 8897
   ```

3. 다른 터미널에서 통합 검사를 실행합니다. 결과는 `.local/android_20261211/native-tests.log`에 저장됩니다.

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check_android.ps1
   ```

테스트 서버는 임시 DB에서 실제 API의 로그인·권한·분석 소유자 검사를 수행하고 합성 예시를 재생합니다. 실제 회원, 노트북 웹캠·마이크와 외부 AI는 사용하지 않습니다.

실제 휴대폰 검증은 아직 진행하지 않았습니다. 실물 촬영 품질, 기기의 한국어 TTS와 음성 인식, TalkBack 제스처 및 실제 사용자 검증이 남아 있습니다. 합성 예시와 가상 카메라 검사 결과는 실제 상품 인식 정확도를 나타내지 않습니다.
