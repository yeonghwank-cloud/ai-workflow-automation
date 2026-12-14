---
name: phone-harness
description: "Use when the official Phone Harness helpers are needed for a personal Android task in the Windows CodexPhoneControl kit, after choosing USB or Wi-Fi. Not for cloud phone rental or automatic transport selection."
---

# Phone Harness — local integration

This is the kit's local integration policy, not an unchanged copy of the upstream skill. The original helper reference is preserved in [references/upstream-phone-harness.md](references/upstream-phone-harness.md).

## Choose and bind first

Use the installed `phone-control-usb` or `phone-control-wifi` skill according to the user's requested transport. Read this skill's local `references/install-location.json` and use its `install_root`; do not substitute a default installation when a custom path is recorded.

Start a fresh Python process with that installation's `.venv/Scripts/python.exe`. Add the install root to `sys.path`, import `Controller` from `phone_control`, and call `Controller(root, mode, serial, expected_hardware_serial).bind()` **before importing phone-harness helpers**. The returned helpers are the sole target-bound entry point for this integration. A loaded backend is rejected rather than rebound. Keep the requested transport and verified phone identity fixed.

Do not execute bare `phone-harness` examples, automatic device-selection helpers, cloud fallback, or cloud start commands from the upstream reference. Read that reference only for helper semantics after binding. It is documentation, not permission to bypass this integration. An explicit cloud-phone request is a separate workflow and account authorization, not an automatic substitute for the personal phone.

## Operate and verify

Use the bound helpers for the user's actual task. Inspect current screen targets and verify their observed effects. Distinguish network authorization, navigation, screen reading, and actual input/scroll outcomes. A prior screenshot is not current target evidence. Print only task-relevant results; upstream exceptions may contain private screen text.

On lock or missing/offline target, stop and request the required user action. Never enter a PIN or use another phone/transport to make a test pass. Do not change timeout or keep the screen awake without specific consent. External sending, purchasing, deletion, and settings changes require the user's actual instruction.

For reflection, use verified evidence and the selected transport skill's Reflect procedure. Do not query again after a lock/missing-target stop solely to produce a summary. Keep keys, short-lived pairing codes, device profiles, private captures, and logs out of distribution.
