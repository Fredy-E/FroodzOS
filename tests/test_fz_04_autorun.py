#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-04-autorun: start the one-boot test by itself when Windows left a request on the stick."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin"
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


AUTO = load("fz-04-autorun")


def request(**kw):
    body = {"version": 1, "id": "20261207T100000Z", "created_epoch": int(time.time()), "load": False, "minutes": 10,
            "then": "windows"}
    body.update(kw)
    return json.dumps(body)


class Validate(unittest.TestCase):
    def test_a_good_request_is_cleaned(self):
        got, why = AUTO.validate(request())
        self.assertEqual((got, why), ({"id": "20261207T100000Z", "then": "windows", "load": False, "recovery": False,
                                       "gate05": False, "fan_compare": False, "android": False,
                                       "update_cycle": False, "minutes": 10.0,
                                       "rearm": False, "extra": [], "watchdog_proof": False}, ""))

    def test_defaults_when_optional_keys_are_missing(self):
        got, _ = AUTO.validate(json.dumps({"version": 1, "id": "abc", "created_epoch": int(time.time())}))
        self.assertEqual(got, {"id": "abc", "then": "poweroff", "load": False, "recovery": False, "gate05": False,
                               "fan_compare": False, "android": False, "update_cycle": False, "minutes": 10.0,
                               "rearm": False, "extra": [], "watchdog_proof": False})

    def test_extra_is_an_optional_list_of_known_ids(self):
        got, why = AUTO.validate(request(extra=["fan", "audio"]))
        self.assertEqual((got["extra"], why), (["fan", "audio"], ""))
        got, _ = AUTO.validate(json.dumps({"version": 1, "id": "abc", "created_epoch": int(time.time())}))
        self.assertEqual(got["extra"], [])
        got, why = AUTO.validate(request(extra=["fan", "fantest", "bluetooth", "audio", "speakers",
                                                "firewall", "keepguard", "openfiles"]))
        self.assertEqual(why, "")
        self.assertEqual(len(got["extra"]), 8)
        got, why = AUTO.validate(request(extra=["fan", "fantest", "bluetooth", "audio", "speakers",
                                                "firewall", "keepguard", "openfiles", "fan"]))
        self.assertIsNone(got)
        self.assertIn("repeats", why)
        for extra, fragment in (("fan", "list"), ([1], "unknown"), (["gpu"], "unknown"),
                                (["fan", "fan"], "repeats"), (["fan"] * 13, "at most 12")):
            with self.subTest(extra=extra):
                got, why = AUTO.validate(request(extra=extra))
                self.assertIsNone(got)
                self.assertIn(fragment, why)

    def test_gate05_defaults_the_load_to_45_minutes_and_keeps_the_bounds(self):
        got, _ = AUTO.validate(json.dumps({"version": 1, "id": "abc", "created_epoch": int(time.time()),
                                           "gate05": True, "load": True}))
        self.assertEqual(got["minutes"], 45.0)
        got, _ = AUTO.validate(request(gate05=True, load=True, minutes=12.5))
        self.assertEqual(got["minutes"], 12.5)
        for minutes in (0, 61):
            got, why = AUTO.validate(request(gate05=True, load=True, minutes=minutes))
            self.assertIsNone(got)
            self.assertIn("minutes must be", why)

    def test_things_that_are_refused(self):
        for raw, fragment in (
            ("{", "not valid JSON"),
            ("[1]", "not a JSON object"),
            (request(version=2), "unknown version"),
            (request(version=True), "unknown version"),
            (request(rearn=True), "unknown field"),
            (request(extra="x", other=1), "unknown field"),
            (json.dumps({"version": 1, "id": "abc"}), "created_epoch is missing"),
            ('{"version": 1, "id": "abc", "created_epoch": NaN}', "created_epoch must be a number"),
            ('{"version": 1, "id": "abc", "created_epoch": Infinity}', "created_epoch must be a number"),
            (request(id="../etc"), "unsafe id"),
            (request(id=""), "unsafe id"),
            (request(id="x" * 41), "unsafe id"),
            (request(id=5), "unsafe id"),
            (request(then="reboot"), "unknown ending"),
            (request(load="yes"), "load must be"),
            (request(recovery="yes"), "recovery must be"),
            (request(recovery=1), "recovery must be"),
            (request(gate05="yes"), "gate05 must be"),
            (request(gate05=1), "gate05 must be"),
            (request(android="yes"), "android must be"),
            (request(android=1), "android must be"),
            (request(rearm="yes"), "rearm must be"),
            (request(rearm=1), "rearm must be"),
            (request(minutes=0), "minutes must be"),
            (request(minutes=61), "minutes must be"),
            (request(minutes=True), "minutes must be"),
            (request(minutes="10"), "minutes must be"),
            (request(created_epoch="now"), "created_epoch"),
            (request(created_epoch=int(time.time()) - 13 * 3600), "stale"),
        ):
            with self.subTest(raw=raw[:60]):
                got, why = AUTO.validate(raw)
                self.assertIsNone(got)
                self.assertIn(fragment, why)

    def test_a_clock_a_few_hours_off_is_still_accepted(self):
        got, _ = AUTO.validate(request(created_epoch=int(time.time()) - 2 * 3600))
        self.assertIsNotNone(got)

    def test_a_clock_that_is_still_behind_does_not_refuse_the_request(self):
        # until the network sets it, the laptop's clock can start at the day the image was built
        for days in (0.1, 1, 30):
            got, why = AUTO.validate(request(created_epoch=int(time.time() + days * 86400)))
            self.assertIsNotNone(got, why)


