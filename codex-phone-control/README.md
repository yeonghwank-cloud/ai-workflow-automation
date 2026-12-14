# codex-phone-control

Codex가 **본인 안드로이드 휴대폰 1대**를 USB 또는 같은 신뢰 네트워크의 Wi-Fi로 제어하도록 돕는 Windows x64용 설치 키트와 Codex 스킬입니다.
전송 방식(USB/Wi-Fi)과 기기를 매번 명시적으로 지정하게 해서, 다른 기기를 잘못 제어하는 일을 막습니다.

자세한 사용법(설치, USB 사용, Wi-Fi 페어링, 문제 해결)은 [README-KO.md](README-KO.md)에 있습니다. 이 문서는 저장소 소스에서 쓰는 방법을 설명합니다.

## 하는 일 / 하지 않는 일

| 합니다 | 하지 않습니다 |
|---|---|
| USB 또는 사설망(10/8, 172.16/12, 192.168/16) Wi-Fi 기기만 선택 | 외부망·LTE 상시 제어 |
| 기기 하드웨어 식별자 대조 후 화면 미러링·조작 | 잠금 해제 우회 |
| 설치 파일과 공식 바이너리의 SHA-256 검증 | 자동 메시지 발송 구성 |
| 기존 스킬 파일을 백업한 뒤 갱신 | 로그인 정보·ADB 개인키 복사 |

## 구성

| 경로 | 내용 |
|---|---|
| `phone_control.py` | 전송 방식·기기 선택, 검증, 미러링 제어(표준 라이브러리만) |
| `phone-control.ps1` | 위 컨트롤러를 부르는 PowerShell 진입점 |
| `install.ps1`, `install.cmd` | 체크섬 검증 후 설치(`-ValidateOnly`로 검증만 가능) |
| `build_package.py` | 허용 목록 기반으로 배포 ZIP과 `SHA256SUMS.json` 생성, 개인 식별자 포함 시 중단 |
| `skills/` | Codex 스킬: `phone-control-usb`, `phone-control-wifi`, `phone-harness` |
| `licenses/` | 서드파티 라이선스와 출처(NOTICE) |
| `tests/` | 오프라인 테스트 25개 |

## 소스에서 설치 패키지 만들기

서드파티 바이너리는 저장소에 넣지 않습니다. [payload/README.md](payload/README.md)대로 공식 파일을 `payload/`에 받은 뒤:

```powershell
python build_package.py --output ..\CodexPhoneControl-local.zip
```

만든 ZIP을 새 폴더에 풀고 [README-KO.md](README-KO.md)의 "다른 PC에 설치"를 따릅니다. `install.ps1`은 scrcpy·uv 공식 파일의 해시가 맞지 않으면 설치하지 않습니다.

## 테스트

```powershell
cd codex-phone-control
python -m unittest discover -s tests -v
```

휴대폰과 바이너리 없이 실행됩니다. 기기 목록 해석, Wi-Fi 주소 허용 범위, 기기 고정, 설치 스크립트의 체크섬·경로 탈출 거부 등을 검사합니다.

## 서드파티

[phone-harness](https://github.com/phone-harness/phone-harness)(MIT), [phone-harness MCP](https://github.com/phone-harness/mcp)(MIT), [scrcpy](https://github.com/Genymobile/scrcpy)(Apache-2.0), [uv](https://github.com/astral-sh/uv)(MIT/Apache-2.0)를 사용합니다. 출처와 검토한 커밋은 [licenses/NOTICE.md](licenses/NOTICE.md)에 있습니다.
이 키트는 OpenAI·Google과 관계없는 비공식 도구입니다.

## 라이선스

이 폴더의 스크립트와 문서는 저장소 루트의 [MIT 라이선스](../LICENSE)를 따릅니다.