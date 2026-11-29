"""Validated user configuration. Secrets are generated locally, never placed in examples."""
import copy
import datetime
import ipaddress
import json
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULTS = {
    'schema_version': 1,
    'mac': {
        'listen_host': '0.0.0.0', 'http_port': 8787, 'discovery_port': 8789,
        'quota_interval_seconds': 120, 'task_interval_seconds': 10,
        'codex_executable': None, 'codex_home': '~/.codex', 'zcode_home': '~/.zcode',
        'enabled_sources': ['codex', 'zcode'], 'zcode_account_queries': False,
        'timezone': 'local', 'show_task_titles': False,
        'runtime_dir': '~/Library/Application Support/AIInkDashboard',
        'logs_dir': '~/Library/Logs/AIInkDashboard',
        'launch_agent_prefix': 'com.local.ai-ink-dashboard',
    },
    'kindle': {
        'profile': 'pw3', 'server_host': '', 'font_scale': 100, 'orientation': 'U',
        'active_poll_seconds': 20, 'idle_poll_seconds': 120, 'prevent_sleep': True,
        'frontlight_enabled': True, 'frontlight_max_level': 24,
        'attention': {'enabled': True, 'blinkIntervalSeconds': 1, 'blinkCount': 5,
                      'steadySeconds': 60, 'regionFlashSeconds': 5},
    },
}


class ConfigError(ValueError):
    pass


def expanded(value, home=None):
    home = Path(home) if home else Path.home()
    if value == '~':
        return home
    if value.startswith('~/'):
        return home / value[2:]
    return Path(os.path.expandvars(value)).absolute()


def merge(base, patch, trail=''):
    if not isinstance(patch, dict):
        raise ConfigError('Expected object: ' + trail)
    value = copy.deepcopy(base)
    for key, item in patch.items():
        if key not in base:
            raise ConfigError('Unknown configuration key: ' + trail + key)
        value[key] = merge(base[key], item, trail + key + '.') if isinstance(base[key], dict) else item
    return value


def integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ConfigError(f'{name} must be an integer in {low}..{high}')


def validate(config):
    if type(config['schema_version']) is not int or config['schema_version'] != 1:
        raise ConfigError('Unsupported schema_version')
    mac, kindle = config['mac'], config['kindle']
    for name in ('http_port', 'discovery_port'):
        integer(mac[name], 1024, 65535, 'mac.' + name)
    for name, low in (('quota_interval_seconds', 60), ('task_interval_seconds', 2)):
        integer(mac[name], low, 3600, 'mac.' + name)
    try:
        if ipaddress.ip_address(mac['listen_host']).version != 4:
            raise ValueError()
    except (ValueError, TypeError):
        raise ConfigError('mac.listen_host must be an IPv4 bind address') from None
    if not isinstance(mac['enabled_sources'], list) or not mac['enabled_sources'] or \
            any(x not in ('codex', 'zcode') for x in mac['enabled_sources']) or \
            len(set(mac['enabled_sources'])) != len(mac['enabled_sources']):
        raise ConfigError('enabled_sources must select codex and/or zcode without duplicates')
    for name in ('codex_home', 'zcode_home', 'runtime_dir', 'logs_dir'):
        if not isinstance(mac[name], str) or not mac[name] or '\x00' in mac[name]:
            raise ConfigError('Invalid path: mac.' + name)
    if mac['codex_executable'] is not None and (not isinstance(mac['codex_executable'], str) or not mac['codex_executable']):
        raise ConfigError('mac.codex_executable must be a path or null for auto detection')
    if not isinstance(mac['launch_agent_prefix'], str) or not re.fullmatch(r'[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)+', mac['launch_agent_prefix']):
        raise ConfigError('Invalid launch_agent_prefix')
    if not isinstance(mac['timezone'], str):
        raise ConfigError('timezone must be local or an IANA name')
    if mac['timezone'] != 'local':
        try:
            ZoneInfo(mac['timezone'])
        except (KeyError, ValueError):
            raise ConfigError('Unknown IANA timezone') from None
    for name in ('show_task_titles', 'zcode_account_queries'):
        if type(mac[name]) is not bool:
            raise ConfigError('mac.' + name + ' must be boolean')
    if mac['zcode_account_queries'] and 'zcode' not in mac['enabled_sources']:
        raise ConfigError('ZCode account queries require the zcode source to be enabled')
    for name in ('prevent_sleep', 'frontlight_enabled'):
        if type(kindle[name]) is not bool:
            raise ConfigError('kindle.' + name + ' must be boolean')
    if kindle['profile'] not in ('pw3', 'custom') or kindle['orientation'] not in ('U', 'L', 'R'):
        raise ConfigError('Unsupported Kindle profile or orientation')
    if not isinstance(kindle['server_host'], str):
        raise ConfigError('kindle.server_host must be text')
    if kindle['server_host']:
        try:
            address = ipaddress.ip_address(kindle['server_host'])
            if address.version != 4 or address.is_loopback or not (address.is_private or address.is_link_local):
                raise ValueError()
        except (ValueError, TypeError):
            raise ConfigError('kindle.server_host must be a private LAN IPv4 address or empty') from None
    integer(kindle['font_scale'], 80, 160, 'kindle.font_scale')
    if kindle['font_scale'] % 10:
        raise ConfigError('kindle.font_scale must use increments of 10')
    integer(kindle['active_poll_seconds'], 5, 3600, 'kindle.active_poll_seconds')
    integer(kindle['idle_poll_seconds'], kindle['active_poll_seconds'], 3600, 'kindle.idle_poll_seconds')
    integer(kindle['frontlight_max_level'], 1, 255, 'kindle.frontlight_max_level')
    attention = kindle['attention']
    if type(attention['enabled']) is not bool:
        raise ConfigError('kindle.attention.enabled must be boolean')
    for name, low, high in [('blinkIntervalSeconds', 1, 10), ('blinkCount', 0, 10),
                            ('steadySeconds', 1, 600), ('regionFlashSeconds', 0, 30)]:
        integer(attention[name], low, high, 'kindle.attention.' + name)
    return config


def load(path=None):
    value = json.loads(Path(path).read_text()) if path else {}
    return validate(merge(DEFAULTS, value))


def timezone_offset(name):
    now = datetime.datetime.now().astimezone() if name == 'local' else datetime.datetime.now(ZoneInfo(name))
    return int(now.utcoffset().total_seconds())
