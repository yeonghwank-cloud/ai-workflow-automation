---
name: phone-control-usb
description: "Use when controlling or verifying a personal Android phone over a USB cable, including 유선 폰 조작 and USB 디버깅, especially when wireless devices are also connected. Not for Wi-Fi-only control or Windows Phone Link."
---

# Phone Control USB

First read this skill's local `references/install-location.json` and use its `install_root` as `$kit` / Python `root`. This pointer is created by the installer, including for custom install paths. If absent, inspect the supplied package and install only when requested; do not silently substitute a default installation. Never reuse another PC's username or ADB keys. The package guide describes installation; the scripts' `--help` describes exact arguments.

## Bind the physical phone

1. Run the installed `phone-control.ps1 -Mode usb -Action Status` to enumerate devices. Confirm the user's own USB phone and its hardware serial; a model name alone is not identity.
2. Pass both `-Serial <USB_SERIAL>` and `-ExpectedDevice <KNOWN_HARDWARE_SERIAL>` for status, verify, mirror, or actual phone operations. `device` is authorized; `offline`, `unauthorized`, absent, or Wi-Fi transport is not usable USB proof.
3. If the requested USB phone is missing, stop. Never choose another ready phone or fall back to Wi-Fi. Physical connection and Android trust prompts require the user.

Example, after replacing both sample identifiers with the confirmed phone:

```powershell
# Set $kit from this skill's references/install-location.json first.
& (Join-Path $kit 'phone-control.ps1') -Mode usb -Action Verify -Serial '<USB_SERIAL>' -ExpectedDevice '<KNOWN_HARDWARE_SERIAL>' -Interact
```

`Verify -Interact` opens Display settings and compares screen text before/after a scroll without selecting settings. It is a control test, not the user's requested app task. `-Capture` is optional: it saves private evidence which must be inspected before visual claims. Do not capture private app content merely for proof.

## Operate safely

For a requested phone task, use `Controller(root, 'usb', serial, expected).bind()` from installed `phone_control.py` with the installation's `.venv\Scripts\python.exe`. Resolve `root` from the local install-location file and add it to the script's `sys.path` before importing `phone_control`. Use a fresh Python process and bind before importing phone-harness helpers; a previously loaded backend is rejected. Binding returns the official helpers with explicit transport, identity, isolated state, and telemetry disabled. Read the installed `phone-harness` integration skill for unfamiliar helpers. Observe the current screen before choosing a target, then verify the requested outcome. Do not assume an earlier screen remains current.

On `locked`, stop and request direct user unlocking. Never enter a PIN; the user always unlocks the phone directly. Do not change lock timeout or enable a keep-awake session without specific consent. Read-only status does not establish that a tap worked. Sending, purchasing, deletion, or settings changes require the user's actual instruction. Closing Recents does not prove foreground services stopped.

## Reflect after the task

When the target remains available, run the controller's read-only `Reflect` action with the same target. If binding failed or the phone locked, use already collected evidence instead of retrying or contacting another target. Summarize the requested task, verified USB evidence, observed result, safety boundaries, and remaining uncertainty. Base any documentation correction on actual evidence. Do not auto-send reports, edit global settings, or create background automation. Keep serials, keys, screenshots, and logs out of portable packages. Only update a reusable rule when a demonstrated failure justifies it.
