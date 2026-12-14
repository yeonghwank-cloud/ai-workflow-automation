# 변경 기록 (Changelog)

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따릅니다.

## [Unreleased]

### 보안
- `main` 브랜치 보호 규칙(PR 필수, CI 4개 통과 필수, 강제 푸시·삭제 차단)과 태그 보호 규칙, 변경 불가 릴리스 적용.
- CI 워크플로: 액션을 커밋 SHA로 고정, `persist-credentials: false`, 실행 시간 제한, 동시 실행 정리.
- CodeQL 기본 스캔, Dependabot 보안 알림·업데이트, 비공개 취약점 제보 활성화.
- `CODEOWNERS`, `CODE_OF_CONDUCT.md` 추가, `SECURITY.md`에 보호 장치 설명 추가.
## [1.0.0] - 2026-12-14

저장소 첫 공개 릴리스.

### 추가
- `phonelink-mcp` 1.1.0: 휴대폰과 연결(Phone Link) MCP 서버. 문자 대화 목록·읽기·검색·최근 문자, 휴대폰 알림, 사진 목록·요약·보기·내보내기, MMS 첨부 보기, 문자 보내기(1명), 고화질 사진 받기, 사진 삭제(확인 필수) 등 도구 14개.
- `phonelink-mcp`: Aside·Codex 등록 스크립트(`register_aside.py`, `register_codex.py`)와 읽기 전용 검증 스크립트(`verify_codex.py`).
- `phonelink-mcp`: 가짜 Phone Link 데이터베이스를 쓰는 오프라인 테스트 30개 추가(기존 설치 테스트 7개 포함 총 37개).
- `codex-phone-control` 2026.11.03: USB/Wi-Fi를 명시적으로 고르는 휴대폰 제어 설치 키트, Codex 스킬 3개, 오프라인 테스트 25개.
- GitHub Actions CI(Windows, Python 3.11~3.14), 이슈·PR 템플릿, 보안 정책, 기여 안내.

### 변경
- 공개용으로 개인 경로와 기기 이름을 문서에서 제거.
- `codex-phone-control` 테스트: 임시 폴더가 8.3 짧은 경로(예: GitHub Actions의 `RUNNER~1`)여도 통과하도록 경로를 정규화.
- `codex-phone-control` 테스트: PowerShell 7에서 실행해도 Windows PowerShell 5.1 내장 명령을 찾도록 `PSModulePath`를 정리.

### 참고
- `codex-phone-control`의 서드파티 바이너리(scrcpy, uv, phone-harness 휠)는 저장소에 넣지 않습니다. 준비 방법은 `codex-phone-control/payload/README.md`를 보세요.

[1.0.0]: https://github.com/yeonghwank-cloud/ai-workflow-automation/releases/tag/v1.0.0