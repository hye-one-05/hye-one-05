# API 키 로컬 설정

Windows에서는 키를 현재 사용자 계정의 DPAPI로 암호화해 `.local/credentials/`에 보관합니다. 키 원문을 코드·문서·`.env`에 쓰지 않으며 `.local/`은 Git에서 제외합니다. 폴더와 파일 권한도 현재 Windows 사용자로 제한합니다.

이 방식은 저장된 파일을 보호하지만 같은 Windows 계정으로 실행하는 프로그램은 키를 사용할 수 있습니다. 이미 채팅에 입력한 키를 지우거나 무효화하지는 않으므로 해당 키는 Google AI Studio에서 교체하는 것을 권장합니다.

## 키 설정·교체

`README.md`와 `scripts` 폴더가 있는 프로젝트 최상위 폴더에서 PowerShell을 열고 다음 명령을 실행합니다.

```powershell
.\scripts\set_api_key.ps1
```

숨겨진 입력란에 키를 붙여넣고 Enter를 누릅니다. 키를 명령어 인자나 채팅·문서에 직접 입력하지 않습니다. 새 키를 로컬에 설정한 후 기존 키를 AI Studio에서 비활성화하거나 삭제합니다. API 유효성 검증은 별도 단계입니다. 서비스 실행 순서는 [프로젝트 안내](../README.md)를 참고하면 됩니다.

## 애플리케이션에서 읽기

`src/eyes/credentials.py`의 `load_gemini_api_key()`를 서버 측 Python 코드에서만 호출합니다. 반환값을 출력하거나 모델 프롬프트에 넣지 않으며 브라우저나 안드로이드 화면에도 전달하지 않습니다.

`GEMINI_API_KEY` 환경변수가 있으면 그 값을 먼저 사용하며, 환경변수가 없는 Windows에서는 암호화 파일을 읽습니다. 암호화 파일은 다른 PC·Windows 계정·Ubuntu 서버에 복사해도 그대로 사용할 수 없습니다. Ubuntu에서는 서버 환경변수를 별도로 설정합니다.

## 확인한 상태

키 파일 저장과 현재 사용자 복호화, 파일 권한 및 Git 제외 규칙을 확인했습니다. 초기 구동에서 Google 모델 목록 조회 HTTP200과 이미지 분석 1회가 완료됐습니다. 계정의 실제 결제와 남은 할당량은 본인 계정에서 확인해야 합니다. 현재 모델의 처리 과정과 검증 결과는 [LLM 구현과 평가](LLM_구현과평가.md)에 정리했습니다.

공식 안내: [Gemini API 키 관리](https://aistudio.google.com/docs/api-key), [Google AI Studio 키 관리 화면](https://aistudio.google.com/apikey).
