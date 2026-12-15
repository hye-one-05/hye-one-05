# API 키 로컬 설정

Windows에서는 키 원문을 코드·문서·`.env`에 쓰지 않고 현재 사용자 계정의 DPAPI로 암호화해 `.local/credentials/`에 보관한다. `.local/`은 Git 제외 대상이다. 폴더와 파일 권한도 현재 Windows 사용자로 제한한다.

이 방식은 저장된 파일을 보호한다. 같은 Windows 계정으로 실행하는 프로그램은 키를 사용할 수 있으며, 이미 채팅에 입력한 키를 지우거나 무효화하는 기능은 아니다. 채팅에 입력한 키는 Google AI Studio에서 새 키로 교체할 것을 권장한다.

## 키 설정·교체

프로젝트 폴더에서 PowerShell로 다음을 실행한다.

```powershell
.\scripts\set_api_key.ps1
```

숨겨진 입력란에 키를 붙여넣고 Enter를 누른다. 키 자체를 명령어 인자로 직접 입력하거나 채팅·문서에 붙이지 않는다. 새 키를 로컬에 설정한 후 기존 키를 AI Studio에서 비활성화/삭제한다. API 유효성 검증은 별도 단계다.

## 애플리케이션에서 읽기

`src/eyes/credentials.py`의 `load_gemini_api_key()`를 서버 측 Python 코드에서만 호출한다. 반환값을 출력하거나 모델 프롬프트에 넣지 않는다. 브라우저나 안드로이드 화면에 키를 전달하지 않는다.

명시적인 `GEMINI_API_KEY` 환경변수가 있으면 그 값을 먼저 사용한다. 환경변수가 없고 Windows라면 암호화 파일을 읽는다. 암호화 파일은 다른 PC·Windows 계정·Ubuntu 서버에 복사해도 그대로 사용할 수 없다. Ubuntu에서는 별도로 서버 환경변수를 설정한다.

## 확인한 상태

키 파일 저장·현재 사용자 복호화·파일 권한·Git 제외 규칙·프로젝트 문서와 소스에 키 원문이 없음을 확인했다. 이후 Google 모델 목록 조회 HTTP200 및 첫 이미지 분석1회에 성공했다. 계정의 실제 결제·남은 할당량·청구액은 별도 확인이 필요하다. 자세한 결과는 [첫 이미지 분석 결과](첫_이미지_분석결과.md)에 기록했다.

공식 안내: [Gemini API 키 관리](https://aistudio.google.com/docs/api-key), [Google AI Studio 키 관리 화면](https://aistudio.google.com/apikey).
