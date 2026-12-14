# Distribution sources

- Phone Harness CLI 0.3.3, MIT, reviewed commit `792632fb23a8bfe46ec404b32d77f51b34aa1c00`: https://github.com/phone-harness/phone-harness . The included wheel was built from this reviewed source.
- Phone Harness MCP 0.1.0, MIT, reviewed commit `b0572ff90388c8e62e17fe08484a072eb594ccf6`: https://github.com/phone-harness/mcp . Included as an optional cloud-only component; not enabled by default. The included wheel was built from reviewed source.
- scrcpy 5.0.1, original Windows x64 release ZIP and its bundled license: https://github.com/Genymobile/scrcpy/releases/tag/v5.0.1 . The original archive includes ADB and related libraries; preserve the archive and license notices when redistributing.
- uv 0.13.7, original Windows x64 release ZIP; dual MIT/Apache-2.0 license copies included: https://github.com/astral-sh/uv/releases/tag/0.13.7 .
- Optional Python dependencies are listed with version and hash pins in `payload/cloud-requirements.txt`; their individual package licenses remain applicable when downloaded/installed.

This kit adds local installation and transport-selection scripts. It does not grant additional rights to the upstream projects or account services. No cloud subscription or phone trust credential is included.
