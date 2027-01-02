#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-return (an unattended start always comes back to Windows) and the marks that switch it on."""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"


def load(name, folder):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(OVERLAY / folder / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


RET = load("fz-return", "usr/local/sbin")
DIAG = RET.fz_diag


class Marks(unittest.TestCase):
    """The menu setting written with a one-time start says whether that start has to come back by itself."""

    def test_a_test_entry_is_marked_and_the_windows_entry_is_not(self):
        variables = {"fz_slot": "a"}
        DIAG.menu_one_shot(variables, DIAG.SELFTEST_ENTRY_ID)
        self.assertEqual(variables, {"fz_slot": "a", "next_entry": DIAG.SELFTEST_ENTRY_ID, "fz_return": "1"})
        DIAG.menu_one_shot(variables, DIAG.WINDOWS_ENTRY_ID)
        self.assertEqual(variables, {"fz_slot": "a", "next_entry": DIAG.WINDOWS_ENTRY_ID})

    def test_clearing_removes_both(self):
        variables = {"next_entry": "x", "fz_return": "1", "fz_slot": "b"}
        DIAG.menu_no_one_shot(variables)
        self.assertEqual(variables, {"fz_slot": "b"})

    def test_staying_leaves_a_flag_for_the_watch(self):
        with tempfile.TemporaryDirectory() as folder:
            flag = os.path.join(folder, "stay")
            with mock.patch.object(DIAG, "RETURN_STAY", flag):
                self.assertFalse(RET.stay_asked())
                DIAG.keep_here()
                self.assertTrue(RET.stay_asked())


class Busy(unittest.TestCase):
    def working(self, jobs, states, held=()):
        def run(argv, timeout=30):
            if "show" in argv:
                return 0, jobs
            return 3, "\n".join(states)
        with mock.patch.object(DIAG, "run", run), mock.patch.object(RET, "locked", lambda p: os.path.basename(p) in held):
            return RET.busy()

    def test_nothing_running(self):
        self.assertEqual(self.working("0", ["inactive", "inactive", "inactive", "failed"]), [])

    def test_boot_jobs_units_and_locks_all_count(self):
        self.assertEqual(self.working("2", ["inactive", "active", "inactive", "activating"], held=("fz-04-all.lock",)),
                         ["boot-jobs=2", "fz-04-all-resume", "fz-update-cycle", "fz-04-all.lock"])

    @unittest.skipIf(sys.platform == "win32", "needs flock")
    def test_a_held_lock_is_seen(self):
        import fcntl
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "one.lock")
            self.assertFalse(RET.locked(path))
            with open(path, "w") as handle:
                self.assertFalse(RET.locked(path))
                fcntl.flock(handle, fcntl.LOCK_EX)
                self.assertTrue(RET.locked(path))


class Watch(unittest.TestCase):
    def watch(self, busy_until=0, stay_at=None):
        """Run the watch on a fake clock; returns (result, seconds passed, what was announced, how often it ended)."""
        now, said, ended = [100.0], [], []

        def sleep(seconds):
            now[0] += seconds

        with mock.patch.object(RET, "busy", lambda: ["fz-04-autorun"] if now[0] < busy_until else []), \
             mock.patch.object(RET, "stay_asked", lambda: stay_at is not None and now[0] >= stay_at), \
             mock.patch.object(RET, "heartbeat", lambda text: None), \
             mock.patch.object(RET, "arm_watchdog", lambda: "armed"), \
             mock.patch.object(RET, "stick_writable", lambda: None), \
             mock.patch.object(RET, "announce", said.append), \
             mock.patch.object(RET, "append_to_stick", lambda name, line: True), \
             mock.patch.object(RET, "end_start", lambda: ended.append(now[0]) or 0):
            result = RET.watch(sleep=sleep, clock=lambda: now[0])
        return result, now[0], said, len(ended)

    def test_no_test_brings_the_laptop_back(self):
        _, at, said, ended = self.watch()
        self.assertEqual(ended, 1)
        self.assertEqual(at, 100 + RET.IDLE_S + RET.WARN_S)
        self.assertIn("no test has run for 5 minutes", said[0])
        self.assertIn("sudo systemctl stop fz-return", said[0])

    def test_the_idle_time_starts_when_the_test_stops(self):
        _, at, _, ended = self.watch(busy_until=1000)
        self.assertEqual(ended, 1)
        self.assertGreaterEqual(at, 1000 + RET.IDLE_S)
        self.assertLessEqual(at, 1000 + RET.TICK_S + RET.IDLE_S + RET.WARN_S)

    def test_a_test_that_never_ends_is_cut_off(self):
        _, at, said, ended = self.watch(busy_until=10 ** 9)
        self.assertEqual(ended, 1)
        self.assertGreaterEqual(at, RET.CAP_S)
        self.assertIn("has lasted", said[0])

    def test_stay_ends_the_watch_without_a_restart(self):
        self.assertEqual(self.watch(stay_at=200)[3], 0)

    def test_stay_during_the_warning_still_counts(self):
        _, _, said, ended = self.watch(stay_at=100 + RET.IDLE_S + 10)
        self.assertEqual((len(said), ended), (1, 0))


