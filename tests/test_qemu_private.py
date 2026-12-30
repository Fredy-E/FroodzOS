# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure parts of the fz-private emulator check; no emulator is started."""
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'builder/public-image/qemu-private.py'
spec = importlib.util.spec_from_file_location('qemu_private', SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class QemuPrivate(unittest.TestCase):
    def good(self):
        return ''.join('CHECK_%s=yes_END\n' % name for name in tool.CHECKS) + 'GUEST_RC=0_END\n'

    def test_all_checks_are_needed(self):
        self.assertTrue(all(tool.evaluate(self.good(), 'powered-off').values()))
        for name in tool.CHECKS:
            for text in (self.good().replace('CHECK_%s=yes' % name, 'CHECK_%s=no' % name),
                         self.good().replace('CHECK_%s=yes_END\n' % name, '')):
                self.assertFalse(tool.evaluate(text, 'powered-off')[name], name)

    def test_crash_or_no_power_off_is_not_a_pass(self):
        self.assertFalse(tool.evaluate(self.good().replace('GUEST_RC=0', 'GUEST_RC=1'), 'powered-off')['guest_finished'])
        self.assertFalse(tool.evaluate(self.good(), 'deadline')['powered_off'])

    def test_guest_script_is_valid_and_reports_every_check(self):
        compile(tool.GUEST, 'guest', 'exec')
        for name in tool.CHECKS:
            self.assertIn('check("%s"' % name, tool.GUEST)


if __name__ == '__main__':
    unittest.main()
