import importlib.util
import pathlib
import sys
import tempfile
from unittest import mock
import io
import contextlib
import json
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def powershell_env():
    # Windows PowerShell 5.1 started from PowerShell 7 inherits PS7 module paths and then
    # cannot load built-in cmdlets such as Get-FileHash. Let it rebuild its own default.
    import os
    return {k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}


class ControllerTests(unittest.TestCase):
    def setUp(self):
        path = ROOT / 'phone_control.py'
        self.assertTrue(path.is_file(), 'Portable explicit-transport controller is not implemented')
        spec = importlib.util.spec_from_file_location('portable_phone_control', path)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_parses_usb_and_wifi_without_using_first_ready_device(self):
        rows = self.module.parse_devices('List of devices attached\nUSB1 device product:x\n192.168.1.2:39999 offline\n')
        self.assertEqual([r['transport'] for r in rows], ['usb', 'wifi'])
        self.assertEqual(rows[1]['state'], 'offline')

    def test_selects_explicit_wifi_even_if_usb_is_first(self):
        rows = self.module.parse_devices('USB1 device\n192.168.1.2:39999 device\n')
        selected = self.module.select_device(rows, 'wifi', '192.168.1.2:39999')
        self.assertEqual(selected['serial'], '192.168.1.2:39999')

    def test_wifi_offline_does_not_fall_back_to_usb(self):
        rows = self.module.parse_devices('USB1 device\n192.168.1.2:39999 offline\n')
        with self.assertRaises(ValueError):
            self.module.select_device(rows, 'wifi', '192.168.1.2:39999')

    def test_already_connected_public_or_legacy_wifi_is_rejected(self):
        for serial in ('8.8.8.8:4444', '192.168.1.2:5555'):
            rows = self.module.parse_devices(serial + ' device\n')
            with self.subTest(serial=serial), self.assertRaises(ValueError):
                self.module.select_device(rows, 'wifi', serial)

    def test_missing_usb_does_not_choose_other_phone(self):
        rows = self.module.parse_devices('OTHER999 device\n192.168.1.2:39999 device\n')
        with self.assertRaises(ValueError):
            self.module.select_device(rows, 'usb', 'USB1')

    def test_no_implicit_target(self):
        with self.assertRaises(ValueError):
            self.module.select_device([{'serial': 'USB1', 'state': 'device', 'transport': 'usb'}], 'usb', None)

    def test_rejects_wrong_transport(self):
        rows = self.module.parse_devices('USB1 device\n')
        with self.assertRaises(ValueError):
            self.module.select_device(rows, 'wifi', 'USB1')

    def test_recognizes_mdns_wifi_serial(self):
        row = self.module.parse_devices('adb-DEVICE-abc._adb-tls-connect._tcp device\n')[0]
        self.assertEqual(row['transport'], 'wifi')

    def test_accepts_only_explicit_private_endpoint(self):
        for value in ('192.168.1.2:39999', '10.0.0.1:34567', '172.16.1.2:45678'):
            self.assertEqual(self.module.validate_endpoint(value), value)

    def test_rejects_public_loopback_linklocal_and_legacy_port(self):
        for value in ('8.8.8.8:4444', '127.0.0.1:4444', '169.254.1.2:4444', '172.32.1.2:4444', '192.168.1.2:5555', '192.168.1.2:0', '192.168.1.2:99999', 'host:4444', '192.168.1.2:4444;echo x'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.validate_endpoint(value)

    def test_identity_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            self.module.require_identity('PHONE1', 'PHONE2')

    def test_identity_must_be_explicit(self):
        with self.assertRaises(ValueError):
            self.module.require_identity('PHONE1', '')

    def test_identity_match_is_accepted(self):
        self.module.require_identity('PHONE1', 'PHONE1')

    def test_distribution_excludes_private_material(self):
        for value in ('private-proof/a.png', 'state/profiles.json', '.android/adbkey', 'phone-data/config/auth.json', '__pycache__/x.pyc', 'old.log', '.env', 'payload/private.pem', 'payload/ws-token.txt', 'tests/screen.webp', 'skills/phone-control-wifi/devices.json', 'skills/phone-control-usb/references/install-location.json'):
            self.assertFalse(self.module.is_distributable(value), value)

    def test_distribution_accepts_public_implementation(self):
        for value in ('phone_control.py', 'install.ps1', 'skills/phone-control-wifi/SKILL.md', 'payload/scrcpy-win64-v5.0.1.zip', 'README-KO.md', 'payload/cloud-requirements.txt'):
            self.assertTrue(self.module.is_distributable(value), value)

    def test_installer_is_available_for_another_pc(self):
        self.assertTrue((ROOT / 'install.ps1').is_file(), 'Portable installer missing')

    def test_bundle_builder_excludes_private_files(self):
        path = ROOT / 'build_package.py'
        self.assertTrue(path.is_file(), 'Safe package builder missing')
        spec = importlib.util.spec_from_file_location('bundle_builder', path)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as temporary:
            # public_files() returns resolved paths; TEMP can be an 8.3 short path (e.g. RUNNER~1).
            root = pathlib.Path(temporary).resolve()
            (root / 'phone_control.py').write_text('print(1)', encoding='utf-8')
            (root / 'private-proof').mkdir()
            (root / 'private-proof' / 'phone.png').write_bytes(b'private')
            (root / '.android').mkdir()
            (root / '.android' / 'adbkey').write_text('secret', encoding='utf-8')
            entries = builder.public_files(root)
            self.assertEqual([p.relative_to(root).as_posix() for p in entries], ['phone_control.py'])

    def test_locked_phone_does_not_send_input(self):
        helpers = mock.Mock()
        helpers.connection_state.return_value = 'locked'
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary = root / 'tools/scrcpy-win64-v5.0.1/adb.exe'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'fixture')
            controller = self.module.Controller(root, 'wifi', '192.168.1.2:39999', 'PHONE1')
            with mock.patch.object(controller, 'bind', return_value=helpers), self.assertRaises(ValueError):
                controller.verify(interact=True)
            helpers.ensure_device.assert_not_called()
            helpers.shell.assert_not_called()
            helpers.scroll.assert_not_called()

    def test_cached_phone_backend_is_rejected_before_device_access(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary = root / 'tools/scrcpy-win64-v5.0.1/adb.exe'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'fixture')
            controller = self.module.Controller(root, 'wifi', '192.168.1.2:39999', 'PHONE1')
            with mock.patch.object(controller, 'run_adb') as adb, mock.patch.dict(sys.modules, {'phone_harness.helpers': object()}):
                with self.assertRaises(ValueError):
                    controller.bind()
                adb.assert_not_called()

    def test_upstream_error_does_not_expose_screen_text(self):
        stderr = io.StringIO()
        with mock.patch.object(self.module, 'Controller', side_effect=RuntimeError('SECRET_SCREEN_TEXT')), contextlib.redirect_stderr(stderr):
            result = self.module.main(['--mode', 'wifi', 'status'])
        self.assertEqual(result, 1)
        self.assertNotIn('SECRET_SCREEN_TEXT', stderr.getvalue())

    def test_upstream_value_error_does_not_expose_screen_text(self):
        stderr = io.StringIO()
        with mock.patch.object(self.module, 'Controller', side_effect=ValueError('SECRET_SCREEN_TEXT')), contextlib.redirect_stderr(stderr):
            result = self.module.main(['--mode', 'wifi', 'status'])
        self.assertEqual(result, 1)
        self.assertNotIn('SECRET_SCREEN_TEXT', stderr.getvalue())

    def test_interactive_failure_preserves_only_verified_steps(self):
        helpers = mock.Mock()
        helpers.connection_state.return_value = 'ready'
        helpers.wait_for_app.return_value = True
        helpers.screen.return_value = [{'text': 'safe settings label'}]
        helpers.scroll.side_effect = RuntimeError('PRIVATE_SCREEN_DETAIL')
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary = root / 'tools/scrcpy-win64-v5.0.1/adb.exe'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'fixture')
            controller = self.module.Controller(root, 'wifi', '192.168.1.2:39999', 'PHONE1')
            with mock.patch.object(controller, 'bind', return_value=helpers), self.assertRaises(RuntimeError):
                controller.verify(interact=True)
            evidence = getattr(controller, 'evidence', {})
            self.assertTrue(evidence.get('navigation_observed', False))
            self.assertTrue(evidence.get('screen_text_read', False))
            self.assertFalse(evidence.get('scroll_observed', False))

    def test_return_scroll_failure_preserves_successful_down_scroll(self):
        helpers = mock.Mock()
        helpers.connection_state.return_value = 'ready'
        helpers.wait_for_app.return_value = True
        helpers.screen.side_effect = [[{'text': 'top'}], [{'text': 'bottom'}]]
        helpers.scroll.side_effect = [None, RuntimeError('locked')]
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary = root / 'tools/scrcpy-win64-v5.0.1/adb.exe'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'fixture')
            controller = self.module.Controller(root, 'wifi', '192.168.1.2:39999', 'PHONE1')
            with mock.patch.object(controller, 'bind', return_value=helpers), self.assertRaises(RuntimeError):
                controller.verify(interact=True)
            self.assertTrue(controller.evidence.get('scroll_observed', False))
            self.assertFalse(controller.evidence.get('return_scroll_sent', False))

    def test_installer_rejects_corrupt_file_before_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            shutil.copy2(ROOT / 'install.ps1', root / 'install.ps1')
            (root / 'tampered.txt').write_text('changed', encoding='utf-8')
            (root / 'SHA256SUMS.json').write_text(json.dumps({'files': {'tampered.txt': '0' * 64}}), encoding='utf-8')
            destination = root / 'not-created'
            result = subprocess.run(['powershell.exe', '-NoProfile', '-File', str(root / 'install.ps1'), '-InstallRoot', str(destination), '-ValidateOnly'], capture_output=True, timeout=30, env=powershell_env())
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Checksum mismatch', result.stderr)
            self.assertFalse(destination.exists())

    def test_installer_rejects_manifest_escape_before_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            shutil.copy2(ROOT / 'install.ps1', root / 'install.ps1')
            (root / 'SHA256SUMS.json').write_text(json.dumps({'files': {'../outside.txt': '0' * 64}}), encoding='utf-8')
            destination = root / 'not-created'
            result = subprocess.run(['powershell.exe', '-NoProfile', '-File', str(root / 'install.ps1'), '-InstallRoot', str(destination), '-ValidateOnly'], capture_output=True, timeout=30, env=powershell_env())
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Unsafe manifest path', result.stderr)
            self.assertFalse(destination.exists())


if __name__ == '__main__':
    unittest.main()
