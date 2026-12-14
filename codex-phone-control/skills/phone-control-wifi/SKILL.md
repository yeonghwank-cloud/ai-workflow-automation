---
name: phone-control-wifi
description: "Use when controlling or verifying a personal Android phone over Wi-Fi without USB, including 무선 디버깅, 와이파이 폰 조작, and reflection on wireless-control tests. Not for cloud rental phones or Codex mobile access."
---

# Phone Control Wi-Fi

First read this skill's local `references/install-location.json` and use its `install_root` as `$kit` / Python `root`, including for custom installation paths. If the pointer is absent, inspect the package and install only when requested; do not silently pick a different default installation. A read-only review does not authorize installation. This skill is for Android's authenticated Wireless debugging on a trusted local network, not public ADB, VPN setup, or internet-wide control.

## Establish the exact wireless target

1. Run `phone-control.ps1 -Mode wifi -Action Discover`. A Wi-Fi endpoint or mDNS `_adb-tls-connect` service is discovery evidence, not authorization or control proof. Identify the user's own phone; never infer ownership from an ARP address.
2. If needed, the user enables Wireless debugging and approves the trusted network. Pair using the exact private endpoint displayed by the phone. Enter the short-lived pairing code in the local terminal; never store it, include it in a package, or confuse it with a PIN/OTP. Each PC establishes its own trust. Do not copy `.android/adbkey` between PCs.
3. Pairing and connection use different ports. Read the current connection endpoint, then use `-Mode wifi -Action Connect -Endpoint '<PRIVATE_IP:CONNECT_PORT>'`. Existing trust may already permit connection; do not demand unnecessary re-pairing when an exact matching device is authorized.
4. For status, verify, mirror, and app operations, specify both `-Serial '<CURRENT_WIFI_ENDPOINT>'` and `-ExpectedDevice '<KNOWN_HARDWARE_SERIAL>'`. Confirm `device` and a matching hardware identity. Never silently use a ready USB phone or another wireless phone when the selected wireless target is offline or missing.

## Prove wireless operation

```powershell
# Set $kit from this skill's references/install-location.json first.
& (Join-Path $kit 'phone-control.ps1') -Mode wifi -Action Verify -Serial '<CURRENT_WIFI_ENDPOINT>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Interact
```

`Verify -Interact` opens Display settings and compares visible text before and after scrolling without selecting settings. Report navigation, screen reading, and observed scroll change separately, using the controller's verified-step evidence when a later step fails. Record which transport was pinned. If USB remains connected, this may prove explicitly selected Wi-Fi control but does not prove a physically unplugged test; state that distinction. A default doctor pass, successful connect, or process start is not interactive proof. A screenshot is optional (`-Capture`), private, and must be opened before visual claims.

For the user's actual phone task, import `Controller` from installed `phone_control.py`, using the installation's `.venv\Scripts\python.exe`. Resolve `root` from this skill's local install-location file, add it to `sys.path`, and call `Controller(root, 'wifi', endpoint, expected).bind()`. Use a fresh Python process and bind before importing phone-harness helpers; reuse of a loaded backend is rejected. Read the installed `phone-harness` integration skill for unfamiliar helpers. Observe current UI targets and verify outcomes; do not replace the user's task with a demo.

## Stop conditions and reflection

On lock, stop and request direct user unlocking. Never enter a PIN. Do not change timeout or keep the phone awake without specific consent. Do not use `adb tcpip 5555`, `adb -a`, port forwarding, broad scans, firewall openings, cloud fallback, or automatic new device selection. Sending, purchases, deletion, and settings changes need the user's actual instruction.

When the same target is available, `-Action Reflect` performs read-only transport/status checks with the same explicit serial and hardware identity. Read-only does not mean offline: it queries the device over ADB, so skip it when the user prohibits device/network access. If binding failed or the phone locked, reflect from existing evidence instead of retrying. Summarize the requested task, exact verified transport, observed result, privacy boundaries, and remaining uncertainty. Apply only evidence-backed reusable improvements within the requested edit scope. Do not auto-send reports or install persistent automation. Disconnect the exact endpoint when requested; disabling Wireless debugging or forgetting the PC is the user's explicit revocation choice.
