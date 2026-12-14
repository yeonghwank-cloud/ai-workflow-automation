# workwiki

여러 AI 에이전트(Claude Code·Codex·Antigravity·Gemini CLI·Hermes Agent)와 나눈 작업 대화를 Obsidian 볼트에 모아, 영역 > 프로젝트로 정리된 작업 기억 위키로 만드는 도구입니다.

- **수집** (`collect`, 30분마다): 각 에이전트의 로컬 대화 기록을 읽기만 해서 `raw/sessions/`에 마크다운으로 저장합니다. LLM을 쓰지 않고, API 키 형태의 문자열은 가립니다. 민감 규칙에 걸린 세션은 원문 없이 날짜·링크만 남깁니다.
- **정리** (`compile`, 매일 23:30): 새 원본을 헤드리스 Claude Code(`claude -p`)에 넘겨 `wiki/`의 프로젝트·노하우·일지 페이지로 반영합니다. 정리 단계의 도구는 읽기·쓰기만 허용하고 셸·웹·MCP는 막습니다.
- **점검** (`lint`): 깨진 링크, 고아 페이지, frontmatter 누락을 찾습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `workwiki.py` | CLI 본체 (Python 표준 라이브러리만 사용) |
| `config.example.json` | 설정 예시. `config.json`으로 복사해 영역·민감 규칙을 고친다 |
| `AGENTS.example.md` | 볼트 운영 규칙 예시. 볼트 루트에 `AGENTS.md`로 둔다 |
| `정리절차.md` | 원본을 위키에 반영하는 단계와 페이지 양식 |
| `prompts/compile.md` | 야간 정리 때 Claude Code에 주는 프롬프트 |
| `empty-mcp.json` | 정리 단계에서 MCP 서버를 쓰지 않게 하는 빈 설정 |
| `install-tasks.ps1` | Windows 작업 스케줄러 등록 (30분 수집, 23:30 야간 정리) |
| `skill/work-wiki/SKILL.md` | 에이전트가 위키를 조회·저장할 때 쓰는 스킬 |

## 설치 (Windows)

1. Obsidian 볼트 폴더를 만들고, 이 폴더의 파일을 `<볼트>\_system\`에 복사합니다.
2. `AGENTS.example.md`를 `<볼트>\AGENTS.md`로 옮기고, `config.example.json`을 `config.json`으로 복사해 영역과 민감 규칙을 고칩니다.
3. 수집을 한 번 실행해 봅니다: `py -3 "<볼트>\_system\workwiki.py" collect`
4. 자동 실행을 등록합니다: `powershell -ExecutionPolicy Bypass -File "<볼트>\_system\install-tasks.ps1"`
5. 에이전트에서 쓰려면 `skill/work-wiki/`를 에이전트의 스킬 폴더(예: `~/.claude/skills/`)에 복사하고, 볼트 경로를 적어 넣습니다.

명령: `workwiki status | collect | pending | compile | mark <raw> | search <키워드> | lint`

## 주의

- 정리 단계는 Claude Code CLI와 그 로그인이 필요하며 사용량이 듭니다.
- 수집된 `raw/`, `wiki/`, `_system/state/`, `_system/config.json`에는 개인 대화와 설정이 들어 있습니다. 공개 저장소에 올리지 마세요.
