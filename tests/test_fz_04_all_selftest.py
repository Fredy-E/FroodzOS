#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-04-all on the release menu: the restart in the middle must start the self-test entry again, not the desktop."""
import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import test_fz_04_all as T

ALL = T.ALL
RELEASE_MENU = (T.GRUB_CFG_WITH_WINDOWS
                + "menuentry 'FroodzOS - 0.4 self-test (restarts once)' --id fz_selftest {\n    boot\n}\n")


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class SelfTestEntry(T.Base):
    def setUp(self):
        super().setUp()
        self.bootmnt = Path(self.temp.name) / "bootmnt"
        (self.bootmnt / "boot" / "grub").mkdir(parents=True)
        self.cfg = self.bootmnt / "boot" / "grub" / "grub.cfg"
        self.cfg.write_text(RELEASE_MENU)
        self.envfile = self.bootmnt / "boot" / "grub" / "grubenv"
        self.envfile.write_bytes(ALL.fz_diag.grubenv_encode({"saved_entry": "0"}))
        persist = str(self.persist)
        for patcher in (mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.bootmnt)),
                        mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(self.bootmnt)))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def env(self):
        return ALL.fz_diag.grubenv_decode(self.envfile.read_bytes())

    def test_the_middle_restart_selects_the_self_test_entry_once(self):
        rc, out, _ = self.call(ALL.start)
        self.assertEqual(rc, 0)
        self.assertEqual(self.env(), {"next_entry": "fz_selftest", "fz_return": "1", "saved_entry": "0"})
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        self.assertIn("self-test entry once", out)

    def test_a_cold_start_selects_it_too(self):
        rc, _, _ = self.call(ALL.start, cold=True)
        self.assertEqual(rc, 0)
        self.assertEqual(self.env().get("next_entry"), "fz_selftest")
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])

    def test_an_older_menu_without_the_entry_is_left_alone(self):
        self.cfg.write_text(T.GRUB_CFG_WITH_WINDOWS)
        rc, out, _ = self.call(ALL.start)
        self.assertEqual(rc, 0)
        self.assertEqual(self.env(), {"saved_entry": "0"})
        self.assertNotIn("self-test entry", out)

    def test_no_reboot_never_touches_the_menu_setting(self):
        self.call(ALL.start, no_reboot=True)
        self.assertEqual(self.env(), {"saved_entry": "0"})

    def test_a_cancelled_countdown_leaves_nothing_behind(self):
        def stop(_seconds):
            raise KeyboardInterrupt
        with redirect_stdout(io.StringIO()):
            rc = ALL.start(T.args(delay=5), sleep=stop)
        self.assertEqual(rc, 130)
        self.assertEqual(self.env(), {"saved_entry": "0"})

    def test_a_failing_restart_command_takes_the_setting_back(self):
        with mock.patch.object(ALL, "systemctl", lambda *a: (1, "Failed")):
            rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 1)
        self.assertEqual(self.env(), {"saved_entry": "0"})
        self.assertIn("command failed", err)

    def test_a_stopped_restart_takes_the_setting_back(self):
        def stopped(*argv):
            raise KeyboardInterrupt
        with mock.patch.object(ALL, "systemctl", stopped):
            rc, _, _ = self.call(ALL.start)
        self.assertEqual(rc, 130)
        self.assertEqual(self.env(), {"saved_entry": "0"})

    def test_a_menu_that_cannot_be_set_stops_an_unattended_run_before_the_restart(self):
        with mock.patch.object(ALL.fz_diag, "arm_one_shot_restart", lambda: (True, "")), \
                mock.patch.object(ALL.fz_diag, "disarm_one_shot_restart", lambda: True), \
                mock.patch.object(ALL.fz_diag, "set_next_boot_entry", lambda entry: (False, "the boot medium is read-only")):
            rc, out, _ = self.call(ALL.start, rearm_bootnext=True)
        self.assertEqual(rc, 1)
        self.assertNotIn(["--no-block", "reboot"], self.systemctl)
        self.assertIn("cannot follow a restart", out)
        self.assertIn("could not be set to start the self-test entry", out)

    def test_a_menu_that_cannot_be_set_only_warns_a_hand_started_run(self):
        err = io.StringIO()
        with mock.patch.object(ALL.fz_diag, "set_next_boot_entry", lambda entry: (False, "the boot medium is read-only")), \
                redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = ALL.start(T.args(), sleep=lambda s: None)
        self.assertEqual(rc, 0)
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        self.assertIn("Choose it in the menu yourself", err.getvalue())

    def test_the_last_step_still_goes_back_to_windows_through_the_menu(self):
        self.call(ALL.start, no_reboot=True, then="windows")
        self.boot_ids.append("boot-two")
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.env().get("next_entry"), "fz_windows")


if __name__ == "__main__":
    unittest.main()
