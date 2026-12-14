"""Explicit-transport Android controller. No cloud, unlock, or fallback device."""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
from pathlib import Path


class ControlError(ValueError):
    """A deliberate, privacy-safe controller validation error."""


def parse_devices(text):
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[1] not in {'device', 'offline', 'unauthorized', 'recovery', 'sideload'}:
            continue
        serial = parts[0]
        transport = 'wifi' if ':' in serial or '_adb-tls-' in serial else 'usb'
        rows.append({'serial': serial, 'state': parts[1], 'transport': transport})
    return rows


def select_device(rows, mode, serial):
    if mode not in {'usb', 'wifi'} or not serial:
        raise ControlError('Explicit --mode and --serial are required; no first-device fallback.')
    matches = [r for r in rows if r['serial'] == serial]
    if len(matches) != 1 or matches[0]['transport'] != mode or matches[0]['state'] != 'device':
        raise ControlError('The exact target is absent, unauthorized, offline, or on the wrong transport.')
    if mode == 'wifi' and ':' in serial:
        validate_endpoint(serial)
    return matches[0]


def validate_endpoint(value):
    match = re.fullmatch(r'(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})', value or '')
    if not match:
        raise ControlError('Use the exact private IPv4:port shown by Wireless debugging.')
    address = ipaddress.IPv4Address(match[1])
    port = int(match[2])
    allowed = any(address in ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if not allowed or not 1 <= port <= 65535 or port == 5555:
        raise ControlError('Public/loopback/link-local endpoints and legacy ADB port 5555 are rejected.')
    return value


def require_identity(actual, expected):
    if not expected or actual != expected:
        raise ControlError('Hardware identity was not explicitly supplied or did not match. No phone input sent.')


def is_distributable(relative):
    path = Path(relative)
    forbidden = {'private-proof', 'state', '.android', 'phone-data', 'agent-workspace', '__pycache__', '.venv', 'backups', '.git'}
    if any(part in forbidden for part in path.parts) or path.name.startswith('.env'):
        return False
    if path.suffix.lower() in {'.png', '.jpg', '.jpeg', '.log', '.pyc', '.sqlite', '.db', '.key', '.pem', '.p12', '.pfx', '.jks', '.keystore'} or path.name in {'adbkey', 'adbkey.pub', 'auth.json', 'profiles.json', 'ws-token.txt'}:
        return False
    allowed = {
        'phone_control.py', 'phone-control.ps1', 'install.ps1', 'install.cmd',
        'build_package.py', 'README-KO.md', 'CODEX-INSTALL.md', 'SHA256SUMS.json',
        'payload/scrcpy-win64-v5.0.1.zip',
        'payload/uv-x86_64-pc-windows-msvc-0.13.7.zip',
        'payload/phone_harness-0.3.3-py3-none-any.whl',
        'payload/phone_harness_mcp-0.1.0-py3-none-any.whl',
        'payload/cloud-requirements.txt',
        'skills/phone-control-usb/SKILL.md',
        'skills/phone-control-usb/agents/openai.yaml',
        'skills/phone-control-wifi/SKILL.md',
        'skills/phone-control-wifi/agents/openai.yaml',
        'skills/phone-harness/SKILL.md',
        'skills/phone-harness/references/upstream-phone-harness.md',
        'licenses/NOTICE.md', 'licenses/phone-harness-MIT.txt',
        'licenses/phone-harness-mcp-MIT.txt', 'licenses/scrcpy-APACHE.txt',
        'licenses/uv-MIT.txt', 'licenses/uv-APACHE.txt',
        'tests/test_phone_control.py',
    }
    return path.as_posix() in allowed


class Controller:
    def __init__(self, root, mode, serial=None, expected=None):
        self.root = Path(root).resolve()
        self.mode, self.serial, self.expected = mode, serial, expected
        self.evidence = {'mode': mode, 'identity_match': False}
        self.adb = self.root / 'tools' / 'scrcpy-win64-v5.0.1' / 'adb.exe'
        if not self.adb.is_file():
            raise ControlError('Bundled ADB is missing. Run install.ps1 first.')

    def run_adb(self, *args):
        result = subprocess.run([str(self.adb), *args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        if result.returncode:
            raise ControlError('ADB command failed. Check authorization, network, and the explicitly selected target.')
        return result.stdout

    def devices(self):
        return parse_devices(self.run_adb('devices', '-l'))

    def bind(self):
        if 'phone_harness.helpers' in sys.modules:
            raise ControlError('A phone backend is already loaded. Use a fresh Python process before binding any target.')
        select_device(self.devices(), self.mode, self.serial)
        if not self.expected:
            raise ControlError('--expected-device is required; obtain the hardware serial from your own trusted phone.')
        actual = self.run_adb('-s', self.serial, 'shell', 'getprop', 'ro.serialno').strip()
        require_identity(actual, self.expected)
        self.evidence['identity_match'] = True
        settings = {
            'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8', 'DO_NOT_TRACK': '1',
            'PHONE_HARNESS_TELEMETRY': '0', 'PHONE_HARNESS_NO_UPDATE_CHECK': '1',
            'PHONE_HARNESS_PLATFORM': 'android', 'PHONE_HARNESS_ADB': str(self.adb),
            'ANDROID_SERIAL': self.serial, 'ADB': str(self.adb),
            'PHONE_HARNESS_HOME': str(self.root / 'phone-data'),
            'PH_AGENT_WORKSPACE': str(self.root / 'agent-workspace'),
        }
        os.environ.update(settings)
        from phone_harness import helpers
        return helpers

    def status(self):
        rows = self.devices()
        if not self.serial:
            return {'mode': self.mode, 'devices': rows, 'device_control_verified': False}
        helpers = self.bind()
        return {'mode': self.mode, 'identity_match': True, 'state': helpers.connection_state(), 'device_control_verified': False}

    def verify(self, interact=False, capture=False):
        helpers = self.bind()
        state = helpers.connection_state()
        if state != 'ready':
            raise ControlError('Phone is not unlocked and ready. Unlock it yourself; no PIN or timeout changes will be attempted.')
        helpers.ensure_device()
        result = self.evidence
        result.update(state=state, interactive_test=False)
        if interact:
            helpers.shell('am start -W -a android.settings.DISPLAY_SETTINGS')
            if not helpers.wait_for_app('com.android.settings', timeout=8):
                raise ControlError('Settings navigation was not observed; no success claim is available.')
            result['navigation_observed'] = True
            before = [b['text'] for b in helpers.screen()]
            result['screen_text_read'] = True
            helpers.scroll('down', amount=0.4)
            after = [b['text'] for b in helpers.screen()]
            if before == after:
                raise ControlError('No visible change after scrolling; interactive verification failed.')
            result['scroll_observed'] = True
            helpers.scroll('up', amount=0.4)
            result.update(interactive_test=True, return_scroll_sent=True)
        if capture:
            from datetime import datetime
            proof = self.root / 'private-proof'
            proof.mkdir(parents=True, exist_ok=True)
            target = proof / f'{self.mode}-{datetime.now():%Y%m%d-%H%M%S-%f}.png'
            result['capture'] = helpers.screenshot(str(target))
        return result

    def mirror(self, background=False):
        helpers = self.bind()
        if helpers.connection_state() != 'ready':
            raise ControlError('Unlock the phone yourself before opening its mirror.')
        executable = self.adb.parent / 'scrcpy.exe'
        command = [str(executable), '-s', self.serial, '--no-audio', '--no-clipboard-autosync', '--keyboard=uhid', '--window-title', f'Android-Control-{self.mode.upper()}']
        if not background:
            subprocess.run(command, check=True, env=os.environ.copy())
            return {'mirror_closed': True, 'mode': self.mode}
        logs = self.root / 'private-proof'
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / f'mirror-{self.mode}.log').open('ab') as log:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=os.environ.copy(), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return {'mirror_started_pid': process.pid, 'mode': self.mode, 'note': 'Process start alone is not proof of a rendered window; inspect the window/log.'}


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default=str(Path(__file__).resolve().parent))
    parser.add_argument('--mode', required=True, choices=('usb', 'wifi'))
    parser.add_argument('action', choices=('status', 'discover', 'pair', 'connect', 'disconnect', 'verify', 'mirror', 'reflect'))
    parser.add_argument('--serial')
    parser.add_argument('--expected-device')
    parser.add_argument('--endpoint')
    parser.add_argument('--interact', action='store_true')
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--background', action='store_true')
    return parser


def main(argv=None):
    args = make_parser().parse_args(argv)
    control = None
    try:
        control = Controller(args.root, args.mode, args.serial, args.expected_device)
        if args.action in {'pair', 'connect', 'disconnect'}:
            if args.mode != 'wifi':
                raise ControlError('Pair/connect/disconnect are Wi-Fi operations only.')
            endpoint = validate_endpoint(args.endpoint)
            if args.action == 'pair':
                print('Enter the temporary Wireless debugging pairing code directly here. Never enter your phone PIN.', flush=True)
                completed = subprocess.run([str(control.adb), 'pair', endpoint], timeout=120)
                if completed.returncode:
                    raise ControlError('Pairing was not successful. Obtain a fresh code from your own phone.')
                result = {'pairing_command_completed': True, 'control_verified': False}
            else:
                output = control.run_adb(args.action, endpoint)
                if args.action == 'connect' and not any(r['serial'] == endpoint and r['state'] == 'device' for r in control.devices()):
                    raise ControlError('Wi-Fi device is not in authorized device state after connecting.')
                result = {'action': args.action, 'authorized_device': args.action == 'connect', 'control_verified': False}
        elif args.action == 'discover':
            result = {'mode': args.mode, 'mdns': control.run_adb('mdns', 'services'), 'devices': control.devices()}
        elif args.action == 'verify':
            result = control.verify(args.interact, args.capture)
        elif args.action == 'mirror':
            result = control.mirror(args.background)
        else:
            result = control.status()
            if args.action == 'reflect':
                result['reflection'] = {'transport': args.mode, 'identity_checked': bool(args.serial), 'interactive_evidence': 'Run verify --interact when explicitly authorized; status alone is not proof.', 'privacy': 'No screenshot or app contents collected by this reflection.', 'next': 'Report observed results, limitations, and only evidence-backed improvements.'}
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except ControlError as exc:
        print(json.dumps({'ok': False, 'error': str(exc), 'verified_steps': getattr(control, 'evidence', {})}, ensure_ascii=True), file=sys.stderr)
    except Exception as exc:
        # Upstream exceptions may contain all visible screen text. Do not echo them.
        print(json.dumps({'ok': False, 'error_type': type(exc).__name__, 'error': 'Device operation did not complete. Recheck lock state and the exact target. Screen contents and secrets were not logged.', 'verified_steps': getattr(control, 'evidence', {})}), file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
