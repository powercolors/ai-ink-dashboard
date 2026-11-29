import copy
import json
import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app_config import DEFAULTS
from deployment import (SERVER_FILES, CLIENT_FILES, DeploymentError, directories, install_mac,
                        install_kindle, make_pair, launch_plists)
from tools.scan_public import scan


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.home = self.base / 'User With Spaces'
        self.home.mkdir()
        self.root = self.base / 'release'
        self.root.mkdir()
        for name in SERVER_FILES:
            (self.root / name).write_text('0.1.0' if name == 'VERSION' else '# test source\n')
        client = self.root / 'kindle-client'
        (client / 'ai-dashboard').mkdir(parents=True)
        (client / 'documents').mkdir()
        for name in CLIENT_FILES:
            (client / 'ai-dashboard' / name).write_bytes(b'\x7fELF fixture' if name == 'native-dashboard' else b'fixture')
        for name in ('codex-start-dashboard.sh', 'codex-stop-dashboard.sh'):
            (client / 'documents' / name).write_text('#!/bin/sh\n')
        self.config = copy.deepcopy(DEFAULTS)
        self.config['mac']['codex_executable'] = sys.executable

    def install(self):
        return install_mac(self.config, self.root, self.home, activate=False)

    def test_install_upgrade_preserves_pairing_and_uses_user_paths(self):
        self.install()
        runtime = directories(self.config, self.home)[0]
        before = (runtime / '.local-access.json').read_bytes()
        (self.root / 'server.py').write_text('# upgraded\n')
        result = self.install()
        self.assertEqual((runtime / '.local-access.json').read_bytes(), before)
        self.assertEqual((runtime / 'server.py').read_text(), '# upgraded\n')
        self.assertEqual((runtime / '.local-access.json').stat().st_mode & 0o777, 0o600)
        jobs = launch_plists(self.config, sys.executable, sys.executable, self.home)
        self.assertEqual(len(jobs), 1)  # No keychain collector without user opt-in.
        arguments = next(iter(jobs.values()))['ProgramArguments']
        self.assertIn(str(runtime / 'server.py'), arguments)
        self.assertTrue((Path(result['backup_dir']) / 'server.py').is_file())

    def test_foreign_label_collision_has_no_install_side_effects(self):
        agent = self.home / 'Library/LaunchAgents/com.local.ai-ink-dashboard.server.plist'
        agent.parent.mkdir(parents=True)
        agent.write_bytes(plistlib.dumps({'WorkingDirectory': '/another-app'}))
        with self.assertRaises(DeploymentError):
            self.install()
        self.assertFalse(directories(self.config, self.home)[0].exists())

    def test_virtual_environment_python_path_is_not_dereferenced(self):
        executable = self.base / 'Python Environment/bin/python3'
        executable.parent.mkdir(parents=True)
        executable.symlink_to(sys.executable)
        install_mac(self.config, self.root, self.home, activate=False, python=executable)
        agent = self.home / 'Library/LaunchAgents/com.local.ai-ink-dashboard.server.plist'
        self.assertEqual(plistlib.loads(agent.read_bytes())['ProgramArguments'][0], str(executable))

    def test_changing_one_port_does_not_treat_the_owned_other_port_as_a_conflict(self):
        self.install()
        self.config['mac']['http_port'] = 9797
        with patch('deployment.platform.system', return_value='Darwin'), \
             patch('deployment.health', return_value={'reachable': True}) as health, \
             patch('deployment.socket.socket') as socket, patch('deployment.subprocess.run'):
            install_mac(self.config, self.root, self.home, activate=True)
        self.assertEqual(health.call_args.args[0]['mac']['http_port'], 8787)
        socket.return_value.__enter__.return_value.bind.assert_called_once_with(('0.0.0.0', 9797))

    def test_pairing_is_private_and_device_preferences_survive_upgrade(self):
        self.install()
        package = self.base / 'private-client'
        self.config['mac']['http_port'] = 9797
        self.config['mac']['discovery_port'] = 9799
        make_pair(self.config, self.root, package, self.home)
        pair = json.loads((package / 'ai-dashboard/pairing.json').read_text())
        self.assertEqual((pair['httpPort'], pair['discoveryPort']), (9797, 9799))
        self.assertEqual((package / 'ai-dashboard/pairing.json').stat().st_mode & 0o777, 0o600)
        volume = self.base / 'device'
        for name in ('documents', 'system', 'ai-dashboard'):
            (volume / name).mkdir(parents=True, exist_ok=True)
        (volume / 'ai-dashboard/font-scale').write_text('150\n')
        installed = install_kindle(package, volume)
        self.assertIn('ai-dashboard/font-scale', installed['preferences_preserved'])
        self.assertEqual((volume / 'ai-dashboard/font-scale').read_text(), '150\n')
        install_kindle(package, volume, apply_preferences=True)
        self.assertEqual((volume / 'ai-dashboard/font-scale').read_text(), '100\n')
        (package / 'ai-dashboard/native.html').write_text('tampered')
        with self.assertRaises(DeploymentError):
            install_kindle(package, volume)

    def test_usb_symlink_refused_before_writes(self):
        self.install()
        package = self.base / 'pair'
        make_pair(self.config, self.root, package, self.home)
        volume = self.base / 'device'
        (volume / 'documents').mkdir(parents=True)
        (volume / 'system').mkdir()
        outside = self.base / 'unrelated'
        outside.write_text('keep')
        (volume / 'documents/codex-start-dashboard.sh').symlink_to(outside)
        with self.assertRaises(DeploymentError):
            install_kindle(package, volume)
        self.assertFalse((volume / 'ai-dashboard').exists())
        self.assertEqual(outside.read_text(), 'keep')

    def test_privacy_scan_rejects_real_artifacts_and_tokens_without_echo(self):
        public = self.base / 'public'; public.mkdir()
        (public / 'config.example.json').write_text('{}')
        self.assertTrue(scan(public)['ok'])
        private = public / 'pairing.json'
        token = 'S' * 32
        private.write_text(json.dumps({'session': token}))
        report = scan(public)
        self.assertFalse(report['ok'])
        self.assertNotIn(token, json.dumps(report))
