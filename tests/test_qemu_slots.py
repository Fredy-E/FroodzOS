#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""qemu-slots.py: the markers of the seven starts, from canned console text (no emulator)."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('qemu_slots', ROOT / 'builder/public-image/qemu-slots.py')
MOD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MOD)
A, B = 'SLOT=archisolabel=KESTREL_A64_END\n', 'SLOT=archisolabel=FROODZ_B_END\n'
GOOD = {
    's1': A + 'signature verification failed\nCHANGED=1_END\nAPPLY=0_END\n',
    's2': B + 'one-shot slot (fz_try): none\n', 's3': A + 'REAPPLY=0_END\nROLLBACK=0_END\n',
    's4': B + 'fz-update: slot b marked good\nGOOD=0_END\n', 's5': B + 'BROKEN=0_END\n', 's6': 'no root\n',
    's7': B + 'known-good slot (fz_slot): b\n'}
REASONS = {label: 'powered-off' for label in GOOD if label != 's6'} | {'s6': 'deadline'}


class Markers(unittest.TestCase):
    def test_a_good_run_passes(self):
        self.assertEqual([], [k for k, v in MOD.evaluate(GOOD, REASONS).items() if not v])

    def test_every_wrong_start_is_seen(self):
        for label, text in (('s2', A), ('s3', B), ('s4', A), ('s6', A), ('s7', A), ('s7', '')):
            with self.subTest(label=label, text=text):
                self.assertFalse(all(MOD.evaluate(dict(GOOD, **{label: text}), REASONS).values()))

    def test_an_accepted_changed_manifest_or_a_stopped_run_fails(self):
        self.assertFalse(MOD.evaluate(dict(GOOD, s1=A + 'CHANGED=0_END\nAPPLY=0_END\n'), REASONS)['changed_manifest_refused'])
        self.assertFalse(all(MOD.evaluate({'s1': GOOD['s1']}, {'s1': 'powered-off'}).values()))
        self.assertFalse(MOD.evaluate(GOOD, dict(REASONS, s6='powered-off'))['broken_copy_reached_no_login'])

    def test_the_typed_commands_are_not_mistaken_for_results(self):
        typed = {label: '\n'.join(commands) for label, _, commands in MOD.STARTS}
        self.assertIsNone(MOD.slot_of(typed['s1']))
        self.assertFalse(MOD.evaluate(typed, REASONS)['good_update_applied'])

    def test_the_own_second_copy_of_an_image_is_used(self):
        def table(*names):
            return json.dumps({'partitiontable': {'partitions': [
                {'start': 2048 * (n + 1), 'size': 4096, 'name': name} for n, name in enumerate(names)]}})
        self.assertIsNone(MOD.second_copy(table('KESTREL_A64')))
        self.assertEqual((4096 * 512, 4096 * 512), MOD.second_copy(table('KESTREL_A64', 'FROODZ_B')))
        with self.assertRaises(SystemExit):
            MOD.second_copy(table('FROODZ_B', 'FROODZ_B'))


if __name__ == '__main__':
    unittest.main()
