# payload (저장소에 포함하지 않음)

설치 패키지를 만들 때 필요한 서드파티 파일입니다. 라이선스와 용량 때문에 저장소에는 넣지 않습니다.
아래 파일을 **공식 배포처에서** 받아 이 폴더에 정확한 이름으로 둡니다.

| 파일 이름 | 받는 곳 | SHA-256 (install.ps1이 검증) |
|---|---|---|
| `scrcpy-win64-v5.0.1.zip` | https://github.com/Genymobile/scrcpy/releases/tag/v5.0.1 | `b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5` |
| `uv-x86_64-pc-windows-msvc-0.13.7.zip` | https://github.com/astral-sh/uv/releases/tag/0.13.7 의 `uv-x86_64-pc-windows-msvc.zip` (이름에 `-0.13.7` 추가) | `0cdc5b38fe5a8168ed6a25814f5ba43c21d313dd3187314fccb37b7cec46e021` |
| `phone_harness-0.3.3-py3-none-any.whl` | https://github.com/phone-harness/phone-harness 커밋 `792632fb23a8bfe46ec404b32d77f51b34aa1c00` 에서 빌드 | 빌드 결과에 따라 다름 |
| `phone_harness_mcp-0.1.0-py3-none-any.whl` | https://github.com/phone-harness/mcp 커밋 `b0572ff90388c8e62e17fe08484a072eb594ccf6` 에서 빌드 (선택, 클라우드 전용) | 빌드 결과에 따라 다름 |

휠 빌드 예:

```powershell
git clone https://github.com/phone-harness/phone-harness.git
cd phone-harness; git checkout 792632fb23a8bfe46ec404b32d77f51b34aa1c00
python -m pip wheel --no-deps -w <이 폴더> .
```

`cloud-requirements.txt`는 선택 설치(`install.ps1 -IncludeCloudMcp`)용 해시 고정 의존성 목록이라 저장소에 포함합니다.
파일을 모두 두었으면 상위 폴더에서 `python build_package.py --output ..\CodexPhoneControl-local.zip`을 실행합니다.