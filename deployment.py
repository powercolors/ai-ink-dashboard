"""Portable deployment primitives for AI Ink Dashboard; no implicit downloads or account reads."""
import hashlib
import importlib.util
import json
import os
import platform
import plistlib
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from app_config import expanded, load as load_config

PRODUCT = 'ai-ink-dashboard'
SERVER_FILES = ('server.py', 'app_config.py', 'task_status.py', 'task_activity.py',
                'zcode_resets.py', 'discovery.py', 'dashboard.html', 'VERSION')
CLIENT_FILES = ('native-dashboard', 'native.html', 'config.xml')
PREFERENCE_FILES = ('server-host', 'font-scale', 'orientation', 'attention.json')


class DeploymentError(RuntimeError):
    pass


def source_server(root):
    return root / 'mac-server' if (root / 'mac-server').is_dir() else root


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def private_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink():
        raise DeploymentError('Refusing a symlink: ' + path.name)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        Path(temporary).replace(path)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


def directories(config, home=None):
    mac = config['mac']
    return expanded(mac['runtime_dir'], home), expanded(mac['logs_dir'], home)


def detect_codex(config):
    configured = config['mac']['codex_executable']
    if configured:
        candidate = expanded(configured)
        return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None
    return shutil.which('codex')


def access_settings(runtime):
    path = runtime / '.local-access.json'
    if path.exists():
        if path.is_symlink():
            raise DeploymentError('Refusing symlinked access settings')
        value = json.loads(path.read_text())
        if not isinstance(value.get('session'), str) or len(value['session']) < 24 or \
                not isinstance(value.get('code'), str) or len(value['code']) != 6 or not value['code'].isdigit():
            raise DeploymentError('Existing access settings invalid; no automatic credential replacement')
        path.chmod(0o600)
        return value
    value = {'code': str(secrets.randbelow(900000) + 100000), 'session': secrets.token_urlsafe(32)}
    private_json(path, value)
    return value


def labels(config):
    prefix = config['mac']['launch_agent_prefix']
    return prefix + '.server', prefix + '.zcode'


def launch_plists(config, python, codex=None, home=None):
    runtime, logs = directories(config, home)
    server, collector = labels(config)
    jobs = [(server, [str(runtime / 'server.py'), '--config', str(runtime / 'config.json')])]
    if codex:
        jobs[0][1].extend(['--codex', codex])
    if config['mac']['zcode_account_queries']:
        jobs.append((collector, [str(runtime / 'zcode_resets.py'), '--watch']))
    result = {}
    for label, args in jobs:
        result[label] = {
            'Label': label, 'ProgramArguments': [str(python), '-u', *args],
            'WorkingDirectory': str(runtime), 'RunAtLoad': True,
            'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 30,
            'ProcessType': 'Background', 'Umask': 0o077,
            'StandardOutPath': str(logs / (label + '.log')),
            'StandardErrorPath': str(logs / (label + '.log')),
            'EnvironmentVariables': {'AI_INK_ZCODE_HOME': str(expanded(config['mac']['zcode_home'], home))},
        }
    return result


def health(config, runtime=None):
    runtime = runtime or directories(config)[0]
    try:
        value = json.loads((runtime / '.local-access.json').read_text())
        request = urllib.request.Request('http://127.0.0.1:' + str(config['mac']['http_port']) + '/health',
                                        headers={'Cookie': 'kindle_session=' + value['session']})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=3) as response:
            result = json.loads(response.read(4096))
        return {'reachable': result.get('product') == PRODUCT, 'version': result.get('version')}
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return {'reachable': False}


def doctor(config, root, home=None):
    runtime, logs = directories(config, home)
    codex = detect_codex(config)
    checks = {
        'macos': platform.system() == 'Darwin', 'python_supported': sys.version_info >= (3, 9),
        'server_sources': all((source_server(root) / name).is_file() for name in SERVER_FILES),
        'codex_cli': bool(codex),
        'codex_task_database': (expanded(config['mac']['codex_home'], home) / 'state_5.sqlite').is_file(),
        'zcode_task_database': (expanded(config['mac']['zcode_home'], home) / 'v2/tasks-index.sqlite').is_file(),
        'zcode_crypto': importlib.util.find_spec('cryptography') is not None,
    }
    return {'product': PRODUCT, 'checks': checks, 'service': health(config, runtime),
            'runtime_dir': str(runtime), 'logs_dir': str(logs),
            'enabled_sources': config['mac']['enabled_sources'],
            'zcode_account_queries': config['mac']['zcode_account_queries'],
            'kindle_profile': config['kindle']['profile'], 'http_encrypted': False}


