# phonelink-mcp

Windows **휴대폰과 연결(Phone Link)** 로 안드로이드 휴대폰의 문자·알림·사진을 Aside(또는 다른 MCP 클라이언트)가 다루게 해 주는 로컬 MCP 서버입니다.
Python 표준 라이브러리만 씁니다.

- **읽기**: Phone Link의 SQLite 데이터베이스를 읽기 전용으로 엽니다.
- **보내기·고화질 받기·삭제**: `phonelink_ui.ps1` 이 Phone Link 창을 UI Automation(AutomationId·패턴)으로 조작합니다. 창이 최소화돼 있으면 포커스 없이 잠깐 표시했다가 다시 최소화하며, 마우스·키보드는 쓰지 않습니다(받는 사람 확정용 Enter는 창 내부 입력 창에 메시지로 보냄).

## 도구

| 도구 | 하는 일 |
|---|---|
| `phone_status` | 동기화 상태, 메시지 보관 기간, 사진·알림 수 |
| `list_conversations(limit, unread_only, query)` | 문자 대화 목록(연락처 이름, 마지막 시각, 안 읽은 수, 미리보기) |
| `read_conversation(target, limit, days)` | 한 상대(이름 또는 번호)의 SMS·MMS·채팅+ 문자를 시간순으로 |
| `recent_messages(days, limit, include_sent)` | 최근 N일 문자 전체를 대화별로 — 문자 정리용 |
| `search_messages(query, days, limit)` | 문자 내용 검색 |
| `list_notifications(limit)` | 휴대폰 앱 알림 |
| `photo_summary(group_by, days)` | 사진을 일/월별 장수·용량으로 요약 |
| `list_photos(days, date_from, date_to, limit, offset)` | 사진 목록(id, 촬영 시각, 파일명, 해상도, 크기, PC 보관 상태) |
| `get_photo(photo_id)` | 사진 한 장(이미지) |
| `get_attachment(part_id)` | 문자(MMS) 첨부 사진(이미지) |
| `export_photos(folder, days, date_from, date_to, ids, group_by)` | 사진을 PC 폴더에 월/일별로 저장 + `사진목록.csv`(엑셀용 UTF-8 BOM) |
| `fetch_photo(photo_id)` | Phone Link 보기 화면에서 사진을 열어 약 2000px 고화질 사본을 받고 이미지로 돌려줌(DB `media` 에 저장됨) |
| `send_message(to, text)` | 문자(SMS) 보내기 — 받는 사람 1명. 확정된 받는 사람·입력란 내용을 확인한 뒤에만 보내기 버튼을 누름 |
| `delete_photo(photo_id, confirm)` | 휴대폰에서 사진 삭제. `confirm=true` 가 아니면 거부, 확인 창 버튼 이름이 '삭제'가 아니면 취소 |

### 화면 자동화가 쓰는 Phone Link 요소 (1.25072.81 기준)

| 기능 | AutomationId / 이름 |
|---|---|
| 탭 | `MessagingNodeAutomationId`, `MediaNodeAutomationId` |
| 새 메시지 | `NewMessageButton` → 이름 `받는 사람` Edit(번호 입력 후 Enter로 확정) → `InputTextBox`(이름에 "<번호> 님과의 대화") → `SendMessageButton` |
| 사진 | `PhotoScrollViewer` 안 항목 이름 = 파일명(가상화돼 스크롤로 찾음) → 보기 화면 `AppBarDeleteButton`, `GallerySaveAsButton`, `사진으로 돌아가기` |
| 삭제 확인 | ContentDialog `PrimaryButton`(이름 '삭제'), 첫 사용 시 `DeletePhotosPermissionDialog`(휴대폰에서 권한 허용) |

받는 사람을 확정하면 기존 대화가 있는 번호는 그 대화 화면으로 바뀌면서 입력란이 새로 만들어집니다. 그래서 입력란 이름의 번호로 받는 사람을 다시 확인합니다.