class End(unittest.TestCase):
    def end(self, arranged, codes=(0,)):
        ran, cleared = [], []
        left = list(codes)
        with mock.patch.object(DIAG, "arrange_windows_restart", lambda: arranged), \
             mock.patch.object(RET, "stick_writable", lambda: None), \
             mock.patch.object(DIAG, "clear_next_boot_entry", lambda: cleared.append(True)), \
             mock.patch.object(DIAG, "run", lambda argv, timeout=30: ran.append(argv) or (left.pop(0), "")):
            rc = RET.end_start(sleep=lambda s: None)
        self.assertEqual(rc, codes[-1])
        return ran, cleared

    def test_restart_into_windows_when_it_can_be_arranged(self):
        self.assertEqual(self.end(True), ([["systemctl", "--no-block", "reboot"]], []))

    def test_power_off_rather_than_sit_when_it_cannot(self):
        self.assertEqual(self.end(False), ([["systemctl", "--no-block", "poweroff"]], []))

    def test_a_restart_that_fails_is_forced(self):
        ran, cleared = self.end(True, codes=(1, 124, 0))
        self.assertEqual(ran[1:], [["systemctl", "--force", "reboot"], ["systemctl", "--force", "--force", "reboot"]])
        self.assertEqual(cleared, [])

    def test_when_nothing_works_the_menu_setting_is_taken_back_and_the_failure_reported(self):
        self.assertEqual(self.end(True, codes=(1, 1, 1))[1], [True])


class ReadOnlyStick(unittest.TestCase):
    def test_the_stick_is_made_writable_before_the_next_start_is_set(self):
        order = []
        with mock.patch.object(DIAG, "running_copy_b", lambda: False), \
             mock.patch.object(DIAG, "ensure_stick_writable", lambda: order.append("writable") or (True, "")), \
             mock.patch.object(DIAG, "arrange_windows_restart", lambda: order.append("arrange") or True), \
             mock.patch.object(DIAG, "run", lambda argv, timeout=30: order.append(argv[-1]) or (0, "")):
            RET.end_start(sleep=lambda s: None)
        self.assertEqual(order, ["writable", "arrange", "reboot"])

    def test_copy_b_mounts_copy_a_itself(self):
        called = []
        with mock.patch.object(DIAG, "running_copy_b", lambda: True), \
             mock.patch.object(DIAG, "ensure_stick_writable", lambda: called.append(True) or (True, "")):
            RET.stick_writable()
        self.assertEqual(called, [])