def install_mac(config, root, home=None, activate=True, python=None):
    home = Path(home) if home else Path.home()
    runtime, logs = directories(config, home)
    # Preserve a venv's executable path; resolving its symlink would select the base environment.
    python = Path(python or sys.executable).expanduser().absolute()
    for directory in (runtime, logs, home / 'Library/LaunchAgents'):
        if directory.is_symlink():
            raise DeploymentError('Refusing a symlinked installation directory')
    if not python.is_file() or not os.access(python, os.X_OK):
        raise DeploymentError('Configured Python executable is unavailable')
    if config['mac']['codex_executable'] and 'codex' in config['mac']['enabled_sources'] and not detect_codex(config):
        raise DeploymentError('The explicitly configured Codex executable is unavailable')
    if config['mac']['zcode_account_queries']:
        check = subprocess.run([str(python), '-c', 'import cryptography'], capture_output=True)
        if check.returncode:
            raise DeploymentError('The selected Python needs cryptography for optional ZCode account queries')
    source = source_server(root)
    if not all((source / name).is_file() for name in SERVER_FILES):
        raise DeploymentError('Incomplete Mac server sources')
    marker = runtime / 'installation.json'
    if runtime.exists() and any(runtime.iterdir()) and not marker.is_file():
        raise DeploymentError('Runtime directory is not an owned installation; choose another path or migrate explicitly')
    if marker.exists() and json.loads(marker.read_text()).get('product') != PRODUCT:
        raise DeploymentError('Runtime directory belongs to another product')
    for name in SERVER_FILES:
        if (runtime / name).is_symlink() or (source / name).is_symlink():
            raise DeploymentError('Refusing symlinked code: ' + name)
    agent_dir = home / 'Library/LaunchAgents'
    prefix_jobs = labels(config)
    old_jobs = json.loads(marker.read_text()).get('labels', []) if marker.is_file() else []
    managed_jobs = set(prefix_jobs) | set(old_jobs)
    for label in managed_jobs:
        if not isinstance(label, str) or '/' in label or label.startswith('-'):
            raise DeploymentError('Invalid saved service identity')
        path = agent_dir / (label + '.plist')
        if path.is_symlink():
            raise DeploymentError('Refusing symlinked LaunchAgent')
        if path.exists() and plistlib.loads(path.read_bytes()).get('WorkingDirectory') != str(runtime):
            raise DeploymentError('LaunchAgent label collision; choose a different prefix')
    if activate:
        if platform.system() != 'Darwin':
            raise DeploymentError('LaunchAgent installation requires macOS')
        owned_ports = set()
        previous_config = runtime / 'config.json'
        if marker.is_file() and previous_config.is_file():
            previous = load_config(previous_config)
            if health(previous, runtime)['reachable']:
                owned_ports = {(socket.SOCK_STREAM, previous['mac']['http_port']),
                               (socket.SOCK_DGRAM, previous['mac']['discovery_port'])}
        for kind, port in ((socket.SOCK_STREAM, config['mac']['http_port']),
                           (socket.SOCK_DGRAM, config['mac']['discovery_port'])):
            if (kind, port) in owned_ports:
                continue
            with socket.socket(socket.AF_INET, kind) as probe:
                try:
                    probe.bind((config['mac']['listen_host'], port))
                except OSError:
                    raise DeploymentError('A configured port is already in use; choose free ports') from None
    for directory in (runtime, logs, home / 'Library/LaunchAgents'):
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    runtime.chmod(0o700); logs.chmod(0o700)
    domain = 'gui/' + str(os.getuid())
    if activate:
        for label in managed_jobs:
            subprocess.run(['launchctl', 'bootout', domain + '/' + label], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    backup = runtime / 'backups' / str(time.time_ns())
    backup.mkdir(parents=True, mode=0o700)
    for name in SERVER_FILES:
        destination = runtime / name
        if destination.is_symlink():
            raise DeploymentError('Refusing symlinked runtime file: ' + name)
        if destination.exists():
            shutil.copy2(destination, backup / name)
        shutil.copy2(source / name, destination)
        destination.chmod(0o600)
    access_settings(runtime)
    resolved = json.loads(json.dumps(config))
    for key in ('runtime_dir', 'logs_dir', 'codex_home', 'zcode_home'):
        resolved['mac'][key] = str(expanded(config['mac'][key], home))
    private_json(runtime / 'config.json', resolved)
    jobs = launch_plists(resolved, python, detect_codex(config), home)
    agent_dir = home / 'Library/LaunchAgents'
    for label in managed_jobs:
        path = agent_dir / (label + '.plist')
        if path.is_symlink():
            raise DeploymentError('Refusing symlinked LaunchAgent')
        if path.exists():
            old = plistlib.loads(path.read_bytes())
            if old.get('WorkingDirectory') != str(runtime):
                raise DeploymentError('LaunchAgent label collision; choose a different prefix')
            shutil.copy2(path, backup / path.name)
        if label not in jobs:
            if path.exists():
                path.unlink()
            continue
        path.write_bytes(plistlib.dumps(jobs[label])); path.chmod(0o600)
        if activate:
            subprocess.run(['launchctl', 'enable', domain + '/' + label], check=True, capture_output=True)
            subprocess.run(['launchctl', 'bootstrap', domain, str(path)], check=True, capture_output=True)
    private_json(marker, {'product': PRODUCT, 'version': (source / 'VERSION').read_text().strip(),
                          'labels': list(jobs), 'files': {name: digest(runtime / name) for name in SERVER_FILES}})
    return {'installed': True, 'activated': activate, 'runtime_dir': str(runtime),
            'jobs': list(jobs), 'backup_dir': str(backup), 'credentials_printed': False}


def make_pair(config, root, destination, home=None):
    runtime, _ = directories(config, home)
    access_path = runtime / '.local-access.json'
    if not access_path.is_file():
        raise DeploymentError('Install the Mac server first; pairing is created only from its local credentials')
    destination = Path(destination)
    if destination.exists():
        raise DeploymentError('Pairing output must be a new private directory')
    source = root / 'kindle-client'
    if not all((source / 'ai-dashboard' / name).is_file() for name in CLIENT_FILES):
        raise DeploymentError('Unpaired Kindle client missing; build a release first')
    access = access_settings(runtime)
    from discovery import pairing_key
    destination.mkdir(parents=True, mode=0o700)
    payload = destination / 'ai-dashboard'; payload.mkdir(mode=0o700)
    for name in CLIENT_FILES:
        shutil.copy2(source / 'ai-dashboard' / name, payload / name)
    mac, kindle = config['mac'], config['kindle']
    private_json(payload / 'pairing.json', {
        'session': access['session'], 'discoveryKey': pairing_key(access['session']),
        'httpPort': mac['http_port'], 'discoveryPort': mac['discovery_port'],
        'activePollSeconds': kindle['active_poll_seconds'], 'idlePollSeconds': kindle['idle_poll_seconds'],
        'preventSleep': kindle['prevent_sleep'], 'frontlightEnabled': kindle['frontlight_enabled'],
        'frontlightMaxLevel': kindle['frontlight_max_level'],
    })
    (payload / 'server-host').write_text(kindle['server_host'] + '\n')
    (payload / 'font-scale').write_text(str(kindle['font_scale']) + '\n')
    (payload / 'orientation').write_text(kindle['orientation'] + '\n')
    private_json(payload / 'attention.json', kindle['attention'])
    (destination / 'documents').mkdir(mode=0o700)
    for name in ('codex-start-dashboard.sh', 'codex-stop-dashboard.sh'):
        shutil.copy2(source / 'documents' / name, destination / 'documents' / name)
    private_json(destination / 'private-package.json', {
        'product': PRODUCT, 'private': True, 'profile': kindle['profile'],
        'files': {str(path.relative_to(destination)): digest(path) for path in destination.rglob('*') if path.is_file()},
    })
    return {'paired': True, 'private_output': str(destination), 'shareable': False}


def install_kindle(package, volume, apply_preferences=False):
    """Copy only owned paths, preserving device preferences and backing up overwritten files."""
    package, volume = Path(package), Path(volume)
    manifest = json.loads((package / 'private-package.json').read_text())
    if manifest.get('product') != PRODUCT or manifest.get('private') is not True:
        raise DeploymentError('Not a private paired client package')
    allowed = {'ai-dashboard/' + x for x in (*CLIENT_FILES, *PREFERENCE_FILES, 'pairing.json')}
    allowed |= {'documents/codex-start-dashboard.sh', 'documents/codex-stop-dashboard.sh'}
    for name, expected in manifest['files'].items():
        if name not in allowed or (package / name).is_symlink() or digest(package / name) != expected:
            raise DeploymentError('Package integrity check failed')
    if set(manifest['files']) != allowed:
        raise DeploymentError('Incomplete paired package')
    if volume.is_symlink() or not (volume / 'documents').is_dir() or not (volume / 'system').is_dir():
        raise DeploymentError('Volume does not have Kindle USB layout')
    for name in allowed:
        target = volume / name
        parent = target
        while parent != volume:
            if parent.is_symlink():
                raise DeploymentError('Refusing symlinked Kindle destination')
            parent = parent.parent
    backup = volume / 'ai-ink-backups' / str(time.time_ns())
    changed, preserved = [], []
    for name in sorted(allowed):
        target = volume / name
        if target.exists() and target.name in PREFERENCE_FILES and not apply_preferences:
            preserved.append(name); continue
        if target.exists():
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / name)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + '.installing')
        shutil.copy2(package / name, temporary)
        if digest(temporary) != manifest['files'][name]:
            raise DeploymentError('USB read-back mismatch; stop and reconnect the device')
        temporary.replace(target)
        changed.append(name)
    return {'installed': True, 'files_verified': changed, 'preferences_preserved': preserved,
            'backup_dir': str(backup), 'ejected': False}
