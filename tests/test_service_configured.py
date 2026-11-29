import copy
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import server
from app_config import DEFAULTS
from deployment import install_mac, directories


class ConfiguredServiceTests(unittest.TestCase):
    def test_isolated_service_uses_custom_ports_paths_timezone_and_title_privacy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            home = root / 'isolated user'; home.mkdir()
            config = copy.deepcopy(DEFAULTS)
            config['mac'].update({'enabled_sources': ['zcode'], 'timezone': 'UTC',
                                  'zcode_home': str(root / 'zcode-data'), 'listen_host': '127.0.0.1'})
            ports = []
            for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                with socket.socket(socket.AF_INET, kind) as sock:
                    sock.bind(('127.0.0.1', 0)); ports.append(sock.getsockname()[1])
            config['mac']['http_port'], config['mac']['discovery_port'] = ports
            data = root / 'zcode-data/v2'; data.mkdir(parents=True)
            with sqlite3.connect(data / 'tasks-index.sqlite') as database:
                database.execute('CREATE TABLE tasks(title,task_status,updated_at,workspace_key,task_id,archived,deleted)')
                database.execute("INSERT INTO tasks VALUES('DO NOT EXPOSE THIS TITLE','completed',1000,'workspace','fixture',0,0)")
            database.close()
            project = Path(server.__file__).resolve().parent
            install_mac(config, project, home=home, activate=False)
            runtime = directories(config, home)[0]
            process = subprocess.Popen([sys.executable, str(runtime / 'server.py'), '--config', str(runtime / 'config.json')],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                access = json.loads((runtime / '.local-access.json').read_text())
                def request(route, authenticated=True):
                    headers = {'Cookie': 'kindle_session=' + access['session']} if authenticated else {}
                    req = urllib.request.Request('http://127.0.0.1:' + str(ports[0]) + route, headers=headers)
                    with urllib.request.urlopen(req, timeout=1) as response:
                        return json.load(response)
                deadline = time.monotonic() + 8
                while True:
                    try:
                        snapshot = request('/api')
                        if snapshot.get('taskBoards'):
                            break
                    except (OSError, ValueError):
                        pass
                    self.assertLess(time.monotonic(), deadline, 'isolated service failed to become ready')
                    time.sleep(.1)
                self.assertEqual(request('/health')['product'], 'ai-ink-dashboard')
                self.assertEqual(snapshot['timezoneOffsetSeconds'], 0)
                self.assertFalse(snapshot['taskBoards']['codex']['enabled'])
                self.assertEqual(snapshot['taskBoards']['zcode']['tasks'][0]['title'], '任务 1')
                self.assertNotIn('DO NOT EXPOSE', json.dumps(snapshot))
                self.assertEqual(snapshot['zcodeResets']['error'], 'disabled')
                self.assertFalse(snapshot['codexQuotaAvailable'])
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    request('/health', authenticated=False)
                self.assertEqual(failure.exception.code, 403)
                failure.exception.close()
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()