기본 내보내기 폴더: `%USERPROFILE%\Pictures\휴대폰 사진 정리\`

## 공식 제품이 아닙니다 · 안전 원칙

- Microsoft와 관계없는 비공식 개인 도구입니다. "Phone Link/휴대폰과 연결"은 Microsoft의 상표입니다.
- **본인 PC에 이미 동기화된 본인 휴대폰 데이터만** 읽습니다. 데이터베이스는 읽기 전용으로 열고, 네트워크로 아무것도 보내지 않습니다.
- 화면 조작은 Windows UI Automation(접근성 API)만 씁니다. 앱 파일을 고치거나 보호 기능을 우회하지 않습니다.
- 문자 보내기는 **사용자가 지시한 받는 사람 1명**에게만 합니다. 단체·반복·광고성 발송 기능은 없고 넣지 않습니다.
- 사진 삭제는 `confirm=true` 가 없으면 거부하고, 확인 창 버튼 이름이 '삭제'가 아니면 취소합니다.

## 요구 사항

- Windows 10/11, Python 3.11 이상(표준 라이브러리만 사용)
- 휴대폰과 연결(Phone Link) 앱에 안드로이드 휴대폰이 연결되어 있어야 합니다.

## 설치

### 아무 MCP 클라이언트 (stdio)

```json
{
  "mcpServers": {
    "phonelink": {
      "command": "python",
      "args": ["-X", "utf8", "<이 폴더>/phonelink_mcp.py"],
      "env": { "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8" }
    }
  }
}
```

점검: `python phonelink_mcp.py --check` (동기화 상태만 출력하고 끝냅니다)

### Aside

Aside 앱이 켜져 있는 상태에서:

```powershell
python register_aside.py            # 등록(도구 목록 새로 읽음)
python register_aside.py --remove   # 제거
```

- Aside › Settings › Plugins & MCPs 에 `phonelink`(Local stdio)가 생깁니다.
- 스킬 원본은 `aside-skill/phonelink/SKILL.md` 입니다.
- 서버 코드를 고친 뒤에는 `register_aside.py` 를 다시 실행하고, 실행 중인 `python … phonelink_mcp.py` 프로세스를 끝내면 다음 대화부터 새 코드로 뜹니다.

### Codex

`register_codex.py`는 Codex `config.toml`, `AGENTS.md`, `skills/phonelink/SKILL.md`만 추가·갱신하고,
기존 파일은 `.bak-before-phonelink-<시각>`으로 백업합니다. 다른 MCP·모델·전역 승인 설정은 유지하며,
이미 다른 `phonelink` 설정이 있으면 덮어쓰지 않고 중단합니다. 재실행해도 같은 구성은 바꾸지 않습니다.

```powershell
$env:PYTHONUTF8 = '1'
python -X utf8 .\register_codex.py --dry-run   # 바뀔 내용만 보기
python -X utf8 .\register_codex.py
python -X utf8 .\verify_codex.py
```

검증 스크립트는 등록된 실행 경로로 MCP를 시작해 초기화·14개 도구 검색과 6개 읽기 전용 조회를 확인합니다.
문자·알림 본문, 연락처, 사진 파일명은 출력하지 않으며, 발송·삭제·내보내기·앱 화면 조작은 하지 않습니다.

Codex에는 `default_tools_approval_mode="writes"`를 적용하고 문자 발송과 사진 삭제는 도구별 `prompt`로 지정합니다.
Codex 스킬 원본은 `codex-skill/phonelink/SKILL.md`입니다. `phone_status`는 PC 캐시 상태이지 실시간 연결 검사가 아니며,
사진 결과의 "원본" 표시는 원본 해상도를 보장하지 않습니다.

## 테스트

휴대폰이나 Phone Link 없이 돌아가는 오프라인 테스트입니다. 가짜 SQLite 데이터베이스를 임시 폴더에 만들어 읽기 도구와 MCP 프로토콜을 검사합니다.

```powershell
cd phonelink-mcp
python -m unittest discover -s tests -v
```

## 데이터 위치와 한계

- `%LOCALAPPDATA%\Packages\Microsoft.YourPhone_8wekyb3d8bbwe\LocalCache\Indexed\<기기 GUID>\System\Database\`
  - `phone.db`(대화·SMS·MMS·채팅+), `contacts.db`, `photos.db`, `notifications.db`. 시각은 FILETIME(UTC).
  - 기기 폴더가 여러 개면 가장 최근에 갱신된 것을 씁니다.
- **문자 내용은 최근 약 30일치만** PC에 있습니다(대화 목록은 더 오래된 것도 있음).
- **사진은 최근 2,000장까지**입니다. PC에는 사진 탭에서 표시된 사진의 384×512 미리보기가, `fetch_photo` 로 연 사진은 약 2000px 사본이 저장됩니다. 원본 해상도는 앱의 '다른 이름으로 저장'으로만 받을 수 있습니다(미구현).
- 휴대폰에 따라 처음 한 번 사진 삭제 권한 허용이 필요할 수 있습니다.
- `fetch_photo` 는 휴대폰이 사본을 보내야 해서, 휴대폰이 절전 중이면 보기 화면이 "사용자 장치에서 동기화 중"에서 멈출 수 있습니다. 30초 안에 안 오면 미리보기를 대신 돌려줍니다.
- 문자 보내기는 1명에게 SMS만(단체·사진 첨부 미구현). 화면 조작 중에는 Phone Link 창을 직접 만지지 마세요.
- **문자 삭제는 Phone Link 앱 화면에 기능이 없습니다.** Microsoft·Samsung 안내도 "휴대폰에서 삭제"입니다. 스킬은 삭제 요청 시 지울 목록을 정리하고 휴대폰에서 지우도록 안내합니다.
- 일부 MMS 제목은 Phone Link가 UTF-8을 Latin-1로 저장해 깨져 있어, 읽을 때 복원합니다.

## 라이선스

MIT. 저장소 루트의 [LICENSE](../LICENSE)를 보세요.
