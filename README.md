# ai-workflow-automation

[![CI](https://github.com/yeonghwank-cloud/ai-workflow-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/yeonghwank-cloud/ai-workflow-automation/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

AI 에이전트(Codex, Aside 등 MCP 클라이언트)가 **Windows PC와 본인 안드로이드 휴대폰**의 일상 업무를 안전하게 도와주도록 만든 도구 모음입니다.
모든 도구는 로컬에서만 동작하고, 외부 서버로 데이터를 보내지 않습니다.

Local, privacy-first tools that let AI agents (Codex, Aside and other MCP clients) work with a Windows PC and the user's own Android phone.

| 폴더 | 무엇인가 | 상태 |
|---|---|---|
| [`phonelink-mcp`](phonelink-mcp/) | Windows **휴대폰과 연결(Phone Link)** 로 문자·알림·사진을 읽고 정리하는 MCP 서버 (도구 14개, 표준 라이브러리만 사용) | v1.1.0 |
| [`codex-phone-control`](codex-phone-control/) | Codex가 USB 또는 같은 신뢰 네트워크의 Wi-Fi로 **본인 휴대폰 1대**를 명시적으로 지정해 제어하도록 하는 설치 키트와 스킬 | 2026.11.03 |

## 설계 원칙

1. **본인 데이터, 본인 기기만.** 다른 사람의 계정이나 기기에 접근하는 기능은 만들지 않습니다.
2. **쓰기 동작은 명시적 확인 후에만.** 문자 발송은 지시받은 1명에게만, 사진 삭제는 `confirm=true`가 있어야만 실행합니다.
3. **서비스 약관을 지킵니다.** 공식 앱이 제공하는 화면과 Windows 접근성 API(UI Automation), 공식 개발자 도구(ADB)만 씁니다. 앱 수정, 보호 기능 우회, 대량·반복 발송 기능은 넣지 않습니다.
4. **비밀값은 저장소에 없습니다.** 로그인 토큰, ADB 개인키, 기기 식별자, 캡처, 로그는 커밋하지 않습니다.

## 빠른 시작

```powershell
git clone https://github.com/yeonghwank-cloud/ai-workflow-automation.git
cd ai-workflow-automation\phonelink-mcp
python phonelink_mcp.py --check        # Phone Link 동기화 상태 확인
python -m unittest discover -s tests -v
```

각 폴더의 README에 설치·등록 방법이 있습니다.

## 테스트

GitHub Actions가 `windows-latest`에서 Python 3.11~3.14로 두 프로젝트의 오프라인 테스트를 실행합니다. 휴대폰이나 로그인 없이 돌아갑니다.

## 기여·보안

- 버그 제보와 기능 제안은 [Issues](https://github.com/yeonghwank-cloud/ai-workflow-automation/issues)에 남겨 주세요. 기여 방법은 [CONTRIBUTING.md](CONTRIBUTING.md)를 보세요.
- 보안 문제는 공개 이슈 대신 [SECURITY.md](SECURITY.md)의 비공개 제보로 알려 주세요. 저장소 보호 장치(브랜치·태그 보호, CodeQL, 비밀값 스캔)도 거기에 정리해 두었습니다.
- 참여 규칙: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 변경 기록: [CHANGELOG.md](CHANGELOG.md)

## 상표 안내

비공식 개인 프로젝트이며 Microsoft, OpenAI, Google, Samsung과 관계가 없습니다. Phone Link, Codex, Android 등은 각 회사의 상표입니다.

## 라이선스

[MIT](LICENSE). `codex-phone-control/licenses/`에 있는 서드파티 구성요소는 각자의 라이선스를 따릅니다.