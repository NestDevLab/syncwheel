"""Startup update policy uses one real settings snapshot and honors off before IO."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


class StartupUpdatePolicyTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='syncwheel-startup-policy-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.settings = self.root / 'settings.json'
        self.state = self.root / 'state.json'
        self.environment = {key: value for key, value in os.environ.items()
                            if not key.startswith(('GIT_', 'SYNCWHEEL_', 'PYTHON', 'LD_'))}
        self.environment.update(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / 'config'),
            XDG_STATE_HOME=str(self.root / 'state'), XDG_CACHE_HOME=str(self.root / 'cache'),
            TMPDIR=str(self.root), GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null',
            GIT_CONFIG_NOSYSTEM='1', SYNCWHEEL_UPDATE_SETTINGS_PATH=str(self.settings),
            SYNCWHEEL_UPDATE_STATE_PATH=str(self.state))
        patch = mock.patch.dict(os.environ, self.environment, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('startup_policy_facade', SCRIPTS / 'syncwheel.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def write_settings(self, mode):
        self.settings.write_text(json.dumps({'update': {'mode': mode}, 'foreign': {'keep': True}}))

    def assert_off_has_no_refresh(self):
        before = self.settings.read_bytes()
        self.state.write_text('{"sentinel":"preserve"}\n')
        cache = self.state.read_bytes()
        with mock.patch.object(self.module, 'refresh_cached_self_update_status', return_value=({'update_available': False}, {'mode': 'off'}, {}, None)) as refresh, \
             mock.patch.object(self.module, 'collect_self_update_status') as collect, \
             mock.patch.object(self.module, 'save_update_state') as save, \
             mock.patch.object(self.module, 'perform_self_update') as update:
            self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
        refresh.assert_not_called()
        collect.assert_not_called()
        save.assert_not_called()
        update.assert_not_called()
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.state.read_bytes(), cache)

    def test_off_from_real_settings_skips_refresh_fetch_and_cache(self):
        self.write_settings('off')
        self.assert_off_has_no_refresh()

    def test_environment_off_overrides_real_notify_settings(self):
        self.write_settings('notify')
        with mock.patch.dict(os.environ, {'SYNCWHEEL_UPDATE_MODE': 'off'}):
            self.assert_off_has_no_refresh()

    def test_invalid_real_settings_do_not_start_update_io(self):
        for payload in ('{invalid', '{"update":[]}', '{"update":{"mode":"invalid"}}'):
            with self.subTest(payload=payload):
                self.settings.write_text(payload)
                self.assert_off_has_no_refresh()

    def test_concurrent_mode_writer_applies_at_next_startup_snapshot(self):
        self.write_settings('notify')
        original = self.module.load_update_settings
        first = None
        def read_then_run_writer():
            nonlocal first
            first = original()
            result = subprocess.run([sys.executable, str(SCRIPTS / 'syncwheel.py'), 'self', 'mode', 'off'],
                cwd=self.root, env=self.environment, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            return first
        status = {'update_available': False, 'install_root': str(self.root), 'install_kind': 'script'}
        with mock.patch.object(self.module, 'load_update_settings', side_effect=read_then_run_writer) as load, \
             mock.patch.object(self.module, 'detect_syncwheel_install', return_value={'install_root': str(self.root), 'kind': 'script'}), \
             mock.patch.object(self.module, 'collect_self_update_status', return_value=status), \
             mock.patch.object(self.module, 'refresh_cached_self_update_status', wraps=self.module.refresh_cached_self_update_status) as refresh:
            self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
        load.assert_called_once_with()
        refresh.assert_called_once_with(force=False, settings=first)
        self.assertEqual(first['mode'], 'notify')
        self.assertEqual(json.loads(self.settings.read_text())['update']['mode'], 'off')
        self.assertTrue(json.loads(self.settings.read_text())['foreign']['keep'])
        self.assert_off_has_no_refresh()

    def test_notify_and_auto_from_real_settings_reuse_valid_cache(self):
        (self.root / 'VERSION').write_text('1.0.0\n')
        status = {'update_available': True, 'install_root': str(self.root), 'install_kind': 'script',
                  'current_version': '1.0.0', 'latest_version': '2.0.0', 'recommended_command': 'fixture self update'}
        for mode in ('notify', 'auto'):
            with self.subTest(mode=mode):
                self.write_settings(mode)
                self.state.write_text(json.dumps({'last_checked_epoch': int(time.time()), 'status': status}))
                before = self.state.read_bytes()
                output = io.StringIO()
                with mock.patch.object(self.module, 'detect_syncwheel_install', return_value={'install_root': str(self.root), 'kind': 'script'}), \
                     mock.patch.object(self.module, 'collect_self_update_status') as collect, \
                     mock.patch.object(self.module, 'save_update_state') as save, \
                     mock.patch.object(self.module, 'perform_self_update', return_value=({'current_version': '1.0.0'}, {'current_version': '2.0.0'}, [])) as update, \
                     contextlib.redirect_stderr(output):
                    self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
                collect.assert_not_called()
                save.assert_not_called()
                self.assertEqual(self.state.read_bytes(), before)
                if mode == 'notify':
                    update.assert_not_called()
                    self.assertIn('NOTICE: syncwheel update available', output.getvalue())
                else:
                    update.assert_called_once_with(fetch=True)
                    self.assertIn('syncwheel auto-updated', output.getvalue())

    def test_upgraded_install_refreshes_cache_and_unchanged_version_reuses_it(self):
        self.write_settings('notify')
        (self.root / 'VERSION').write_text('0.53.25\n')
        cached = {'install_root': str(self.root), 'install_kind': 'script',
                  'current_version': '0.53.22', 'latest_version': '0.53.24',
                  'update_available': True, 'recommended_command': 'fixture self update'}
        refreshed = {**cached, 'current_version': '0.53.25',
                     'latest_version': '0.53.25', 'update_available': False}
        self.state.write_text(json.dumps({'last_checked_epoch': int(time.time()), 'status': cached}))
        output = io.StringIO()
        with mock.patch.object(self.module, 'detect_syncwheel_install', return_value={
                'install_root': str(self.root), 'kind': 'script'}), \
             mock.patch.object(self.module, 'collect_self_update_status', return_value=refreshed) as collect, \
             mock.patch.object(self.module, 'save_update_state', wraps=self.module.save_update_state) as save, \
             mock.patch.object(self.module.urllib.request, 'urlopen', side_effect=AssertionError('unexpected network')), \
             mock.patch.object(self.module, 'git', side_effect=AssertionError('unexpected git')), \
             contextlib.redirect_stderr(output):
            self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
            collect.assert_called_once_with(fetch=True)
            save.assert_called_once()
            self.assertEqual(json.loads(self.state.read_text())['status'], refreshed)
            saved = self.state.read_bytes()
            collect.reset_mock()
            save.reset_mock()
            self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
            collect.assert_not_called()
            save.assert_not_called()
            self.assertEqual(self.state.read_bytes(), saved)
        self.assertNotIn('NOTICE: syncwheel update available', output.getvalue())

    def test_cache_refresh_after_downgrade_and_offline_upgrade(self):
        for installed, cached_version in (('0.53.22', '0.53.25'), ('0.53.26', '0.53.22')):
            for offline in (False, True):
                with self.subTest(installed=installed, offline=offline):
                    self.write_settings('notify')
                    cached = {'install_root': str(self.root), 'install_kind': 'uv-tool',
                              'current_version': cached_version, 'latest_version': cached_version,
                              'update_available': False}
                    self.state.write_text(json.dumps({'last_checked_epoch': int(time.time()), 'status': cached}))
                    output = io.StringIO()
                    with mock.patch.object(self.module, 'detect_syncwheel_install', return_value={
                            'install_root': str(self.root), 'kind': 'uv-tool'}), \
                         mock.patch.object(self.module, 'package_metadata_version', return_value=installed), \
                         mock.patch.object(self.module, 'uv_tool_source', return_value='fixture'), \
                         mock.patch.object(self.module, 'remote_version_url', return_value='https://example.invalid/VERSION'), \
                         mock.patch.object(self.module, 'fetch_remote_version', return_value='0.53.26') as fetch, \
                         mock.patch.object(self.module.urllib.request, 'urlopen', side_effect=AssertionError('unexpected network')), \
                         contextlib.redirect_stderr(output):
                        if offline:
                            fetch.side_effect = self.module.SyncwheelError('fixture offline')
                        self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
                        status = json.loads(self.state.read_text())['status']
                        self.assertEqual(status['current_version'], installed)
                        self.assertEqual(status['latest_version'], installed if offline else '0.53.26')
                        self.assertEqual(status['update_available'], not offline and installed != '0.53.26')
                        if offline:
                            self.assertEqual(status['reason'], 'fixture offline')
                            self.assertNotIn('NOTICE: syncwheel update available', output.getvalue())
                        saved = self.state.read_bytes()
                        self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='plan'))
                        fetch.assert_called_once()
                        self.assertEqual(self.state.read_bytes(), saved)

    def test_self_commands_skip_automatic_policy_even_with_invalid_settings(self):
        self.settings.write_text('{invalid')
        with mock.patch.object(self.module, 'load_update_settings') as load, \
             mock.patch.object(self.module, 'refresh_cached_self_update_status') as refresh:
            self.module.maybe_handle_startup_update_policy(SimpleNamespace(command='self'))
        load.assert_not_called()
        refresh.assert_not_called()


if __name__ == '__main__':
    unittest.main()