class Arm(unittest.TestCase):
    def test_the_driver_is_loaded_and_systemd_asked_again(self):
        ran = []
        with mock.patch.object(DIAG, "run", lambda argv, timeout=30: ran.append(argv) or (0, "")), \
             mock.patch.object(DIAG, "read", lambda path: "active\n"):
            self.assertEqual(RET.arm_watchdog(), "hardware watchdog: active")
        self.assertEqual(ran[0], ["modprobe", "sbsa_gwdt"])
        self.assertEqual(ran[1][-3:], ["RuntimeWatchdogUSec", "t", "60000000"])


class WindowsArranged(unittest.TestCase):
    def arrange(self, firmware, menu, written=True):
        entries = []
        with mock.patch.object(DIAG, "windows_boots_next", lambda: firmware), \
             mock.patch.object(DIAG, "clear_next_boot_entry", lambda: entries.append(None)), \
             mock.patch.object(DIAG, "windows_entry_available", lambda: menu), \
             mock.patch.object(DIAG, "set_next_boot_entry", lambda e: entries.append(e) or (written, "")):
            return DIAG.arrange_windows_restart(), entries

    def test_firmware_then_menu_then_nothing(self):
        self.assertEqual(self.arrange(True, True), (True, [None]))
        self.assertEqual(self.arrange(False, True), (True, [DIAG.WINDOWS_ENTRY_ID]))
        self.assertEqual(self.arrange(False, True, written=False), (False, [DIAG.WINDOWS_ENTRY_ID]))
        self.assertEqual(self.arrange(False, False), (False, []))


class WatchdogCheck(unittest.TestCase):
    def prove(self, feed=None, stick=True):
        lines, ran, ended = [], [], []
        with mock.patch.object(RET, "append_to_stick", lambda name, line: lines.append(line) or stick), \
             mock.patch.object(RET, "feed_nothing", feed or (lambda sleep: None)), \
             mock.patch.object(RET, "end_start", lambda: ended.append(True) or 0), \
             mock.patch.object(RET.os, "sync", lambda: None, create=True), \
             mock.patch.object(DIAG, "ensure_stick_writable", lambda: (True, "")), \
             mock.patch.object(DIAG, "run", lambda argv, timeout=30: ran.append(argv) or (0, "")):
            RET.prove_watchdog()
        return lines, ran, len(ended)

    def test_a_laptop_that_is_still_alive_records_survived(self):
        lines, ran, ended = self.prove()
        self.assertTrue(lines[0].startswith("ARMED:"))
        self.assertTrue(lines[1].startswith("SURVIVED:"))
        self.assertEqual(ended, 1)
        self.assertIn(["mount", "-o", "remount,ro", DIAG.BOOTMNT], ran)
        self.assertTrue(any("RuntimeWatchdogUSec" in argv for argv in ran))

    def test_a_watchdog_that_cannot_be_opened_is_not_a_result(self):
        def feed(sleep):
            raise OSError("busy")
        self.assertTrue(self.prove(feed)[0][1].startswith("NOT RUN:"))

    def test_nothing_is_armed_when_the_stick_cannot_be_written(self):
        lines, ran, ended = self.prove(stick=False)
        self.assertEqual((len(lines), ran, ended), (1, [], 1))


class Wiring(unittest.TestCase):
    def test_the_image_installs_and_enables_the_guard(self):
        build = (ROOT / "builder/public-image/build-root.sh").read_text(encoding="utf-8")
        for name in ("usr/local/sbin/fz-return ", "etc/systemd/system/fz-return.service",
                     "etc/systemd/system/reboot.target.d/50-fz-return.conf",
                     "etc/systemd/system/poweroff.target.d/50-fz-return.conf",
                     "|usr/local/sbin/fz-return|", "multi-user.target.wants/fz-return.service"):
            self.assertIn(name, build)
        unit = (OVERLAY / "etc/systemd/system/fz-return.service").read_text(encoding="utf-8")
        self.assertIn("ConditionKernelCommandLine=fz_return=1\n", unit)
        self.assertIn("ExecStart=/usr/local/sbin/fz-return\n", unit)
        self.assertIn("Restart=on-failure\n", unit)
        self.assertNotIn("\nAfter=", unit)


if __name__ == "__main__":
    unittest.main()