class WatchdogCheckRequest(unittest.TestCase):
    def test_the_watchdog_check_is_a_start_of_its_own(self):
        got, why = AUTO.validate(request(watchdog_proof=True))
        self.assertEqual((why, got["watchdog_proof"]), ("", True))
        for other in ({"load": True}, {"recovery": True}, {"android": True}, {"extra": ["fan"]}, {"update_cycle": True}):
            got, why = AUTO.validate(request(watchdog_proof=True, **other))
            self.assertIsNone(got, other)
            self.assertIn("watchdog_proof", why)
        self.assertIsNone(AUTO.validate(request(watchdog_proof="yes"))[0])


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and a fake child")
class Run(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-autorun-test-")
        self.addCleanup(self.temp.cleanup)
        self.mnt = Path(self.temp.name)
        self.dir = self.mnt / "FroodzOS-autorun"
        self.dir.mkdir()
        self.calls = []
        self.request_present_at_start = []
        self.writable = (True, "")
        for patcher in (
            mock.patch.object(AUTO.fz_diag, "BOOTMNT", str(self.mnt)),
            mock.patch.object(AUTO, "is_root", lambda: True),
            mock.patch.object(AUTO.fz_diag, "boot_id", lambda: "boot-one"),
            mock.patch.object(AUTO.fz_diag, "PERSIST", str(self.mnt / "no-persist")),
            mock.patch.object(AUTO.fz_diag, "ensure_stick_writable", lambda: self.writable),
            mock.patch.object(AUTO, "all_tool", lambda: "/usr/local/bin/fz-04-all"),
            mock.patch.object(AUTO.subprocess, "call", self.fake_call),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_call(self, argv):
        self.calls.append(list(argv))
        self.request_present_at_start.append((self.dir / "request.json").exists())
        return self.rc

    rc = 0

    def gave_up(self, then, rc):
        """Run one request whose test tool ends with rc; return the programs run afterwards and the next-boot entries."""
        ran, entries = [], []
        self.rc = rc
        with mock.patch.object(AUTO.fz_diag, "run", lambda argv, timeout=30: (ran.append(argv), (0, ""))[1]), \
             mock.patch.object(AUTO.fz_diag, "windows_boots_next", lambda: False), \
             mock.patch.object(AUTO.fz_diag, "windows_entry_available", lambda: True), \
             mock.patch.object(AUTO.fz_diag, "set_next_boot_entry", lambda e: (entries.append(e), (True, ""))[1]), \
             mock.patch.object(AUTO.time, "sleep", lambda s: None):
            self.put(request(then=then))
            self.run_main()
        return ran, entries

    def test_a_refused_start_goes_back_to_windows_instead_of_staying_on_the_console(self):
        ran, entries = self.gave_up("windows", 2)
        self.assertEqual(ran, [["systemctl", "--no-block", "reboot"]])
        self.assertEqual(entries, [AUTO.fz_diag.WINDOWS_ENTRY_ID])

    def test_a_refused_start_powers_off_or_stays_as_requested(self):
        self.assertEqual(self.gave_up("poweroff", 2), ([["systemctl", "--no-block", "poweroff"]], []))
        self.assertEqual(self.gave_up("stay", 2), ([], []))

    def test_a_test_that_ran_is_left_alone_whatever_it_returns(self):
        for rc in (0, 1, 3):
            self.assertEqual(self.gave_up("windows", rc), ([], []))

    def test_a_refused_start_asked_to_stay_tells_the_return_guard(self):
        kept = []
        with mock.patch.object(AUTO.fz_diag, "keep_here", lambda: kept.append(True)):
            self.gave_up("stay", 2)
        self.assertEqual(kept, [True])

    def test_the_watchdog_check_runs_only_the_return_tool(self):
        with mock.patch.object(AUTO, "return_tool", lambda: "/usr/local/sbin/fz-return"):
            self.put(request(watchdog_proof=True))
            self.run_main()
        self.assertEqual(self.calls, [["/usr/local/sbin/fz-return", "--prove-watchdog"]])

    def put(self, raw):
        (self.dir / "request.json").write_text(raw)

    def run_main(self, argv=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = AUTO.main(argv or [])
        return rc, out.getvalue(), err.getvalue()

    def done(self):
        return sorted((self.dir / "done").glob("*.json"))

    def test_no_request_does_nothing_silently(self):
        rc, out, err = self.run_main()
        self.assertEqual((rc, self.calls, out, err), (0, [], "", ""))

    def test_a_request_starts_the_one_boot_test_with_the_requested_ending(self):
        self.put(request())
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows"]])
        self.assertIn("accepted", out)

    def test_rearm_is_passed_on_as_the_option_and_never_by_default(self):
        self.put(request(rearm=True))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows", "--rearm-bootnext"]])
        self.calls.clear()
        self.put(request(rearm=False))
        self.run_main()
        self.assertNotIn("--rearm-bootnext", self.calls[0])

    def test_recovery_is_passed_on_only_when_the_request_asks_for_it(self):
        self.put(request(recovery=True))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows", "--recovery"]])
        self.calls.clear()
        self.put(request())
        self.run_main()
        self.assertNotIn("--recovery", self.calls[0])

    def test_gate05_and_android_are_passed_on_only_when_the_request_asks_for_them(self):
        self.put(request(gate05=True, load=True, minutes=45, android=True))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows",
                                       "--gate05", "--minutes", "45", "--android"]])
        self.calls.clear()
        self.put(request())
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows"]])

    def test_check_names_the_gate05_and_android_legs_only_when_present(self):
        self.put(request(gate05=True, load=True, android=True))
        _, out, _ = self.run_main(["--check"])
        self.assertIn("0.5 load gate", out)
        self.assertIn("Android app lifecycle check", out)
        self.put(request())
        _, out, _ = self.run_main(["--check"])
        self.assertNotIn("0.5 load gate", out)
        self.assertNotIn("Android app", out)

    def test_check_names_the_rearm(self):
        self.put(request(rearm=True, recovery=True))
        _, out, _ = self.run_main(["--check"])
        self.assertIn("one-time start set again", out)
        self.assertIn("recovery check", out)
        self.put(request())
        _, out, _ = self.run_main(["--check"])
        self.assertNotIn("one-time start", out)
        self.assertNotIn("recovery check", out)

    def test_extra_is_passed_on_with_the_request_id_only_when_present(self):
        self.put(request(id="run7", extra=["fan", "audio"]))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows",
                                       "--extra", "fan,audio", "--request-id", "run7"]])
        self.calls.clear()
        self.put(request(extra=[]))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows"]])

    def test_check_names_extra_tests_only_when_present(self):
        self.put(request(extra=["fan", "bluetooth"]))
        _, out, _ = self.run_main(["--check"])
        self.assertIn("extra tests", out)
        self.assertIn("fan, bluetooth", out)
        self.put(request())
        _, out, _ = self.run_main(["--check"])
        self.assertNotIn("extra tests", out)

    def test_the_request_is_set_aside_before_anything_starts(self):
        self.put(request(id="run1"))
        self.run_main()
        self.assertEqual(self.request_present_at_start, [False])
        self.assertFalse((self.dir / "request.json").exists())
        (path,) = self.done()
        body = json.loads(path.read_text())
        self.assertEqual((body["id"], body["outcome"], body["boot_id"]), ("run1", "started", "boot-one"))
        self.assertTrue(path.name.startswith("run1-"))

    def test_the_second_start_finds_nothing(self):
        self.put(request())
        self.run_main()
        self.calls.clear()
        self.run_main()
        self.assertEqual(self.calls, [])

    def test_load_and_minutes_are_passed_on(self):
        self.put(request(load=True, minutes=12.5, then="poweroff"))
        self.run_main()
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "poweroff", "--load", "--minutes", "12.5"]])

    def test_a_refused_request_is_set_aside_and_nothing_starts(self):
        self.put(request(then="format-the-disk"))
        rc, out, _ = self.run_main()
        self.assertEqual((rc, len(self.calls)), (1, 1))
        self.assert_notice("refused")
        self.assertIn("refused", out)
        self.assertFalse((self.dir / "request.json").exists())
        (path,) = self.done()
        self.assertIn("unknown ending", json.loads(path.read_text()).get("outcome", "") or path.read_text())

    def test_nothing_starts_when_the_request_cannot_be_moved_away(self):
        self.put(request())
        with mock.patch.object(AUTO.os, "replace", mock.Mock(side_effect=OSError("read-only file system"))):
            rc, out, _ = self.run_main()
        self.assertEqual((rc, len(self.calls)), (1, 1))
        self.assert_notice("read-only file system")
        self.assertIn("not starting", out)
        self.assertTrue((self.dir / "request.json").exists())

    def assert_notice(self, fragment):
        """The only thing that ran is the message on the desktop, and the reason is kept on the stick."""
        self.assertEqual(self.calls[0][:2], ["/usr/local/bin/fz-04-all", "--notice"])
        self.assertIn(fragment, self.calls[0][2])
        self.assertIn("NOT STARTED", (self.dir / "last-result.txt").read_text())

    def test_a_stick_that_stays_read_only_is_reported_and_the_request_is_kept(self):
        self.put(request())
        self.writable = (False, "the boot stick is read-only and could not be made writable (x)")
        rc, _, _ = self.run_main()
        self.assertEqual((rc, len(self.calls)), (1, 1))
        self.assert_notice("could not be made writable")
        self.assertTrue((self.dir / "request.json").exists())

    def test_a_start_is_recorded_for_the_report_in_windows(self):
        self.put(request(id="run9"))
        self.run_main()
        self.assertIn("started request run9", (self.dir / "last-result.txt").read_text())

    def test_refuses_without_root(self):
        self.put(request())
        with mock.patch.object(AUTO, "is_root", lambda: False):
            rc, _, err = self.run_main()
        self.assertEqual((rc, self.calls), (2, []))
        self.assertIn("root", err)
        self.assertTrue((self.dir / "request.json").exists())

    def test_check_shows_a_pending_request_and_changes_nothing(self):
        self.put(request(load=True, minutes=7))
        rc, out, _ = self.run_main(["--check"])
        self.assertEqual(rc, 0)
        self.assertIn("pending", out)
        self.assertIn("7 min", out)
        self.assertTrue((self.dir / "request.json").exists())
        self.assertEqual(self.calls, [])

    def test_check_with_nothing_or_a_bad_request(self):
        rc, out, _ = self.run_main(["--check"])
        self.assertIn("no request", out)
        self.put("{")
        rc, out, _ = self.run_main(["--check"])
        self.assertIn("would be refused", out)
        self.assertTrue((self.dir / "request.json").exists())


