---
name: work-wiki
description: 사용자의 에이전트 작업 기억 위키(옵시디언 「작업위키」)를 조회하고 저장한다. Use when 이전 작업을 이어가거나 "전에 했던/그때 그 작업"을 찾을 때, 사용자가 "위키에 저장/기억해"라고 할 때, 작업위키 정리·상태·점검이나 작업 일지·이력을 물을 때.
---

# 작업위키

Claude Code·Codex·Antigravity·Gemini CLI·Hermes와 한 작업이 영역 > 프로젝트로 정리된 옵시디언 볼트다.

- 볼트: `<볼트 경로>` (workwiki 파일은 볼트의 `_system/`에 둔다)
- 운영 규칙: 볼트의 `AGENTS.md` — 쓰기 전에 읽는다.
- 명령: `workwiki` (PATH에 있음. 없으면 `py -3 "<볼트 경로>\_system\workwiki.py"`)

## 찾기

1. `wiki/index.md`에서 관련 프로젝트·노하우를 고른다. 못 찾으면 `workwiki search <키워드>`, 원본까지는 `--raw`.
2. 정본 페이지를 읽고, 세부는 페이지의 `원본` 링크(raw 세션)를 따라간다.
3. 근거 페이지를 밝혀 답한다. 위키에 없으면 없다고 말한다.

## 지금 세션 저장

야간 정리(매일 23:30)를 기다리지 않고 바로 반영할 때:

1. `workwiki collect --agent <claude|codex|antigravity|gemini>` — 자기 에이전트 이름으로.
2. `workwiki pending`에서 이 세션의 raw 파일을 찾는다 (시작 시각·제목으로).
3. 볼트의 `_system/정리절차.md`를 읽고 그 raw 하나에 단계를 적용한다. 쓰기는 `wiki/` 안에서만.
4. `workwiki mark "<raw 경로>"`로 반영 완료를 표시한다.
5. 바뀐 페이지를 사용자에게 알려 준다.

볼트에 직접 쓸 수 없는 환경이면 3~4단계 대신 `workwiki compile --only "<raw 경로>"` (헤드리스 Claude가 반영).

## 운영

| 할 일 | 방법 |
|---|---|
| 현황 | `workwiki status` |
| 밀린 정리 즉시 실행 | `workwiki compile` (배치 크기 `--batch`, 미리보기 `--dry-run`) |
| 점검 | `workwiki lint` → `_system/state/lint.md` |
| 실행 기록·오류 | `_system/state/workwiki.log`, `_system/state/compile-history.jsonl` |
| 영역·민감 규칙·제외 경로·모델 | `_system/config.json` (영역을 바꾸면 `AGENTS.md` 표도) |
| 자동 실행 | 작업 스케줄러 `작업위키-수집`(30분), `작업위키-야간정리`(23:30) |

`config.json`의 `sensitive` 규칙에 걸린 민감 세션은 이 위키에 날짜·링크만 남는다. 내용은 규칙의 `link`가 가리키는 곳에서 찾는다.
