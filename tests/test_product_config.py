import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from app_config import DEFAULTS, ConfigError, expanded, merge, validate, timezone_offset
from task_status import read_tasks


class ProductConfigTests(unittest.TestCase):
    def test_user_overrides_are_not_machine_specific(self):
        cfg = validate(merge(DEFAULTS, {'mac': {'http_port': 9797, 'discovery_port': 9799,
            'timezone': 'UTC', 'runtime_dir': '~/Custom Service'},
            'kindle': {'active_poll_seconds': 15, 'idle_poll_seconds': 180, 'frontlight_enabled': False}}))
        self.assertEqual(cfg['mac']['http_port'], 9797)
        self.assertEqual(expanded(cfg['mac']['runtime_dir'], Path('/temporary-user')), Path('/temporary-user/Custom Service'))
        self.assertEqual(timezone_offset('UTC'), 0)
        self.assertFalse(cfg['kindle']['frontlight_enabled'])
        self.assertEqual(DEFAULTS['mac']['http_port'], 8787)

    def test_invalid_configuration_is_rejected(self):
        for override in [{'mac': {'unexpected': 'x'}}, {'mac': {'http_port': True}},
                         {'mac': {'enabled_sources': ['codex', 'codex']}},
                         {'mac': {'timezone': 'Not/A_Zone'}}, {'kindle': {'server_host': 0}},
                         {'kindle': {'idle_poll_seconds': 5}}, {'kindle': {'font_scale': 101}},
                         {'mac': {'enabled_sources': ['codex'], 'zcode_account_queries': True}}]:
            with self.assertRaises(ConfigError):
                validate(merge(DEFAULTS, override))

    def test_disabled_source_does_not_read_other_accounts(self):
        with patch('task_status.codex_tasks', return_value={'available': True}) as codex, \
             patch('task_status.zcode_tasks') as zcode:
            value = read_tasks(codex_home=Path('/custom-codex'), enabled_sources=['codex'])
        codex.assert_called_once_with(Path('/custom-codex'))
        zcode.assert_not_called()
        self.assertFalse(value['zcode']['enabled'])
