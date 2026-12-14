# Codex 개인 안드로이드 폰 제어 설치 패키지

Windows x64용입니다. USB와 같은 신뢰 네트워크의 Wi-Fi를 별도로 선택해 제어합니다. 외부망·LTE 상시 제어, 잠금 해제 우회, 자동 메시지 발송은 구성하지 않습니다.

## 다른 PC에 설치

1. ZIP을 새 폴더에 압축 해제합니다. ZIP SHA-256을 전달받은 값과 대조합니다. 내부 체크섬은 손상 탐지용이며 신뢰할 수 없는 배포자를 인증하지는 않습니다.
2. 새 PC의 Codex에 `CODEX-INSTALL.md`를 읽고 설치하라고 요청하거나, 설치 파일을 검토한 뒤 `install.cmd`를 실행합니다.
3. 설치 기본 위치는 `%LOCALAPPDATA%\CodexPhoneControl`입니다. 유선·Wi-Fi 스킬과 phone-harness 통합 스킬은 현재 사용자의 `.codex\skills`에 등록합니다. 통합 스킬은 본인 폰과 전송 방식을 고정하도록 보강했으며, 공식 원본 지침은 비활성 참고 문서로 보존합니다. 기존 같은 이름의 파일은 설치 디렉터리의 `backups`에 복사한 후 갱신합니다. Codex가 새 스킬을 인식하지 못하면 앱을 재시작합니다.
4. Python 3.12 다운로드에 인터넷이 필요할 수 있습니다. uv와 scrcpy는 공식 파일을 패키지에 포함하고 해시를 대조합니다. 기본 설치는 개인 폰용 CLI입니다. 게시글의 클라우드 전용 MCP까지 설치하려면 PowerShell에서 `install.ps1 -IncludeCloudMcp`를 사용합니다. 이 선택은 해시 고정 의존성을 다운로드하지만 로그인·클라우드 기기 실행·서버 등록은 하지 않습니다.

사전 검증만 하려면 다음 명령을 사용합니다.

```powershell
& '.\install.ps1' -ValidateOnly
```

기존 사용자 경로나 인증 파일을 다른 PC로 복사하지 않습니다. 새 PC에서는 본인의 Codex 로그인과 폰 디버깅 승인을 별도로 처리합니다. ADB 개인키, 클라우드 로그인, 폰 식별자, 캡처, 로그는 이 ZIP에 포함하지 않습니다.

`-InstallRoot`와 `-SkillRoot`를 지정한 설치도 지원합니다. 실제 설치 위치는 각 설치된 스킬의 `references/install-location.json`에 로컬로 기록됩니다. 이 파일은 다른 PC로 배포하지 않으며 ZIP 빌더가 제외합니다. 스킬은 이 포인터를 먼저 읽고 다른 기본 설치본을 임의로 사용하지 않습니다. 파이썬 API를 직접 사용할 때는 새 프로세스에서 `Controller.bind()`를 먼저 호출해야 하며, 이미 불러온 phone-harness backend 재사용은 거부합니다.

## USB 사용

폰에서 개발자 옵션의 USB 디버깅을 켜고 데이터 케이블로 연결한 뒤 신뢰 승인과 잠금 해제를 직접 수행합니다.

```powershell
$kit = Join-Path $env:LOCALAPPDATA 'CodexPhoneControl'
& (Join-Path $kit 'phone-control.ps1') -Mode usb -Action Status
```

목록에서 본인 폰의 USB 식별자를 확인합니다. 이미 본인 소유로 확인된 그 USB 기기에 한해서 `tools\scrcpy-win64-v5.0.1\adb.exe -s '<USB_SERIAL>' shell getprop ro.serialno`로 하드웨어 식별자를 확인할 수 있습니다. 아래 두 예시 값은 실제로 확인한 값으로 바꿉니다.

```powershell
& (Join-Path $kit 'phone-control.ps1') -Mode usb -Action Verify -Serial '<USB_SERIAL>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Interact
& (Join-Path $kit 'phone-control.ps1') -Mode usb -Action Mirror -Serial '<USB_SERIAL>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Background
```

## USB 없이 Wi-Fi 사용

Android 11 이상에서 PC와 폰을 동일한 신뢰 네트워크에 연결합니다. PC가 같은 공유기의 유선 LAN에 있고 폰이 Wi-Fi에 있는 구성도 네트워크에서 서로 접근할 수 있어야 합니다. 게스트망·단말 간 차단·회사 보안 정책으로 연결이 안 될 수 있습니다. 이를 해결하기 위해 방화벽을 무조건 열지 않습니다.

1. 폰에서 개발자 옵션의 무선 디버깅을 켜고 네트워크를 직접 승인합니다.
2. 페어링 코드로 기기 페어링 화면에 나온 **페어링용 IP:포트**를 사용합니다. 일회성 코드는 터미널에 직접 입력합니다. PIN·비밀번호·OTP를 입력하지 마세요.