class CopyB(unittest.TestCase):
    """When copy B runs, the request on copy A is still found, run once and archived on copy A."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-autorun-copy-b-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.b = base / "slot_b"
        self.a = base / "slot_a"
        (self.b / "EFI" / "Linux").mkdir(parents=True)
        (self.b / "froodzos" / "aarch64").mkdir(parents=True)
        (self.a / "boot" / "grub").mkdir(parents=True)
        (self.a / "FroodzOS-autorun").mkdir()
        (self.a / "boot" / "grub" / "grubenv").write_bytes(AUTO.fz_diag.grubenv_encode({"fz_slot": "b"}))
        self.mounts = base / "mounts"
        self.mounts.write_text("", encoding="utf-8")
        self.cmdline = base / "cmdline"
        self.cmdline.write_text("archisolabel=FROODZ_B\n", encoding="utf-8")
        self.calls = []
        self.cmds = []
        self.mount_dev = ""
        rows = (("/dev/sdb", "", "", ""),
                ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
                ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""))
        lsblk = "\n".join('NAME="%s" PKNAME="%s" LABEL="%s" UUID=""' % row[:3] for row in rows) + "\n"
        for name in ("FZ_DIAG_LSBLK", "FZ_DIAG_LSBLK_OUTPUT", "FZ_DIAG_LSBLK_OUTPUT_FILE",
                     "FZ_DIAG_BOOT_DEV", "FZ_DIAG_MOUNTS", "FZ_DIAG_CMDLINE", "FZ_UPDATE_LOCK"):
            self.addCleanup(os.environ.pop, name, None)
        os.environ["FZ_DIAG_MOUNTS"] = str(self.mounts)
        os.environ["FZ_DIAG_CMDLINE"] = str(self.cmdline)
        os.environ["FZ_DIAG_BOOT_DEV"] = "/dev/sdb2"
        os.environ["FZ_DIAG_LSBLK_OUTPUT"] = lsblk
        os.environ["FZ_UPDATE_LOCK"] = str(base / "update.lock")
        for patcher in (
            mock.patch.object(AUTO.fz_diag, "BOOTMNT", str(self.b)),
            mock.patch.object(AUTO.fz_diag, "COPY_A_DIR", str(self.a)),
            mock.patch.object(AUTO.fz_diag, "_root_ok", lambda: True),  # the suite runs as a normal user
            mock.patch.object(AUTO.fz_diag, "_COPY_A_OPEN", {"path": None, "device": None,
                                                             "write": False, "depth": 0}),
            mock.patch.object(AUTO.fz_diag, "_STICK_LOCK", {"path": None, "handle": None, "depth": 0}),
            mock.patch.object(AUTO.fz_diag, "run", self.fake_run),
            mock.patch.object(AUTO, "is_root", lambda: True),
            mock.patch.object(AUTO.fz_diag, "boot_id", lambda: "boot-b"),
            mock.patch.object(AUTO.fz_diag, "PERSIST", str(base / "no-persist")),
            mock.patch.object(AUTO.fz_diag, "ensure_stick_writable", lambda: (True, "")),
            mock.patch.object(AUTO, "all_tool", lambda: "/usr/local/bin/fz-04-all"),
            mock.patch.object(AUTO.subprocess, "call", self.fake_call),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, argv, timeout=30):
        self.cmds.append(list(argv))
        if argv[:2] == ["mount", "-o"] and len(argv) == 5 and argv[2] in ("noatime,ro", "noatime,rw"):
            self.mount_dev = argv[3]
            mode = "rw" if argv[2].endswith("rw") else "ro"
            self.mounts.write_text("%s %s vfat %s 0 0\n" % (argv[3], argv[4], mode), encoding="utf-8")
            return 0, ""
        if argv[:1] == ["umount"] and len(argv) == 2:
            lines = [line for line in self.mounts.read_text(encoding="utf-8").splitlines()
                     if len(line.split()) < 2 or line.split()[1] != argv[1]]
            self.mounts.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
            return 0, ""
        return 1, "unexpected command"

    def fake_call(self, argv):
        self.calls.append(list(argv))
        self.request_present_at_start = (self.a / "FroodzOS-autorun" / "request.json").exists()
        return 0

    def run_main(self, argv=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = AUTO.main(argv or [])
        return rc, out.getvalue(), err.getvalue()

    def test_a_request_is_found_run_once_and_archived_on_copy_a_while_b_runs(self):
        (self.a / "FroodzOS-autorun" / "request.json").write_text(request(id="runb"))
        rc, out, err = self.run_main()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("accepted", out)
        self.assertEqual(self.calls, [["/usr/local/bin/fz-04-all", "--auto", "--then", "windows"]])
        self.assertFalse(self.request_present_at_start)
        self.assertFalse((self.a / "FroodzOS-autorun" / "request.json").exists())
        (done,) = list((self.a / "FroodzOS-autorun" / "done").glob("*.json"))
        body = json.loads(done.read_text())
        self.assertEqual((body["id"], body["outcome"], body["boot_id"]), ("runb", "started", "boot-b"))
        self.assertIn("started request runb", (self.a / "FroodzOS-autorun" / "last-result.txt").read_text())
        self.assertFalse((self.b / "FroodzOS-autorun").exists())
        self.assertEqual(self.cmds[0], ["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.a)])
        self.assertIn(["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.a)], self.cmds)
        self.assertEqual(self.cmds[-1], ["umount", str(self.a)])
        self.assertEqual(self.mounts.read_text(encoding="utf-8"), "")
        self.assertEqual(self.cmds.count(["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.a)]), 1)
        self.assertEqual(self.cmds.count(["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.a)]), 2)
        self.assertEqual(self.cmds.count(["umount", str(self.a)]), 3)
        before = len(self.cmds)
        rc, out, err = self.run_main()
        self.assertEqual((rc, out, err, len(self.calls)), (0, "", "", 1))
        self.assertEqual(self.cmds[before:], [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.a)],
                                             ["umount", str(self.a)]])
        self.assertEqual(self.mounts.read_text(encoding="utf-8"), "")
        self.assertFalse((self.b / "FroodzOS-autorun").exists())

    def test_no_request_on_copy_a_is_silent_and_changes_nothing(self):
        rc, out, err = self.run_main()
        self.assertEqual((rc, out, err, self.calls), (0, "", "", []))
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.a)],
                                     ["umount", str(self.a)]])
        self.assertEqual(self.mounts.read_text(encoding="utf-8"), "")
        self.assertFalse((self.a / "FroodzOS-autorun" / "last-result.txt").exists())
        self.assertFalse((self.a / "FroodzOS-autorun" / "done").exists())
        self.assertFalse((self.b / "FroodzOS-autorun").exists())

    def test_a_refused_copy_a_means_no_request_and_no_mount(self):
        rows = (("/dev/sdb", "", "", ""), ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""))
        lsblk = "\n".join('NAME="%s" PKNAME="%s" LABEL="%s" UUID=""' % row[:3] for row in rows) + "\n"
        os.environ["FZ_DIAG_LSBLK_OUTPUT"] = lsblk
        rc, out, err = self.run_main()
        self.assertEqual((rc, out, self.calls, self.cmds), (0, "", [], []))
        self.assertIn("copy A cannot be opened", err)


class Wiring(unittest.TestCase):
    def test_the_unit_runs_on_a_test_entry_with_persistence_and_checks_for_the_request_itself(self):
        unit = (OVERLAY / "etc/systemd/system/fz-04-autorun.service").read_text()
        self.assertIn("ConditionKernelCommandLine=fz_test_autorun=1", unit)
        self.assertIn("ConditionKernelCommandLine=fz_persist=1", unit)
        self.assertNotIn("ConditionPathExists=", unit)   # copy A may be the other partition when B runs
        self.assertIn("ExecStart=/usr/local/bin/fz-04-autorun", unit)
        # the older private hook (fz-stick-autorun, flag fz_autorun=1) must stay a separate thing
        self.assertNotIn("fz_autorun=1", unit)

    def test_build_root_installs_the_tool_the_unit_and_the_enable_link(self):
        build = (ROOT / "builder/public-image/build-root.sh").read_text()
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        modes = next(line for line in build.splitlines() if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/bin/fz-04-autorun ", install)
        self.assertIn(" etc/systemd/system/fz-04-autorun.service ", install)
        self.assertIn("usr/local/bin/fz-04-autorun|", modes)
        self.assertRegex(build, r'ln -sf \.\./fz-04-autorun\.service "\$BASE/merged/etc/systemd/system/multi-user\.target\.wants/')

    def test_the_request_folder_is_not_the_old_addons_folder(self):
        self.assertTrue(AUTO.autorun_dir().endswith("FroodzOS-autorun"))
        self.assertNotIn("FroodzOS-addons", AUTO.request_path())


if __name__ == "__main__":
    unittest.main()
