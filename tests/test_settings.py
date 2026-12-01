import json
import os
import re
import types
import unittest
from unittest import mock

import lights
import settings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = "secret-token-value"
BASE = {'STREAMLABS_TOKEN': TOKEN, 'BRIDGE_IP': '10.0.0.2', 'GROUP_ID': '1'}


def load(env=None, config=None):
    """settings.load() with only the given environment and config.py values (never the real config.py)."""
    with mock.patch.dict(os.environ, env or {}, clear=True), \
            mock.patch.object(settings, 'config', types.SimpleNamespace(**(config or {}))):
        return settings.load()


def errors(env=None, config=None):
    """The exit message settings.load() stops with."""
    try:
        load(env, config)
    except SystemExit as e:
        return str(e.code)
    raise AssertionError("settings.load() did not exit")


class LoadTest(unittest.TestCase):
    def test_defaults_match_original_behaviour(self):
        values = load(BASE)
        self.assertEqual(values['GROUP_ID'], 1)
        self.assertEqual(values['PULSE_COUNT'], lights.PULSE_COUNT)
        self.assertEqual(values['COOLDOWN_SECONDS'], lights.COOLDOWN_DURATION)
        for name, effect in lights.EFFECTS.items():
            self.assertEqual(values[f'COLOR_{name.upper()}'], effect['hue'])

    def test_blank_env_falls_back_to_config_then_default(self):
        values = load(dict(BASE, PULSE_COUNT='  ', COLOR_RAID=''), {'PULSE_COUNT': 5})
        self.assertEqual(values['PULSE_COUNT'], 5)
        self.assertEqual(values['COLOR_RAID'], 0)

    def test_env_wins_over_config(self):
        values = load(dict(BASE, COOLDOWN_SECONDS='0.5', COLOR_BITS='100'), {'COOLDOWN_SECONDS': 9})
        self.assertEqual(values['COOLDOWN_SECONDS'], 0.5)
        self.assertEqual(values['COLOR_BITS'], 100)

    def test_required_from_config_file(self):
        values = load(config={'STREAMLABS_TOKEN': TOKEN, 'BRIDGE_IP': 'x', 'GROUP_ID': 0})
        self.assertEqual(values['GROUP_ID'], 0)

    def test_every_problem_reported_once_without_token(self):
        text = errors(dict(BASE, GROUP_ID='abc', PULSE_COUNT='0', COLOR_FOLLOW='70000',
                           COOLDOWN_SECONDS='nan', COLOR_RAID='red'))
        lines = text.splitlines()
        self.assertEqual(len(lines), 5, text)
        for name in ('GROUP_ID', 'PULSE_COUNT', 'COLOR_FOLLOW', 'COOLDOWN_SECONDS', 'COLOR_RAID'):
            self.assertEqual(sum(f"'{name}'" in line for line in lines), 1, text)
        self.assertTrue(all(line.startswith("[Settings] ") for line in lines))
        self.assertNotIn(TOKEN, text)

    def test_missing_required(self):
        text = errors()
        for name in ('STREAMLABS_TOKEN', 'BRIDGE_IP', 'GROUP_ID'):
            self.assertIn(f"Missing '{name}'", text)

    def test_placeholder_token(self):
        self.assertIn("placeholder", errors(dict(BASE, STREAMLABS_TOKEN=settings.TOKEN_PLACEHOLDER)))

    def test_whole_numbers_only(self):
        self.assertIn("whole number", errors(dict(BASE, PULSE_COUNT='2.5')))


class OptionalTest(unittest.TestCase):
    def test_default_and_range(self):
        with mock.patch.dict(os.environ, {'X_SET': '4'}, clear=True), \
                mock.patch.object(settings, 'config', None):
            self.assertEqual(settings.optional('X_UNSET', 7, int, 1, 10), 7)
            self.assertEqual(settings.optional('X_SET', 7, int, 1, 10), 4)
            with self.assertRaises(SystemExit) as cm:
                settings.optional('X_SET', 7, int, 5, 10)
            self.assertIn("'X_SET'", str(cm.exception.code))


class FlashModeTest(unittest.TestCase):
    def test_default_and_values(self):
        self.assertEqual(load(BASE)['FLASH_MODE'], 'pulse')
        self.assertEqual(load(dict(BASE, FLASH_MODE=' Signaling '))['FLASH_MODE'], 'signaling')

    def test_bad_value(self):
        self.assertIn("'FLASH_MODE' must be one of pulse, signaling", errors(dict(BASE, FLASH_MODE='strobe')))


class NamesInSyncTest(unittest.TestCase):
    def test_every_setting_in_egg_config_example_and_readme(self):
        with open(os.path.join(ROOT, 'egg-hue-lights.json'), encoding='utf-8') as f:
            egg = {v['env_variable'] for v in json.load(f)['variables']}
        with open(os.path.join(ROOT, 'config.example.py'), encoding='utf-8') as f:
            example = set(re.findall(r'^#?\s*([A-Z_]+)\s*=', f.read(), re.M))
        with open(os.path.join(ROOT, 'README.md'), encoding='utf-8') as f:
            readme = f.read()
        for name in list(BASE) + list(settings.OPTIONAL) + list(settings.CHOICES):
            self.assertIn(name, egg)
            self.assertIn(name, example)
            self.assertIn(f"`{name}`", readme)
        for name in lights.EFFECTS:
            self.assertIn(f'COLOR_{name.upper()}', settings.OPTIONAL)


if __name__ == '__main__':
    unittest.main()