```powershell
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Pair -Endpoint '<PRIVATE_IP:PAIR_PORT>'
```

3. 무선 디버깅 기본 화면에 나온 **연결용 IP:포트**로 연결합니다. 두 포트가 다를 수 있습니다. 이미 이 PC가 신뢰된 경우에는 불필요한 재페어링 없이 연결할 수 있습니다.

```powershell
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Discover
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Connect -Endpoint '<PRIVATE_IP:CONNECT_PORT>'
```

4. 본인 폰으로 승인·확인된 연결에 한해 위와 같은 `getprop ro.serialno` 조회로 하드웨어 식별자를 확인합니다. PC마다 키를 새로 만들고 페어링합니다. 기존 PC의 ADB 개인키를 옮기지 않습니다.
5. USB를 분리하고 폰 잠금을 직접 푼 뒤, 무선 주소와 확인한 하드웨어 식별자를 명시해 테스트합니다.

```powershell
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Verify -Serial '<PRIVATE_IP:CONNECT_PORT>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Interact
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Mirror -Serial '<PRIVATE_IP:CONNECT_PORT>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Background
```

`device` 연결 상태와 실제 화면 조작 성공은 다릅니다. 스크롤 결과가 바뀌었는지 확인해야 합니다. `-Capture`를 추가하면 개인 캡처가 설치 디렉터리의 `private-proof`에 저장되며, 결과를 직접 열어 확인합니다. 민감한 화면을 불필요하게 수집하지 않습니다. 자동 잠금이 걸리면 도구는 중단합니다. 사용자에게 직접 잠금 해제를 요청하고, 무단으로 제한 시간을 늘리거나 잠금 유지 방지를 켜지 않습니다.

동적 포트는 재부팅·네트워크 변경 후 달라질 수 있습니다. 이전 주소로 실패하면 현재 폰 화면 또는 해당 폰의 TLS mDNS 광고를 확인합니다. 공인 주소, 루프백, 링크 로컬, 기존 5555 포트는 이 도구가 거부합니다.

## Codex 스킬과 회고

- `$phone-control-usb`: 유선 연결만 사용하며 무선이나 다른 폰으로 자동 대체하지 않습니다.
- `$phone-control-wifi`: 승인된 무선 연결만 사용하며 USB 성공을 Wi-Fi 성공으로 보고하지 않습니다.
- 두 스킬에는 현재 전송 방식·실제 성공 증거·안전 경계·남은 문제를 정리하는 Reflect 절차가 있습니다. 일반 세션 회고용 `$reflect`가 이미 있으면 함께 사용할 수 있지만 이 패키지는 그 스킬을 덮어쓰지 않습니다.

```powershell
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Reflect -Serial '<PRIVATE_IP:CONNECT_PORT>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>'
```

Reflect는 읽기 전용 상태 점검이지 실제 앱 조작 성공을 증명하는 기능은 아닙니다. 폰이 없거나 잠긴 경우에는 추가 시도 대신 이미 모은 증거만 정리합니다.

## 안전과 종료

음성·녹화·클립보드 자동 동기화는 미러링 기본 옵션에서 사용하지 않습니다. 통계는 환경변수와 설치 전용 저장 설정에서 차단합니다. 폰 화면을 AI가 읽으면 그 내용이 대화 서비스에 전달될 수 있어 완전한 오프라인 운용과 같지는 않습니다. 메시지 전송·결제·삭제·설정 변경은 해당 사용자 지시가 있어야 합니다.

미러링 창을 닫으면 영상 세션이 끝납니다. 무선 연결 종료는 `-Mode wifi -Action Disconnect -Endpoint '<현재 연결 주소>'`입니다. 이는 저장된 신뢰를 삭제하지는 않습니다. 완전한 해제는 폰에서 무선 디버깅을 끄거나 해당 PC를 잊기 처리합니다. `adb tcpip 5555`, 공인망 ADB, 포트포워딩, 루팅, 출처 불명의 키보드 APK는 사용하지 않습니다. 한글 입력은 폰의 IME 설정에 따라 달라지며 이 패키지의 화면·스크롤 시험이 한글 입력까지 검증하지는 않습니다.

## 재현·검증과 배포 범위

`tests`의 단위 테스트와 설치 스크립트 구문 검사를 실행합니다. `build_package.py --output '<새 ZIP 경로>'`는 허용된 공개 파일만 묶고 체크섬을 재생성합니다. ZIP 안에는 실행 환경·개인 상태가 아니라 원본 배포 파일과 소스 휠만 포함합니다. 전체 설치는 다른 경로와 분리된 스킬 디렉터리로 검증할 수 있지만, 이것이 다른 물리 PC의 드라이버·보안 정책까지 시험했다는 뜻은 아닙니다.

공식 근거: https://developer.android.com/tools/adb, https://github.com/Genymobile/scrcpy, https://github.com/phone-harness/phone-harness, https://github.com/phone-harness/mcp, https://developers.openai.com/codex/skills/ .
