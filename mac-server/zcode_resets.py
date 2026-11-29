"""Read ZCode's official reset status; no redeem, refresh-login or credential writes."""
import base64
import hashlib
import json
import subprocess
import time
import os
import sys
from pathlib import Path


class ResetUnavailable(Exception):
    pass


def decode64(value):
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def decrypt(value, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    fields = value.split(':', 4)
    if len(fields) != 5 or fields[:3] != ['enc', 'v2', 'os']:
        raise ResetUnavailable('unsupported_credentials')
    if fields[3] != hashlib.sha256(key).hexdigest()[:24]:
        raise ResetUnavailable('credential_key_changed')
    nonce, tag, ciphertext = [decode64(x) for x in fields[4].split('.')]
    return AESGCM(key).decrypt(nonce, ciphertext + tag, None).decode()


def normalize(data):
    groups = []
    for field, label in [('available_five_hour_resets', '5 小时重置卡'),
                         ('available_week_resets', '每周重置卡')]:
        items = data.get(field)
        if not isinstance(items, list):
            raise ResetUnavailable('invalid_response')
        expiries = []
        for item in items:
            if not isinstance(item, dict):
                raise ResetUnavailable('invalid_response')
            value = item.get('expire_at')
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise ResetUnavailable('invalid_response')
            expiries.append(int(value / 1000 if value > 100000000000 else value))
        groups.append({'label': label, 'available': len(items), 'expiries': sorted(expiries)})
    return {'available': True, 'groups': groups, 'updatedAt': int(time.time()), 'error': None}


def normalize_quota(data):
    if not isinstance(data, dict) or not isinstance(data.get('limits'), list):
        raise ResetUnavailable('invalid_response')
    windows = []
    for item in data['limits']:
        if not isinstance(item, dict) or item.get('type') not in ('CREDIT_LIMIT', 'TOKENS_LIMIT'):
            continue
        minutes = {(3, 5): 300, (6, 1): 10080}.get((item.get('unit'), item.get('number')))
        if minutes is None:
            continue
        used, reset = item.get('percentage'), item.get('nextResetTime')
        valid = type(used) in (int, float) and 0 <= used <= 100
        reset = int(reset / 1000 if reset > 100000000000 else reset) if type(reset) in (int, float) and reset > 0 else None
        windows.append({'label': '每周额度' if minutes == 10080 else '5 小时额度',
                        'windowDurationMins': minutes, 'remaining': round(100 - used, 1) if valid else None,
                        'resetsAt': reset})
    return {'available': True, 'windows': windows, 'updatedAt': int(time.time()), 'error': None}


def cached_quota(value):
    try:
        stamp = value.get('updatedAt')
        if value.get('available') is not True or type(stamp) is not int or not -60 <= time.time() - stamp <= 300:
            raise ValueError()
        windows = []
        for item in value['windows']:
            minutes = item['windowDurationMins']
            if minutes not in (300, 10080):
                raise ValueError()
            remaining, reset = item.get('remaining'), item.get('resetsAt')
            if remaining is not None and (type(remaining) not in (int, float) or not 0 <= remaining <= 100):
                raise ValueError()
            if reset is not None and (type(reset) is not int or reset <= 0):
                raise ValueError()
            windows.append({'label': '每周额度' if minutes == 10080 else '5 小时额度',
                            'windowDurationMins': minutes, 'remaining': remaining, 'resetsAt': reset})
        return {'available': True, 'windows': windows, 'updatedAt': stamp, 'error': None}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {'available': False, 'windows': [], 'updatedAt': None, 'error': 'quota_unavailable'}


def secure_get(url, headers):
    # Use macOS curl's trust/network stack. Secrets go through stdin only,
    # never command-line arguments, environment variables or temporary files.
    def quoted(value):
        if '\r' in value or '\n' in value or '\x00' in value:
            raise ResetUnavailable('unsupported_credentials')
        return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
    config = '\n'.join('header = ' + quoted(k + ': ' + v) for k, v in headers.items())
    try:
        response = subprocess.run(
            ['/usr/bin/curl', '-q', '--silent', '--show-error', '--proto', '=https',
             '--max-time', '25', '--connect-timeout', '10', '--max-filesize', '1048576',
             '--write-out', '\n%{http_code}', '--config', '-',
             url],
            input=config.encode(), capture_output=True, timeout=30)
        if response.returncode:
            raise ResetUnavailable('network_error')
        raw, status = response.stdout.rsplit(b'\n', 1)
        if status != b'200':
            raise ResetUnavailable('not_signed_in' if status in (b'401', b'403') else 'http_' + status.decode('ascii'))
        if len(raw) > 1048576:
            raise ResetUnavailable('invalid_response')
        payload = json.loads(raw)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        raise ResetUnavailable('network_error') from None
    return payload


class ZCodeResets:
    def __init__(self):
        self.root = Path(os.environ.get('AI_INK_ZCODE_HOME', str(Path.home() / '.zcode'))).expanduser() / 'v2'
        self.key = None

    def fetch(self):
        credentials_path = self.root / 'credentials.json'
        if not credentials_path.is_file():
            raise ResetUnavailable('not_signed_in')
        settings = json.loads((self.root / 'setting.json').read_text())
        if self.key is None:
            account = hashlib.sha256(str(credentials_path.resolve()).encode()).hexdigest()
            try:
                result = subprocess.run(
                    ['/usr/bin/security', 'find-generic-password', '-s',
                     'ZCode Credential Encryption', '-a', account, '-w'],
                    capture_output=True, timeout=45)
            except subprocess.TimeoutExpired:
                raise ResetUnavailable('keychain_permission_required') from None
            if result.returncode != 0:
                raise ResetUnavailable('keychain_permission_required')
            self.key = decode64(result.stdout.decode().strip())
            if len(self.key) != 32:
                self.key = None
                raise ResetUnavailable('unsupported_credentials')
        stored = json.loads(credentials_path.read_text())
        active = decrypt(stored['oauth:active_provider'], self.key)
        if active not in ('zai', 'bigmodel'):
            raise ResetUnavailable('unsupported_account')
        selection = settings.get('providerFamilyConnectionSelections', {}).get(active, {})
        if selection.get('kind') != 'individual-coding-plan':
            # Do not guess team organization/project or mix personal/team inventory.
            raise ResetUnavailable('unsupported_scope')
        access = decrypt(stored['oauth:' + active + ':access_token'], self.key)
        jwt = decrypt(stored['zcodejwttoken'], self.key)
        headers = {'Authorization': 'Bearer ' + jwt,
                   'X-Bigmodel-Authorization': access,
                   'Bigmodel-Target-Type': 'PERSONAL', 'Accept': 'application/json'}
        self.active, self.access = active, access
        payload = secure_get('https://zcode.z.ai/api/v1/coding-plan/reset/status', headers)
        if payload.get('code') != 0 or not isinstance(payload.get('data'), dict):
            code = payload.get('code')
            raise ResetUnavailable('api_error_' + str(code) if isinstance(code, int) else 'invalid_response')
        return normalize(payload['data'])


    def quota(self):
        if not getattr(self, 'access', None):
            raise ResetUnavailable('not_signed_in')
        origin = 'https://api.z.ai' if self.active == 'zai' else 'https://bigmodel.cn'
        payload = secure_get(origin + '/api/monitor/usage/quota/limit',
                             {'Authorization': 'Bearer ' + self.access, 'Accept': 'application/json'})
        if payload.get('success') is False or payload.get('code') not in (None, 0, 200):
            raise ResetUnavailable('quota_unavailable')
        return normalize_quota(payload.get('data'))


def result(reader):
    try:
        return reader.fetch()
    except ResetUnavailable as exc:
        return {'available': False, 'groups': [], 'updatedAt': None, 'error': str(exc)}
    except Exception:
        # Never print exception objects that could contain credentials or raw API data.
        return {'available': False, 'groups': [], 'updatedAt': None, 'error': 'unavailable'}


def cached_status():
    try:
        path = Path(__file__).with_name('.zcode-reset-status.json')
        if path.stat().st_size > 65536:
            raise ValueError()
        value = json.loads(path.read_text())
        if not isinstance(value, dict):
            raise ValueError()
        stamp = value.get('updatedAt')
        if not value.get('available'):
            error = value.get('error')
            allowed = {'keychain_permission_required', 'not_signed_in', 'unsupported_scope', 'network_error'}
            return {'available': False, 'groups': [], 'updatedAt': None,
                    'error': error if error in allowed else 'unavailable'}
        if not isinstance(stamp, int) or not -60 <= time.time() - stamp <= 300:
            raise ValueError()
        if not isinstance(value.get('groups'), list) or len(value['groups']) != 2:
            raise ValueError()
        groups = []
        for group, label in zip(value['groups'], ['5 小时重置卡', '每周重置卡']):
            count, expiries = group['available'], group['expiries']
            if type(count) is not int or count < 0 or not isinstance(expiries, list) or count != len(expiries):
                raise ValueError()
            if not all(type(t) is int and t > 0 for t in expiries):
                raise ValueError()
            groups.append({'label': label, 'available': count, 'expiries': sorted(expiries)})
        if len(groups) != 2:
            raise ValueError()
        return {'available': True, 'groups': groups, 'updatedAt': stamp, 'error': None,
                'quota': cached_quota(value.get('quota'))}
    except (OSError, ValueError, TypeError, KeyError):
        return {'available': False, 'groups': [], 'updatedAt': None, 'error': 'collector_unavailable'}


def watch():
    import fcntl
    root = Path(__file__).resolve().parent
    lock = open(root / '.zcode-reset-collector.lock', 'a')
    os.chmod(lock.name, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('ZCode reset collector already running', flush=True)
        return
    reader = ZCodeResets()
    retry = root / '.zcode-reset-retry'
    retry.unlink(missing_ok=True)
    while True:
        value = result(reader)
        try:
            value['quota'] = reader.quota()
        except Exception:
            value['quota'] = {'available': False, 'windows': [], 'updatedAt': None, 'error': 'quota_unavailable'}
        temporary = root / '.zcode-reset-status.json.new'
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream)
        temporary.replace(root / '.zcode-reset-status.json')
        print('ZCode reset collector: ' + ('ready' if value['available'] else value['error']), flush=True)
        deadline = None if value.get('error') == 'keychain_permission_required' else time.monotonic() + 120
        while deadline is None or time.monotonic() < deadline:
            if retry.exists():
                retry.unlink(missing_ok=True)
                break
            time.sleep(1)


if __name__ == '__main__':
    if '--watch' in sys.argv:
        watch()
    else:
        print(json.dumps(result(ZCodeResets()), ensure_ascii=False))
