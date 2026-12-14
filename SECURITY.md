# 보안 정책 (Security Policy)

## 지원 버전

| 프로젝트 | 지원 버전 |
|---|---|
| phonelink-mcp | 1.1.x |
| codex-phone-control | 2026.11.03 이후 |

## 취약점 제보

공개 이슈에 올리지 말고, 저장소의 **Security › Report a vulnerability**(비공개 보안 권고)로 알려 주세요.
바로 가기: https://github.com/yeonghwank-cloud/ai-workflow-automation/security/advisories/new

가능하면 재현 방법, 영향 범위, 사용한 Windows·Python·앱 버전을 함께 적어 주세요.
접수 후 7일 안에 1차 답변을 드리는 것을 목표로 합니다.

## 범위

특히 아래 문제를 중요하게 봅니다.

- 사용자의 확인 없이 문자가 발송되거나 사진이 삭제되는 경로
- 문자·연락처·사진 같은 개인 데이터가 PC 밖으로 나가는 경로
- 설치 스크립트의 체크섬 검증 우회, 경로 탈출(path traversal)
- 의도하지 않은 기기(본인 폰이 아닌 기기)를 제어하게 되는 경로

## 저장소 보호 장치

- `main` 브랜치: 풀 리퀘스트와 CI(Windows, Python 3.11~3.14) 통과가 있어야 병합됩니다. 강제 푸시와 삭제는 막혀 있습니다.
- 릴리스 태그: 수정·삭제·강제 푸시가 막혀 있고, 게시된 릴리스는 변경할 수 없습니다(immutable releases).
- GitHub Actions: GitHub가 만든 액션만 허용하고, 액션은 커밋 SHA로 고정합니다. 워크플로 토큰은 읽기 전용이며, 외부 기여자의 PR 워크플로는 관리자 승인 후에만 실행됩니다.
- 자동 점검: CodeQL 코드 스캔, 비밀값 스캔과 푸시 차단, Dependabot 보안 알림·업데이트.
- 저장소에는 비밀값(토큰, 키), 개인 데이터, 서드파티 바이너리를 넣지 않습니다.