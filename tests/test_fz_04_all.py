#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-04-all: the one-command 0.4 test (first half, automatic restart, second half, optional load)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import struct
import sys
import tempfile
import time
import unittest
from argparse import Namespace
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


ALL = load("fz-04-all")
REAL_NOTIFY, REAL_SETTLE = ALL.notify, ALL.settle   # the fixtures below replace them on the module

B1_TEXT = ("FroodzOS 0.4 B1 diagnostics\n[PASS] x\nStage 1 verdict: PASS (pass 40)\n\n"
           "B1 verdict: INCOMPLETE (pass 47, fail 0, skip 14)\nReport: /bm/Logs/b1/fz-04-boot1-1.json, "
           "/bm/Logs/b1/fz-04-boot1-1.txt\nNEXT: shut down\n")
B2_TEXT = "\nB2 verdict: INCOMPLETE (pass 32, fail 0)\nReport: /bm/Logs/b2/fz-04-boot2-1.json\nNEXT: shut down\n"
LOAD_TEXT = "\nB1-load verdict: PASS (pass 3, fail 0)\nReport: /bm/Logs/b2/fz-04-boot1-2.json\n"


def args(**kw):
    base = dict(load=False, minutes=10.0, abort_c=100.0, cold=False, no_reboot=False, no_poweroff=False, delay=0,
                status=False, cancel=False, resume=False, then="poweroff", auto=False, rearm_bootnext=False,
                recovery=False, gate05=False, android=False)
    base.update(kw)
    return Namespace(**base)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-all-test-")
        self.addCleanup(self.temp.cleanup)
        self.persist = Path(self.temp.name) / "persist"
        (self.persist / "accept").mkdir(parents=True)
        self.out = Path(self.temp.name) / "logs"
        self.out.mkdir()
        self.runs = []      # (tool name, args)
        self.systemctl = []  # systemctl arguments
        self.texts = {"b1": B1_TEXT, "b2": B2_TEXT, "load": LOAD_TEXT}
        self.boot_ids = ["boot-one"]
        self.graphics_active = [False]
        self.efivars = Path(self.temp.name) / "efivars"     # absent unless a test makes it: no firmware variables
        self.notices = []
        for patcher in (
            mock.patch.object(ALL, "LOCK_PATH", str(Path(self.temp.name) / "fz-04-all.lock")),
            mock.patch.object(ALL.fz_diag, "EFIVARS", str(self.efivars)),
            mock.patch.object(ALL, "notify", lambda message, title="x": self.notices.append(message) or True),
            mock.patch.object(ALL.fz_diag, "PERSIST", str(self.persist)),
            mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) == str(self.persist)),
            mock.patch.object(ALL, "is_root", lambda: True),
            mock.patch.object(ALL, "run_tool", self.fake_run_tool),
            mock.patch.object(ALL, "systemctl", self.fake_systemctl),
            mock.patch.object(ALL, "settle", lambda sleep=None, **kw: True),
            mock.patch.object(ALL.fz_diag, "boot_id", lambda: self.boot_ids[-1]),
            mock.patch.object(ALL.fz_diag, "report_dirs", lambda override="", create=False: [str(self.out)]),
            mock.patch.object(ALL.fz_diag, "desktop_thermal_stop_active", lambda: self.graphics_active[0]),
            mock.patch.object(ALL.fz_diag, "run", lambda argv, timeout=30: (0, "")),
            mock.patch.dict(os.environ, {"FZ_04_ALL_TTY": str(Path(self.temp.name) / "tty2")}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run_tool(self, tool, tool_args, timeout):
        tool_args = list(tool_args)
        name = "load" if "--load-only" in tool_args else ("b2" if "boot2" in tool else "b1")
        self.runs.append((name, tool_args))
        return 0, self.texts[name]

    def fake_systemctl(self, *argv):
        self.systemctl.append(list(argv))
        if argv[:1] == ("stop",) and argv[1:2] == ("kestrel-graphics.service",):
            self.graphics_active[0] = False
        return 0, ""

    def call(self, function, **kw):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = function(args(**kw), sleep=lambda s: None)
        return rc, out.getvalue(), err.getvalue()

    def state(self):
        return json.loads((self.persist / "accept" / "fz-04-all.json").read_text())

    def summary(self):
        files = sorted(self.out.glob("fz-04-all-*.json"))
        self.assertTrue(files, "no summary report")
        return json.loads(files[-1].read_text())


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class FirstHalf(Base):
    def test_start_runs_boot1_without_prompts_or_load_and_restarts(self):
        rc, out, _ = self.call(ALL.start)
        self.assertEqual(rc, 0)
        self.assertEqual(self.runs, [("b1", ["--no-prompts", "--no-load"])])
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        state = self.state()
        self.assertEqual((state["stage"], state["load"], state["poweroff"], state["boot_id"]),
                         ("boot1-done", False, True, "boot-one"))
        self.assertEqual(state["boot1"]["verdict"], "INCOMPLETE")
        self.assertIn("/bm/Logs/b1/fz-04-boot1-1.json", state["boot1"]["report"])
        self.assertIn("restarts by itself", out)

    def test_cold_powers_off_and_load_and_options_are_recorded(self):
        rc, _, _ = self.call(ALL.start, cold=True, load=True, minutes=12.0, abort_c=97.0, no_poweroff=True)
        self.assertEqual(rc, 0)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        state = self.state()
        self.assertEqual((state["load"], state["minutes"], state["abort_c"], state["poweroff"]), (True, 12.0, 97.0, False))

    def test_no_reboot_saves_state_and_stops(self):
        rc, out, _ = self.call(ALL.start, no_reboot=True)
        self.assertEqual(rc, 0)
        self.assertEqual(self.systemctl, [])
        self.assertEqual(self.state()["stage"], "boot1-done")
        self.assertIn("Restart or shut down yourself", out)

    def test_refuses_without_root(self):
        with mock.patch.object(ALL, "is_root", lambda: False):
            rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 2)
        self.assertIn("sudo", err)
        self.assertEqual(self.runs, [])

    def test_refuses_without_persistent_partition(self):
        with mock.patch.object(ALL.os.path, "ismount", lambda p: False):
            rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 2)
        self.assertIn("persistent partition", err)
        self.assertEqual(self.runs, [])
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_refuses_when_a_test_is_already_pending(self):
        self.call(ALL.start, no_reboot=True)
        self.runs.clear()
        rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 2)
        self.assertIn("already pending", err)
        self.assertEqual(self.runs, [])

    def test_unfinished_first_half_schedules_nothing(self):
        self.texts["b1"] = "crash\n"
        rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 1)
        self.assertEqual(self.systemctl, [])
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        self.assertIn("did not finish", err)

    def test_ctrl_c_during_the_countdown_forgets_the_state(self):
        def stop(_seconds):
            raise KeyboardInterrupt
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ALL.start(args(delay=5), sleep=stop)
        self.assertEqual(rc, 130)
        self.assertEqual(self.systemctl, [])
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_ctrl_c_during_the_first_half_schedules_nothing(self):
        def interrupted(tool, tool_args, timeout):
            raise KeyboardInterrupt
        with mock.patch.object(ALL, "run_tool", interrupted):
            rc, _, _ = self.call(ALL.start)
        self.assertEqual(rc, 130)
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class SecondHalf(Base):
    def begin(self, **kw):
        self.call(ALL.start, no_reboot=True, **kw)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")

    def test_nothing_pending_does_nothing(self):
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual((self.runs, self.systemctl), ([], []))
        self.assertIn("nothing pending", out)

    def test_same_boot_does_nothing(self):
        self.call(ALL.start, no_reboot=True)
        self.runs.clear()
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual((rc, self.runs, self.systemctl), (0, [], []))
        self.assertEqual(self.state()["stage"], "boot1-done")
        self.assertIn("next boot", out)

    def test_old_state_is_forgotten(self):
        self.begin()
        state = self.state()
        state["created_epoch"] = time.time() - ALL.MAX_STATE_AGE_S - 60
        ALL.save_state(state)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual((rc, self.runs, self.systemctl), (0, [], []))
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_second_half_runs_boot2_writes_the_summary_and_powers_off(self):
        self.begin()
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.runs, [("b2", ["--no-prompts"])])
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        body = self.summary()
        rows = {r["id"]: r for r in body["results"]}
        self.assertEqual(rows["boot1"]["status"], "info")
        self.assertIn("INCOMPLETE", rows["boot1"]["detail"])
        self.assertEqual(rows["boot2"]["status"], "info")
        self.assertEqual(rows["load"]["status"], "skip")
        self.assertTrue(list(self.out.glob("fz-04-all-*.txt")))
        self.assertIn("Powering off", out)

    def test_no_poweroff_option_keeps_the_laptop_on(self):
        self.begin(no_poweroff=True)
        self.call(ALL.resume)
        self.assertEqual(self.systemctl, [])

    def test_a_failed_half_makes_the_summary_fail(self):
        self.begin()
        self.texts["b2"] = "\nB2 verdict: FAIL (pass 30, fail 2)\nReport: /bm/Logs/b2/x.json\n"
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {r["id"]: r for r in self.summary()["results"]}
        self.assertEqual(rows["boot2"]["status"], "fail")

    def test_a_crashed_second_half_is_a_failure_not_a_hang(self):
        self.begin()
        self.texts["b2"] = "Traceback ...\n"
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {r["id"]: r for r in self.summary()["results"]}
        self.assertEqual(rows["boot2"]["status"], "fail")
        self.assertIn("no verdict", rows["boot2"]["detail"])

    def test_exception_in_a_step_still_writes_the_summary(self):
        self.begin()

        def boom(tool, tool_args, timeout):
            raise RuntimeError("boom")
        with mock.patch.object(ALL, "run_tool", boom), redirect_stderr(io.StringIO()):
            rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        ids = [r["id"] for r in self.summary()["results"]]
        self.assertIn("crash", ids)

    def test_load_runs_after_boot2_and_closes_the_desktop_first(self):
        self.begin(load=True, minutes=10.0, abort_c=100.0)
        self.graphics_active[0] = True
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "load"])
        self.assertEqual(self.runs[1][1], ["--load-only", "--minutes", "10.0", "--abort-c", "100.0"])
        self.assertIn(["stop", "kestrel-graphics.service"], self.systemctl)
        self.assertLess(self.systemctl.index(["stop", "kestrel-graphics.service"]),
                        self.systemctl.index(["--no-block", "poweroff"]))
        rows = {r["id"]: r for r in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "pass")
        tty = (Path(self.temp.name) / "tty2").read_text()
        self.assertIn("the load runs here", tty)
        self.assertIn("sudo systemctl stop fz-04-all-resume.service", tty)
        self.assertIn("Powering off", tty)

    def test_load_is_not_started_when_the_desktop_will_not_close(self):
        self.begin(load=True)
        self.graphics_active[0] = True
        self.fake_systemctl = lambda *argv: (self.systemctl.append(list(argv)) or (0, ""))
        with mock.patch.object(ALL, "systemctl", self.fake_systemctl), mock.patch.object(ALL, "GRAPHICS_STOP_WAIT_S", 2):
            rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        rows = {r["id"]: r for r in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "fail")

    def test_no_summary_destination_keeps_the_laptop_on(self):
        self.begin()
        with mock.patch.object(ALL.fz_diag, "write_reports", lambda *a, **k: []):
            rc, out, _ = self.call(ALL.resume)
        self.assertEqual(self.systemctl, [])
        self.assertIn("stays on", out)

    def test_cancel_and_status(self):
        self.begin(load=True)
        out = io.StringIO()
        with redirect_stdout(out):
            ALL.status()
        self.assertIn("boot1-done", out.getvalue())
        self.assertIn("load yes", out.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ALL.main(["--cancel"]), 0)
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())


GRUB_CFG_WITH_WINDOWS = ("set timeout=10\nmenuentry 'x' {\n    boot\n}\n"
                         "menuentry 'Windows (internal disk)' --id fz_windows {\n    chainloader /x.efi\n}\n")


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class Ending(Base):
    """How the run ends: power off, restart into Windows through the stick's menu, or stay on."""

    def setUp(self):
        super().setUp()
        self.bootmnt = Path(self.temp.name) / "bootmnt"
        (self.bootmnt / "boot" / "grub").mkdir(parents=True)
        (self.bootmnt / "boot" / "grub" / "grub.cfg").write_text(GRUB_CFG_WITH_WINDOWS)
        (self.bootmnt / "boot" / "grub" / "grubenv").write_bytes(ALL.fz_diag.grubenv_encode({"saved_entry": "0"}))
        persist = str(self.persist)
        for patcher in (
            mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.bootmnt)),
            mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(self.bootmnt))),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def env(self):
        return ALL.fz_diag.grubenv_decode((self.bootmnt / "boot" / "grub" / "grubenv").read_bytes())

    def begin(self, **kw):
        self.call(ALL.start, no_reboot=True, **kw)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")

    def test_start_records_the_requested_ending(self):
        self.call(ALL.start, no_reboot=True, then="windows")
        self.assertEqual(self.state()["then"], "windows")

    def test_start_without_a_windows_entry_falls_back_to_power_off_and_says_so(self):
        (self.bootmnt / "boot" / "grub" / "grub.cfg").write_text("set timeout=10\n")
        rc, out, _ = self.call(ALL.start, no_reboot=True, then="windows")
        self.assertEqual(rc, 0)
        self.assertEqual(self.state()["then"], "poweroff")
        self.assertIn("no Windows entry", out)

    def test_no_poweroff_means_stay(self):
        self.call(ALL.start, no_reboot=True, then="windows", no_poweroff=True)
        self.assertEqual((self.state()["then"], self.state()["poweroff"]), ("stay", False))

    def test_windows_ending_sets_the_one_shot_entry_and_restarts(self):
        self.begin(then="windows")
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.env().get("next_entry"), "fz_windows")
        self.assertEqual(self.env().get("saved_entry"), "0")          # other variables are kept
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        self.assertIn("Restarting into Windows", out)
        self.assertEqual(self.summary()["then"], "windows")

    def test_windows_ending_cancelled_in_the_countdown_leaves_nothing_behind(self):
        self.begin(then="windows")

        def stop(_seconds):
            raise KeyboardInterrupt
        out = io.StringIO()
        with redirect_stdout(out):
            ALL.resume(args(resume=True), sleep=stop)
        self.assertNotIn("next_entry", self.env())
        self.assertEqual(self.systemctl, [])

    def test_windows_ending_falls_back_to_power_off_when_the_stick_cannot_be_written(self):
        self.begin(then="windows")
        with mock.patch.object(ALL.fz_diag, "set_next_boot_entry", lambda entry: (False, "the boot medium is read-only")):
            rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        self.assertIn("Cannot go back to Windows by itself", out)
        self.assertNotIn("next_entry", self.env())

    def test_the_windows_menu_entry_vanishing_before_the_end_also_falls_back(self):
        self.begin(then="windows")
        (self.bootmnt / "boot" / "grub" / "grub.cfg").write_text("set timeout=10\n")
        self.call(ALL.resume)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        self.assertNotIn("next_entry", self.env())

    def test_a_failing_restart_command_does_not_leave_the_menu_setting_behind(self):
        self.begin(then="windows")
        with mock.patch.object(ALL, "systemctl", lambda *a: self.systemctl.append(list(a)) or (1, "Failed")):
            rc, out, err = self.call(ALL.resume)
        self.assertNotIn("next_entry", self.env())
        self.assertIn("command failed", err)
        self.assertIn("stays on", err)

    def test_stay_keeps_the_laptop_on(self):
        self.begin(then="stay")
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual((rc, self.systemctl), (0, []))
        self.assertIn("stays on", out)

    def test_an_old_state_file_without_the_new_key_still_powers_off(self):
        self.begin()
        state = self.state()
        del state["then"]
        ALL.save_state(state)
        self.call(ALL.resume)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])

    def test_status_names_the_ending(self):
        self.begin(then="windows")
        out = io.StringIO()
        with redirect_stdout(out):
            ALL.status()
        self.assertIn("restart into Windows", out.getvalue())

    def test_auto_waits_for_the_desktop_before_the_first_half(self):
        order = []
        with mock.patch.object(ALL, "settle", lambda sleep=None, **kw: order.append("settle") or True), \
                mock.patch.object(ALL, "run_tool", lambda tool, a, t: order.append("boot1") or (0, B1_TEXT)):
            self.call(ALL.start, no_reboot=True, auto=True)
        self.assertEqual(order, ["settle", "boot1"])

    def test_a_manual_start_does_not_wait(self):
        order = []
        with mock.patch.object(ALL, "settle", lambda sleep=None, **kw: order.append("settle") or True), \
                mock.patch.object(ALL, "run_tool", lambda tool, a, t: order.append("boot1") or (0, B1_TEXT)):
            self.call(ALL.start, no_reboot=True)
        self.assertEqual(order, ["boot1"])

    def test_the_command_line_accepts_the_new_options(self):
        parsed = {}
        with mock.patch.object(ALL, "start", lambda namespace, sleep=None: parsed.setdefault("rearm", namespace.rearm_bootnext) and 0):
            ALL.main(["--rearm-bootnext"])
        self.assertTrue(parsed["rearm"])
        parsed.clear()

        def fake_start(namespace, sleep=None):
            parsed["args"] = namespace
            return 0
        with mock.patch.object(ALL, "start", fake_start):
            ALL.main(["--then", "windows", "--auto", "--load"])
        self.assertEqual((parsed["args"].then, parsed["args"].auto, parsed["args"].load), ("windows", True, True))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ALL.main(["--then", "elsewhere"])


class GrubEnv(unittest.TestCase):
    """The stick's one-shot 'next menu entry': a 1024-byte GRUB environment block."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-grubenv-test-")
        self.addCleanup(self.temp.cleanup)
        self.mnt = Path(self.temp.name)
        (self.mnt / "boot" / "grub").mkdir(parents=True)
        self.env_file = self.mnt / "boot" / "grub" / "grubenv"
        for patcher in (mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.mnt)),
                        mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) == str(self.mnt))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_block_is_exactly_1024_bytes_with_grubs_header_and_hash_padding(self):
        block = ALL.fz_diag.grubenv_encode({"next_entry": "fz_windows", "saved_entry": "0"})
        self.assertEqual(len(block), 1024)
        self.assertTrue(block.startswith(b"# GRUB Environment Block\n"))
        self.assertEqual(block[len(b"# GRUB Environment Block\n"):].split(b"#")[0], b"next_entry=fz_windows\nsaved_entry=0\n")
        self.assertEqual(set(block[-100:]), {ord("#")})
        self.assertEqual(ALL.fz_diag.grubenv_decode(block), {"next_entry": "fz_windows", "saved_entry": "0"})

    def test_decode_reads_what_grub_itself_writes(self):
        # GRUB writes 'next_entry=' (empty) after 'set next_entry=' + save_env
        block = (b"# GRUB Environment Block\nnext_entry=\nfz_chosen=1\n").ljust(1024, b"#")
        self.assertEqual(ALL.fz_diag.grubenv_decode(block), {"next_entry": "", "fz_chosen": "1"})

    def test_decode_refuses_things_that_are_not_a_block(self):
        self.assertIsNone(ALL.fz_diag.grubenv_decode(b"hello"))
        self.assertIsNone(ALL.fz_diag.grubenv_decode(b"x" * 1024))
        self.assertIsNone(ALL.fz_diag.grubenv_decode(b"# GRUB Environment Block\n".ljust(1023, b"#")))

    def test_encode_refuses_what_does_not_fit_or_is_not_plain(self):
        with self.assertRaises(ValueError):
            ALL.fz_diag.grubenv_encode({"a": "x" * 2000})
        with self.assertRaises(ValueError):
            ALL.fz_diag.grubenv_encode({"a": "café"})

    def test_set_and_clear_keep_other_variables(self):
        self.env_file.write_bytes(ALL.fz_diag.grubenv_encode({"saved_entry": "2"}))
        self.assertEqual(ALL.fz_diag.set_next_boot_entry("fz_windows"), (True, ""))
        self.assertEqual(ALL.fz_diag.grubenv_decode(self.env_file.read_bytes()),
                         {"saved_entry": "2", "next_entry": "fz_windows"})
        self.assertEqual(len(self.env_file.read_bytes()), 1024)
        self.assertEqual(ALL.fz_diag.clear_next_boot_entry(), (True, ""))
        self.assertEqual(ALL.fz_diag.grubenv_decode(self.env_file.read_bytes()), {"saved_entry": "2"})

    def test_a_missing_or_broken_file_is_replaced_by_a_clean_block(self):
        self.assertEqual(ALL.fz_diag.set_next_boot_entry("fz_windows")[0], True)
        self.assertEqual(ALL.fz_diag.grubenv_decode(self.env_file.read_bytes()), {"next_entry": "fz_windows"})
        self.env_file.write_bytes(b"garbage")
        self.assertEqual(ALL.fz_diag.set_next_boot_entry("fz_windows")[0], True)
        self.assertEqual(ALL.fz_diag.grubenv_decode(self.env_file.read_bytes()), {"next_entry": "fz_windows"})

    def test_an_unmounted_boot_medium_is_refused(self):
        with mock.patch.object(ALL.os.path, "ismount", lambda p: False):
            ok, why = ALL.fz_diag.set_next_boot_entry("fz_windows")
        self.assertFalse(ok)
        self.assertIn("not mounted", why)
        self.assertFalse(self.env_file.exists())

    def test_a_read_only_boot_medium_is_refused(self):
        with mock.patch.object(ALL.os, "access", lambda p, mode: False):
            ok, why = ALL.fz_diag.set_next_boot_entry("fz_windows")
        self.assertFalse(ok)
        self.assertIn("read-only", why)

    def test_the_menu_entry_is_found_by_its_id(self):
        grub = self.mnt / "boot" / "grub" / "grub.cfg"
        grub.write_text("menuentry 'a' {\n  boot\n}\n")
        self.assertFalse(ALL.fz_diag.windows_entry_available())
        grub.write_text(GRUB_CFG_WITH_WINDOWS)
        self.assertTrue(ALL.fz_diag.windows_entry_available())


GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
ONE_SHOT = "FroodzOS test stick (one-shot)"
STICK_FILE = "\\EFI\\BOOT\\BOOTAA64.EFI"
WINDOWS_FILE = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"


def load_option(description, files, attributes=1):
    """Bytes of an EFI_LOAD_OPTION shaped like the ones the laptop's firmware holds (hard-drive node, file node, end)."""
    hard_drive = struct.pack("<BBH", 4, 1, 42) + bytes(38)
    nodes = b"".join(struct.pack("<BBH", 4, 4, 4 + 2 * (len(name) + 1)) + (name + "\0").encode("utf-16-le") for name in files)
    path = hard_drive + nodes + struct.pack("<BBH", 0x7F, 0xFF, 4)
    return struct.pack("<IH", attributes, len(path)) + (description + "\0").encode("utf-16-le") + path + bytes(8)


def put_var(directory, name, data, attributes=7):
    Path(directory).mkdir(parents=True, exist_ok=True)
    (Path(directory) / ("%s-%s" % (name, GUID))).write_bytes(struct.pack("<I", attributes) + data)


def laptop_firmware(directory, current=0, boot_order=(4,), one_shot_active=True):
    """What the laptop showed after the first real run: Boot0000 the one-shot entry, Boot0004 Windows, order [4]."""
    put_var(directory, "Boot0000", load_option(ONE_SHOT, [STICK_FILE], 1 if one_shot_active else 0))
    put_var(directory, "Boot0004", load_option("Windows Boot Manager", [WINDOWS_FILE]))
    put_var(directory, "BootOrder", b"".join(struct.pack("<H", n) for n in boot_order))
    put_var(directory, "BootCurrent", struct.pack("<H", current), attributes=6)
    put_var(directory, "Timeout", struct.pack("<H", 0))


def snapshot(directory):
    return {entry.name: entry.read_bytes() for entry in Path(directory).iterdir()}


class FirmwareVariables(unittest.TestCase):
    """Reading the firmware's boot variables, and the one variable that may be written: BootNext."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-efivars-test-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name) / "efivars"
        patcher = mock.patch.object(ALL.fz_diag, "EFIVARS", str(self.dir))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fz = ALL.fz_diag

    def test_a_load_option_is_read_like_the_laptops_own(self):
        got = self.fz.parse_load_option(load_option(ONE_SHOT, [STICK_FILE]))
        self.assertEqual(got, {"attributes": 1, "description": ONE_SHOT, "files": [STICK_FILE]})
        got = self.fz.parse_load_option(load_option("Windows Boot Manager", [WINDOWS_FILE]))
        self.assertEqual((got["description"], got["files"]), ("Windows Boot Manager", [WINDOWS_FILE]))

    def test_malformed_load_options_are_refused_not_guessed(self):
        good = load_option(ONE_SHOT, [STICK_FILE])
        self.assertIsNone(self.fz.parse_load_option(b""))
        self.assertIsNone(self.fz.parse_load_option(good[:10]))                       # cut inside the description
        self.assertIsNone(self.fz.parse_load_option(good[:6] + b"ab" * 20))           # description never ends
        short = bytearray(good)
        struct.pack_into("<H", short, 4, 60000)                                      # path longer than the data
        self.assertIsNone(self.fz.parse_load_option(bytes(short)))
        bad_node = bytearray(good)
        offset = 6 + len((ONE_SHOT + "\0").encode("utf-16-le")) + 2
        struct.pack_into("<H", bad_node, offset, 2)                                  # node length below its own header
        self.assertIsNone(self.fz.parse_load_option(bytes(bad_node)))

    def test_the_entry_is_found_only_when_it_is_unique_active_and_the_right_one(self):
        entries = {0: {"attributes": 1, "description": ONE_SHOT, "files": [STICK_FILE]}}
        self.assertEqual(self.fz.find_one_shot_entry(entries), (0, ""))
        entries[0]["files"] = [STICK_FILE.lower()]                                    # firmware paths are not case sensitive
        self.assertEqual(self.fz.find_one_shot_entry(entries), (0, ""))
        for change, fragment in (({"attributes": 0}, "no active"), ({"description": "FroodzOS test stick"}, "no active"),
                                 ({"files": ["\\EFI\\Microsoft\\Boot\\bootmgfw.efi"]}, "no active")):
            with self.subTest(change=change):
                other = {0: dict(entries[0], **change)}
                number, why = self.fz.find_one_shot_entry(other)
                self.assertIsNone(number)
                self.assertIn(fragment, why)
        twice = {0: entries[0], 7: dict(entries[0])}
        number, why = self.fz.find_one_shot_entry(twice)
        self.assertIsNone(number)
        self.assertIn("2 entries", why)

    def test_boot_entries_reads_only_the_global_boot_variables(self):
        laptop_firmware(self.dir)
        put_var(self.dir, "Boot0009", b"junk")                                        # not a load option: skipped
        (self.dir / "Boot0001-11111111-2222-3333-4444-555555555555").write_bytes(bytes(4) + load_option("other", ["\\x"]))
        (self.dir / ("BootXYZ-%s" % GUID)).write_bytes(b"x")
        self.assertEqual(sorted(self.fz.boot_entries()), [0, 4])

    def test_arming_writes_exactly_one_new_variable_BootNext_pointing_at_the_entry(self):
        laptop_firmware(self.dir)
        before = snapshot(self.dir)
        self.assertEqual(self.fz.arm_one_shot_restart(), (True, ""))
        after = snapshot(self.dir)
        name = "BootNext-%s" % GUID
        self.assertEqual(set(after) - set(before), {name})
        self.assertEqual({k: v for k, v in after.items() if k != name}, before)       # nothing else changed, byte for byte
        self.assertEqual(after[name], struct.pack("<I", 7) + struct.pack("<H", 0))     # NV|BS|RT, entry 0000

    def test_the_only_name_ever_written_is_BootNext(self):
        laptop_firmware(self.dir)
        written = []
        real = self.fz._write_efivar
        with mock.patch.object(self.fz, "_write_efivar", lambda name, attrs, data: written.append(name) or real(name, attrs, data)):
            self.fz.arm_one_shot_restart()
            self.fz.disarm_one_shot_restart()
        self.assertEqual(written, ["BootNext"])

    def test_arming_is_refused_without_writing_when_it_is_not_clearly_this_entry(self):
        cases = {
            "no firmware variables": lambda: None,
            "entry missing": lambda: put_var(self.dir, "BootCurrent", struct.pack("<H", 0)),
            "entry inactive": lambda: laptop_firmware(self.dir, one_shot_active=False),
            "started from Windows, not the entry": lambda: laptop_firmware(self.dir, current=4),
            "BootCurrent unreadable": lambda: (laptop_firmware(self.dir), (self.dir / ("BootCurrent-" + GUID)).unlink()),
            "BootCurrent wrong size": lambda: (laptop_firmware(self.dir), put_var(self.dir, "BootCurrent", b"\0")),
        }
        for label, build in cases.items():
            with self.subTest(label):
                if self.dir.exists():
                    for entry in self.dir.iterdir():
                        entry.unlink()
                if label != "no firmware variables":
                    self.dir.mkdir(exist_ok=True)
                build()
                before = snapshot(self.dir) if self.dir.exists() else {}
                ok, why = self.fz.arm_one_shot_restart()
                self.assertFalse(ok)
                self.assertTrue(why)
                self.assertEqual(snapshot(self.dir) if self.dir.exists() else {}, before)
        if self.dir.exists():
            for entry in self.dir.iterdir():
                entry.unlink()

    def test_another_one_time_start_is_never_overwritten(self):
        laptop_firmware(self.dir)
        put_var(self.dir, "BootNext", struct.pack("<H", 4))
        before = snapshot(self.dir)
        ok, why = self.fz.arm_one_shot_restart()
        self.assertFalse(ok)
        self.assertIn("another one-time start", why)
        self.assertEqual(snapshot(self.dir), before)

    def test_a_one_time_start_that_cannot_be_read_is_never_written_over(self):
        laptop_firmware(self.dir)
        (self.dir / ("BootNext-" + GUID)).mkdir()                                       # exists, but cannot be read as a file
        ok, why = self.fz.arm_one_shot_restart()
        self.assertFalse(ok)
        self.assertIn("cannot be read", why)
        self.assertTrue((self.dir / ("BootNext-" + GUID)).is_dir())

    def test_a_write_that_does_not_read_back_is_taken_back(self):
        laptop_firmware(self.dir)
        real = self.fz._write_efivar
        with mock.patch.object(self.fz, "_write_efivar", lambda name, attrs, data: real(name, attrs, struct.pack("<H", 9))):
            ok, why = self.fz.arm_one_shot_restart()
        self.assertFalse(ok)
        self.assertIn("taken back", why)
        self.assertFalse((self.dir / ("BootNext-" + GUID)).exists())

    def test_an_already_armed_entry_is_left_as_it_is(self):
        laptop_firmware(self.dir)
        put_var(self.dir, "BootNext", struct.pack("<H", 0))
        before = snapshot(self.dir)
        self.assertEqual(self.fz.arm_one_shot_restart(), (True, ""))
        self.assertEqual(snapshot(self.dir), before)

    def test_a_refused_or_failed_write_is_reported_not_raised(self):
        laptop_firmware(self.dir)
        with mock.patch.object(self.fz.os, "open", mock.Mock(side_effect=PermissionError("efivarfs is read-only"))):
            ok, why = self.fz.arm_one_shot_restart()
        self.assertFalse(ok)
        self.assertIn("refused the write", why)
        with mock.patch.object(self.fz, "_write_efivar", lambda *a: None):             # accepted but nothing stored
            ok, why = self.fz.arm_one_shot_restart()
        self.assertFalse(ok)
        self.assertIn("did not read back", why)

    def test_disarming_removes_only_our_own_one_time_start(self):
        laptop_firmware(self.dir)
        self.assertFalse(self.fz.disarm_one_shot_restart())                            # nothing set
        self.fz.arm_one_shot_restart()
        self.assertTrue(self.fz.disarm_one_shot_restart())
        self.assertFalse((self.dir / ("BootNext-" + GUID)).exists())
        put_var(self.dir, "BootNext", struct.pack("<H", 4))                            # someone else's
        self.assertFalse(self.fz.disarm_one_shot_restart())
        self.assertTrue((self.dir / ("BootNext-" + GUID)).exists())

    def test_windows_boots_next_only_when_it_is_first_and_nothing_is_set(self):
        self.assertFalse(self.fz.windows_boots_next())                                 # no variables at all
        laptop_firmware(self.dir)
        self.assertTrue(self.fz.windows_boots_next())
        put_var(self.dir, "BootNext", struct.pack("<H", 0))
        self.assertFalse(self.fz.windows_boots_next())                                 # a one-time start is set
        (self.dir / ("BootNext-" + GUID)).unlink()
        put_var(self.dir, "BootOrder", struct.pack("<HH", 0, 4))
        self.assertFalse(self.fz.windows_boots_next())                                 # the stick comes first
        put_var(self.dir, "BootOrder", struct.pack("<H", 4))
        put_var(self.dir, "Boot0004", load_option("Windows Boot Manager", [WINDOWS_FILE], attributes=0))
        self.assertFalse(self.fz.windows_boots_next())                                 # Windows entry switched off
        put_var(self.dir, "Boot0004", load_option("Windows Boot Manager", [WINDOWS_FILE]))
        (self.dir / ("BootOrder-" + GUID)).unlink()
        self.assertFalse(self.fz.windows_boots_next())


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class RearmedRestart(Base):
    """The restart in the middle of the test when Windows started the stick through its one-time entry."""

    def firmware(self, **kw):
        laptop_firmware(self.efivars, **kw)

    def test_the_one_time_start_is_set_after_the_countdown_and_just_before_the_restart(self):
        self.firmware()
        order = []
        real = ALL.fz_diag.arm_one_shot_restart
        with mock.patch.object(ALL.fz_diag, "arm_one_shot_restart", lambda: order.append("arm") or real()), \
                mock.patch.object(ALL, "systemctl", lambda *a: order.append(" ".join(a)) or (0, "")):
            rc, out, _ = self.call(ALL.start, rearm_bootnext=True, delay=3)
        self.assertEqual(rc, 0)
        self.assertEqual(order, ["arm", "--no-block reboot"])
        self.assertEqual((self.efivars / ("BootNext-" + GUID)).read_bytes(), struct.pack("<IH", 7, 0))
        self.assertIn("set once more", out)
        self.assertTrue(self.state()["rearm_bootnext"])

    def test_a_cancelled_countdown_leaves_the_firmware_untouched(self):
        self.firmware()
        before = snapshot(self.efivars)

        def stop(_seconds):
            raise KeyboardInterrupt
        with redirect_stdout(io.StringIO()):
            rc = ALL.start(args(rearm_bootnext=True, delay=5), sleep=stop)
        self.assertEqual(rc, 130)
        self.assertEqual(snapshot(self.efivars), before)
        self.assertEqual(self.systemctl, [])

    def test_no_reboot_and_a_plain_start_never_touch_the_firmware(self):
        self.firmware()
        before = snapshot(self.efivars)
        self.call(ALL.start, rearm_bootnext=True, no_reboot=True)
        self.assertEqual(snapshot(self.efivars), before)
        ALL.clear_state()
        self.call(ALL.start)                                                          # no --rearm-bootnext: no write
        self.assertEqual(snapshot(self.efivars), before)
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])

    def test_stopping_the_run_right_after_arming_takes_the_one_time_start_back(self):
        self.firmware()

        def stopped(*argv):
            raise KeyboardInterrupt
        with mock.patch.object(ALL, "systemctl", stopped):
            rc, out, _ = self.call(ALL.start, rearm_bootnext=True)
        self.assertEqual(rc, 130)
        self.assertFalse((self.efivars / ("BootNext-" + GUID)).exists())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_a_one_time_start_that_cannot_be_taken_back_is_reported_loudly(self):
        self.firmware()
        err = io.StringIO()
        with mock.patch.object(ALL, "systemctl", lambda *a: (1, "Failed")), \
                mock.patch.object(ALL.fz_diag, "_remove_efivar", lambda name: False), redirect_stderr(err):
            rc = ALL.start(args(rearm_bootnext=True), sleep=lambda s: None)
        self.assertEqual(rc, 1)
        self.assertTrue((self.efivars / ("BootNext-" + GUID)).exists())
        self.assertIn("could not be removed", err.getvalue())
        self.assertIn("fz-stick-test.ps1 Cancel", err.getvalue())

    def test_without_the_entry_there_is_no_restart_in_the_middle_and_the_summary_says_why(self):
        self.firmware(current=4)                                                      # started some other way
        before = snapshot(self.efivars)
        rc, out, _ = self.call(ALL.start, rearm_bootnext=True, then="poweroff")
        self.assertEqual(rc, 1)
        self.assertEqual(snapshot(self.efivars), before)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])                 # the asked ending, not a restart
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())        # nothing waits for a second half
        rows = {r["id"]: r for r in self.summary()["results"]}
        self.assertEqual(rows["boot2"]["status"], "fail")
        self.assertIn("not started from the one-shot entry", rows["boot2"]["detail"])
        self.assertEqual(rows["boot1"]["status"], "info")
        self.assertIn("cannot follow a restart", out)

    def test_without_firmware_variables_there_is_no_restart_and_the_laptop_stays_on_when_asked(self):
        rc, out, _ = self.call(ALL.start, rearm_bootnext=True, then="stay")
        self.assertEqual((rc, self.systemctl), (1, []))
        self.assertIn("not available", out)
        self.assertEqual(self.summary()["second_half"][:7], "not run")

    def test_a_failing_restart_command_takes_the_one_time_start_back(self):
        self.firmware()
        with mock.patch.object(ALL, "systemctl", lambda *a: (1, "Failed to reboot")), redirect_stderr(io.StringIO()):
            rc, _, _ = self.call(ALL.start, rearm_bootnext=True)
        self.assertEqual(rc, 1)
        self.assertFalse((self.efivars / ("BootNext-" + GUID)).exists())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_the_whole_round_trip_ends_in_windows_by_the_firmware_and_leaves_no_stale_menu_setting(self):
        bootmnt = Path(self.temp.name) / "bootmnt"
        (bootmnt / "boot" / "grub").mkdir(parents=True)
        (bootmnt / "boot" / "grub" / "grub.cfg").write_text(GRUB_CFG_WITH_WINDOWS)
        env_file = bootmnt / "boot" / "grub" / "grubenv"
        env_file.write_bytes(ALL.fz_diag.grubenv_encode({"next_entry": "fz_windows", "saved_entry": "0"}))   # a stale setting
        self.firmware()
        persist = str(self.persist)
        with mock.patch.object(ALL.fz_diag, "BOOTMNT", str(bootmnt)), \
                mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(bootmnt))):
            self.call(ALL.start, rearm_bootnext=True, then="windows")
            self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
            (self.efivars / ("BootNext-" + GUID)).unlink()                             # the firmware used it up
            self.systemctl.clear()
            self.boot_ids.append("boot-two")
            rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        self.assertIn("firmware starts Windows by itself", out)
        self.assertEqual(ALL.fz_diag.grubenv_decode(env_file.read_bytes()), {"saved_entry": "0"})   # next_entry cleared
        self.assertEqual(self.summary()["then"], "windows")
        self.assertTrue(any("All done" in n for n in self.notices))

    def test_the_stick_menu_is_still_used_when_the_stick_comes_first_in_the_boot_order(self):
        bootmnt = Path(self.temp.name) / "bootmnt"
        (bootmnt / "boot" / "grub").mkdir(parents=True)
        (bootmnt / "boot" / "grub" / "grub.cfg").write_text(GRUB_CFG_WITH_WINDOWS)
        env_file = bootmnt / "boot" / "grub" / "grubenv"
        env_file.write_bytes(ALL.fz_diag.grubenv_encode({}))
        self.firmware(boot_order=(0, 4))
        persist = str(self.persist)
        with mock.patch.object(ALL.fz_diag, "BOOTMNT", str(bootmnt)), \
                mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(bootmnt))):
            self.call(ALL.start, no_reboot=True, then="windows")
            self.boot_ids.append("boot-two")
            self.call(ALL.resume)
        self.assertEqual(ALL.fz_diag.grubenv_decode(env_file.read_bytes()), {"next_entry": "fz_windows"})


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class OneRunAtATime(Base):
    def test_a_second_start_is_refused_while_one_is_running(self):
        lock, _ = ALL.acquire_lock()
        self.addCleanup(ALL.release_lock, lock)
        self.assertIsNotNone(lock)
        rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 2)
        self.assertIn("already running", err)
        self.assertIn("pid", err)
        self.assertEqual((self.runs, self.systemctl), ([], []))

    def test_cancel_is_refused_while_a_run_is_active_and_works_otherwise(self):
        self.call(ALL.start, no_reboot=True)
        lock, _ = ALL.acquire_lock()
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            self.assertEqual(ALL.main(["--cancel"]), 2)
        ALL.release_lock(lock)
        self.assertIn("run is active", err.getvalue())
        self.assertTrue((self.persist / "accept" / "fz-04-all.json").exists())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ALL.main(["--cancel"]), 0)
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())

    def test_the_lock_is_free_again_after_a_start(self):
        self.call(ALL.start, no_reboot=True)
        lock, holder = ALL.acquire_lock()
        self.addCleanup(ALL.release_lock, lock)
        self.assertIsNotNone(lock, holder)

    def test_the_second_half_is_not_started_twice(self):
        self.call(ALL.start, no_reboot=True)
        self.runs.clear()
        self.boot_ids.append("boot-two")
        lock, _ = ALL.acquire_lock()
        self.addCleanup(ALL.release_lock, lock)
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual((rc, self.runs), (2, []))
        self.assertIn("another run is active", out)

    def test_a_lock_file_that_cannot_be_made_does_not_stop_the_test(self):
        with mock.patch.object(ALL, "LOCK_PATH", "/proc/nope/fz-04-all.lock"):
            rc, _, _ = self.call(ALL.start, no_reboot=True)
        self.assertEqual(rc, 0)


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class StalePendingState(Base):
    def test_an_old_pending_test_is_forgotten_and_the_new_start_goes_ahead(self):
        self.call(ALL.start, no_reboot=True)
        state = self.state()
        state["created_epoch"] = time.time() - ALL.MAX_STATE_AGE_S - 60
        ALL.save_state(state)
        self.runs.clear()
        rc, out, _ = self.call(ALL.start, no_reboot=True)
        self.assertEqual(rc, 0)
        self.assertIn("earlier unfinished test", out)
        self.assertIn("more than 6 hours old", out)
        self.assertEqual([name for name, _ in self.runs], ["b1"])
        self.assertLess(time.time() - self.state()["created_epoch"], 60)

    def test_a_request_from_windows_replaces_an_unfinished_earlier_test(self):
        self.call(ALL.start, no_reboot=True)                    # fresh state, nobody finished it
        self.runs.clear()
        rc, out, _ = self.call(ALL.start, no_reboot=True, auto=True)
        self.assertEqual(rc, 0)
        self.assertIn("Windows asked for a new one", out)
        self.assertEqual([name for name, _ in self.runs], ["b1"])

    def test_a_clock_behind_after_the_restart_does_not_forget_the_second_half(self):
        self.assertFalse(ALL.state_is_stale({"created_epoch": time.time() + 30 * 86400}))

    def test_a_notice_waits_for_the_desktop(self):
        up = iter([False, False, True])
        with mock.patch.object(ALL, "desktop_up", lambda: next(up)):
            self.assertEqual(ALL.show_notice("why", sleep=lambda s: None), 0)
        self.assertEqual(self.notices, ["why"])

    def test_a_notice_gives_up_without_a_desktop(self):
        ticks = iter(range(0, 100000, 400))
        with mock.patch.object(ALL, "desktop_up", lambda: False), redirect_stdout(io.StringIO()):
            self.assertEqual(ALL.show_notice("why", sleep=lambda s: None, clock=lambda: next(ticks)), 1)

    def test_a_state_without_a_usable_time_counts_as_old(self):
        for value in (None, "garbage"):
            with self.subTest(value=value):
                self.assertTrue(ALL.state_is_stale({"created_epoch": value}))
        self.assertTrue(ALL.state_is_stale({}))
        self.assertFalse(ALL.state_is_stale({"created_epoch": time.time() - 600}))

    def test_a_fresh_pending_test_still_blocks_a_second_start(self):
        self.call(ALL.start, no_reboot=True)
        rc, _, err = self.call(ALL.start)
        self.assertEqual(rc, 2)
        self.assertIn("already pending", err)


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class Notices(Base):
    def test_the_automatic_start_tells_the_desktop_it_is_already_running(self):
        seen = []

        def settle(sleep=None, notice=None, **kw):
            seen.append(notice)
            if notice:
                notice()
            return True
        with mock.patch.object(ALL, "settle", settle):
            self.call(ALL.start, no_reboot=True, auto=True, then="windows")
        self.assertIsNotNone(seen[0])
        self.assertTrue(any("running by itself" in n and "Do not type" in n for n in self.notices), self.notices)

    def test_a_manual_start_does_not_use_the_notice_of_the_automatic_one(self):
        self.call(ALL.start, no_reboot=True)
        self.assertEqual(self.notices, [])

    def test_the_restart_is_announced_before_it_happens(self):
        self.call(ALL.start, delay=7)
        self.assertTrue(any("restarts in 7 s" in n for n in self.notices), self.notices)

    def test_notify_runs_notify_send_as_the_desktop_user_and_never_raises(self):
        calls = []
        with mock.patch.object(ALL, "desktop_user_uid", lambda: 1000), \
                mock.patch.object(ALL.os.path, "exists", lambda p: True), \
                mock.patch.object(ALL.fz_diag, "run", lambda argv, timeout=30: calls.append(argv) or (0, "")), \
                mock.patch("pwd.getpwuid", lambda uid: mock.Mock(pw_name="live")):
            self.assertTrue(REAL_NOTIFY("hello"))
        argv = calls[0]
        self.assertEqual(argv[:4], ["runuser", "-u", "live", "--"])
        self.assertIn("DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus", argv)
        self.assertIn("notify-send", argv)
        self.assertEqual(argv[-1], "hello")
        with mock.patch.object(ALL, "desktop_user_uid", lambda: None):
            self.assertFalse(REAL_NOTIFY("hello"))
        with mock.patch.object(ALL, "desktop_user_uid", lambda: 1000), mock.patch.object(ALL.os.path, "exists", lambda p: False):
            self.assertFalse(REAL_NOTIFY("hello"))

    def test_the_settle_calls_the_notice_once_the_desktop_is_up(self):
        calls = []
        with mock.patch.object(ALL, "desktop_up", lambda: True), mock.patch.object(ALL, "restore_finished", lambda: True):
            REAL_SETTLE(sleep=lambda s: calls.append(("sleep", s)), notice=lambda: calls.append(("notice",)))
        self.assertEqual(calls, [("notice",), ("sleep", ALL.SETTLE_AFTER_DESKTOP_S)])


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class ExtraTests(Base):
    """The optional extra tests (fz-test-queue) that run after the second half."""

    def setUp(self):
        super().setUp()
        self.queue_records = []
        self.queue_rc = 0
        self.queue_calls = []

    def fake_run_tool(self, tool, tool_args, timeout):
        if "fz-test-queue" in str(tool):
            tool_args = list(tool_args)
            self.queue_calls.append(tool_args)
            request_id = tool_args[tool_args.index("--request-id") + 1] if "--request-id" in tool_args else ""
            state = {"version": 1, "request_id": request_id, "items": self.queue_records}
            path = self.persist / "accept" / "fz-test-queue.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(state))
            self.runs.append(("queue", tool_args))
            return self.queue_rc, "queue output\n"
        return super().fake_run_tool(tool, tool_args, timeout)

    def record(self, item, status, reason="ok", seconds=0.5):
        return {"id": item, "title": "Extra %s" % item, "status": status, "reason": reason, "seconds": seconds}

    def begin(self, **kw):
        self.call(ALL.start, no_reboot=True, **kw)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-%d" % (len(self.boot_ids) + 1))

    def test_extra_state_carries_the_list_and_request_id_and_runs_after_boot2(self):
        self.call(ALL.start, no_reboot=True, extra="fan,audio", request_id="rid-1")
        state = self.state()
        self.assertEqual((state["extra"], state["request_id"]), (["fan", "audio"], "rid-1"))
        self.runs.clear()
        self.boot_ids.append("boot-two")
        self.queue_records = [self.record("fan", "PASS", "fan ok"), self.record("audio", "SKIP", "no amixer")]
        rc, _out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "queue"])
        self.assertEqual(self.queue_calls, [["--items", "fan,audio", "--request-id", "rid-1"]])
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["extra-fan"]["status"], "pass")
        self.assertIn("fan ok", rows["extra-fan"]["detail"])
        self.assertIn("0.5 s", rows["extra-fan"]["detail"])
        self.assertEqual(rows["extra-audio"]["status"], "skip")
        self.assertEqual(self.summary()["verdict"], "PASS")

    def test_extra_runs_after_a_failed_second_half(self):
        self.begin(extra="fan")
        self.texts["b2"] = "\nB2 verdict: FAIL (pass 30, fail 2)\nReport: /bm/Logs/b2/x.json\n"
        self.queue_records = [self.record("fan", "PASS")]
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertEqual([name for name, _ in self.runs], ["b2", "queue"])
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["boot2"]["status"], "fail")
        self.assertEqual(rows["extra-fan"]["status"], "pass")

    def test_extra_runs_after_the_load_and_before_the_ending(self):
        self.begin(extra="fan", load=True)
        self.queue_records = [self.record("fan", "PASS")]
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "load", "queue"])
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])

    def test_extra_fail_timeout_and_hung_fail_the_verdict_but_skip_does_not(self):
        for status in ("FAIL", "TIMEOUT", "HUNG"):
            with self.subTest(status=status):
                self.begin(extra="fan", request_id="rid-" + status.lower())
                self.queue_records = [self.record("fan", status, "%s reason" % status)]
                rc, _, _ = self.call(ALL.resume)
                self.assertEqual(rc, 1)
                self.assertEqual(self.summary()["verdict"], "FAIL")
                rows = {row["id"]: row for row in self.summary()["results"]}
                self.assertEqual(rows["extra-fan"]["status"], "fail")
                self.assertIn("%s reason" % status, rows["extra-fan"]["detail"])
        self.begin(extra="fan", request_id="rid-skip")
        self.queue_records = [self.record("fan", "SKIP", "no adapter")]
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual(self.summary()["verdict"], "PASS")
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["extra-fan"]["status"], "skip")

    def test_extra_runs_before_the_recovery_handover_and_passes_its_rows_on(self):
        seen = {}

        def handover(state, results, extra, started, stamp, then, sleep):
            seen["ids"] = [row["id"] for row in results if row["id"].startswith("extra-")]
            seen["records"] = extra.get("extra_tests")
            return 0
        with mock.patch.object(ALL, "hand_over_to_recovery", handover):
            self.begin(extra="fan", recovery=True)
            self.queue_records = [self.record("fan", "PASS")]
            self.call(ALL.resume)
        self.assertEqual(seen["ids"], ["extra-fan"])
        self.assertEqual(seen["records"][0]["status"], "PASS")

    def test_invalid_extra_state_is_validated_when_read_back(self):
        self.call(ALL.start, no_reboot=True, extra="fan", request_id="rid")
        state = self.state()
        state["extra"] = ["evil"]
        ALL.save_state(state)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["extra"]["status"], "fail")
        self.assertIn("unknown extra test id", rows["extra"]["detail"])

    def test_an_old_state_without_extra_behaves_as_before(self):
        self.call(ALL.start, no_reboot=True)
        state = self.state()
        self.assertNotIn("extra", state)
        self.assertNotIn("request_id", state)
        self.runs.clear()
        self.boot_ids.append("boot-two")
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        self.assertEqual(self.queue_calls, [])
        ids = [row["id"] for row in self.summary()["results"]]
        self.assertFalse(any(item.startswith("extra-") for item in ids))

    def test_empty_extra_changes_nothing_and_an_unknown_one_is_refused(self):
        rc, _, _ = self.call(ALL.start, no_reboot=True, extra="")
        self.assertEqual(rc, 0)
        self.assertNotIn("extra", self.state())
        self.runs.clear()
        rc, _, err = self.call(ALL.start, no_reboot=True, extra="evil")
        self.assertEqual(rc, 2)
        self.assertIn("unknown extra test id", err)
        self.assertEqual(self.runs, [])

    def test_the_command_line_accepts_extra_and_request_id(self):
        seen = {}

        def fake_start(namespace, sleep=None):
            seen["args"] = namespace
            return 0
        with mock.patch.object(ALL, "start", fake_start):
            ALL.main(["--extra", "fan,audio", "--request-id", "rid"])
        self.assertEqual((seen["args"].extra, seen["args"].request_id), ("fan,audio", "rid"))


class ParseAndWiring(unittest.TestCase):
    def test_parse_stage_takes_the_wrappers_own_last_line(self):
        info = ALL.parse_stage(B1_TEXT)
        self.assertEqual(info["verdict"], "INCOMPLETE")
        self.assertEqual(info["counts"], "pass 47, fail 0, skip 14")
        self.assertTrue(info["report"].endswith("fz-04-boot1-1.txt"))
        self.assertEqual(ALL.parse_stage(LOAD_TEXT)["verdict"], "PASS")
        self.assertIsNone(ALL.parse_stage("Stage 1 verdict: PASS (x)\ncrash")["verdict"])

    def test_the_resume_unit_only_runs_with_persistence_and_a_state_file(self):
        unit = (OVERLAY / "etc/systemd/system/fz-04-all-resume.service").read_text()
        self.assertIn("ConditionKernelCommandLine=fz_persist=1", unit)
        self.assertIn("ConditionPathExists=/run/fz-persist/accept/fz-04-all.json", unit)
        self.assertIn("ExecStart=/usr/local/bin/fz-04-all --resume", unit)
        self.assertIn("After=fz-persist.service", unit)
        self.assertEqual(os.path.relpath(ALL.state_path(), ALL.fz_diag.PERSIST), os.path.join("accept", "fz-04-all.json"))

    def test_build_root_installs_the_tool_the_unit_and_the_enable_link(self):
        build = (ROOT / "builder/public-image/build-root.sh").read_text()
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        modes = next(line for line in build.splitlines() if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/bin/fz-04-all ", install)
        self.assertIn(" etc/systemd/system/fz-04-all-resume.service ", install)
        self.assertIn("usr/local/bin/fz-04-all|", modes)
        self.assertRegex(build, r'ln -sf \.\./fz-04-all-resume\.service "\$BASE/merged/etc/systemd/system/multi-user\.target\.wants/')

    def test_fz_help_lists_the_tool(self):
        self.assertIn("have fz-04-all ", (BIN / "fz-help").read_text())

    def test_the_overlay_files_exist(self):
        for rel in ("usr/local/bin/fz-04-all", "etc/systemd/system/fz-04-all-resume.service"):
            self.assertTrue((OVERLAY / rel).is_file(), rel)


class CopyB(unittest.TestCase):
    """The grub, recovery-request and add-on paths go to copy A when copy B runs; logs stay on B."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-all-copy-b-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.b = base / "slot_b"
        self.a = base / "slot_a"
        (self.b / "EFI" / "Linux").mkdir(parents=True)
        (self.b / "froodzos" / "aarch64").mkdir(parents=True)
        (self.a / "boot" / "grub").mkdir(parents=True)
        (self.a / "boot" / "grub" / "grub.cfg").write_text(GRUB_CFG_WITH_WINDOWS, encoding="utf-8")
        (self.a / "boot" / "grub" / "grubenv").write_bytes(ALL.fz_diag.grubenv_encode({"fz_slot": "b"}))
        (self.a / "FroodzOS-autorun").mkdir()
        (self.a / "FroodzOS-addons" / "android-apks").mkdir(parents=True)
        (self.a / "FroodzOS-addons" / "android-apks" / "apps.tsv").write_text("pkg\n", encoding="utf-8")
        self.mounts = base / "mounts"
        self.mounts.write_text("", encoding="utf-8")
        self.cmdline = base / "cmdline"
        self.cmdline.write_text("archisolabel=FROODZ_B\n", encoding="utf-8")
        self.runroot = base / "run-froodzos"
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
        for patcher in (mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.b)),
                        mock.patch.object(ALL.fz_diag, "COPY_A_DIR", str(self.a)),
                        mock.patch.object(ALL.fz_diag, "_root_ok", lambda: True),  # the suite runs as a normal user
                        mock.patch.object(ALL.fz_diag, "_COPY_A_OPEN", {"path": None, "device": None,
                                                                       "write": False, "depth": 0}),
                        mock.patch.object(ALL.fz_diag, "_STICK_LOCK", {"path": None, "handle": None, "depth": 0}),
                        mock.patch.object(ALL.fz_diag, "run", self.fake_run),
                        mock.patch.object(ALL.fz_diag, "boot_id", lambda: "boot-b"),
                        mock.patch.object(ALL, "ANDROID_COPY_ROOT", str(self.runroot)),
                        mock.patch.object(ALL, "_ANDROID_APKS_COPY", {"key": None, "path": None})):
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

    def assert_mounts_balanced(self):
        mounts = [cmd for cmd in self.cmds if cmd[0] == "mount"]
        umounts = [cmd for cmd in self.cmds if cmd[0] == "umount"]
        self.assertEqual(len(mounts), len(umounts))
        self.assertEqual(self.mounts.read_text(encoding="utf-8"), "")

    def test_android_apks_are_copied_once_into_a_private_folder_on_b(self):
        first = ALL.android_apks_dir()
        second = ALL.android_apks_dir()
        self.assertEqual(first, second)
        self.assertTrue(first.startswith(str(self.runroot)))
        self.assertNotEqual(first, str(self.a / "FroodzOS-addons" / "android-apks"))
        self.assertEqual((Path(first) / "apps.tsv").read_text(), "pkg\n")
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.a)],
                                     ["umount", str(self.a)]])
        self.assert_mounts_balanced()
        self.assertFalse((self.b / "FroodzOS-addons").exists())

    def test_android_apks_larger_than_300_mb_are_refused(self):
        with mock.patch.object(ALL.os.path, "getsize", return_value=301 * 1024 * 1024):
            with self.assertRaisesRegex(OSError, "300 MB"):
                ALL.android_apks_dir()
        self.assert_mounts_balanced()
        self.assertFalse(self.runroot.exists())

    def test_paths_and_writes_use_copy_a_while_logs_stay_on_b(self):
        self.assertEqual(ALL.recovery_request_path(), str(self.a / "FroodzOS-autorun" / "recovery.json"))
        self.assertEqual(ALL.resolve_then("windows"), ("windows", ""))
        body = {"version": 1, "id": "rec1", "created_epoch": int(time.time())}
        ALL.write_recovery_request(body)
        path = self.a / "FroodzOS-autorun" / "recovery.json"
        self.assertEqual(json.loads(path.read_text())["id"], "rec1")
        raw, why = ALL.read_recovery_request()
        self.assertEqual((json.loads(raw)["id"], why), ("rec1", ""))
        ok, why = ALL.archive_recovery("rec1", "started")
        self.assertEqual((ok, why), (True, ""))
        self.assertFalse(path.exists())
        done = list((self.a / "FroodzOS-autorun" / "done").glob("*rec1*recovery.json"))
        self.assertEqual(json.loads(done[0].read_text())["outcome"], "started")
        self.assertEqual(self.cmds[-1], ["umount", str(self.a)])
        self.assert_mounts_balanced()
        self.assertFalse((self.b / "FroodzOS-autorun").exists())
        self.assertFalse((self.b / "FroodzOS-addons").exists())


class OneRunLock(unittest.TestCase):
    """At boot the test services start in the same second: a requested test waits for the lock instead of giving up."""

    def setUp(self):
        try:
            import fcntl
        except ImportError:
            self.skipTest("needs flock (Linux)")
        self.fcntl = fcntl
        temp = tempfile.TemporaryDirectory(prefix="fz-lock-test-")
        self.addCleanup(temp.cleanup)
        path = os.path.join(temp.name, "fz.lock")
        patcher = mock.patch.object(ALL, "LOCK_PATH", path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.other = open(path, "a+")
        self.addCleanup(self.other.close)
        fcntl.flock(self.other, fcntl.LOCK_EX)

    def test_it_takes_the_lock_once_the_other_start_lets_go(self):
        waits = []

        def sleep(_seconds):
            waits.append(1)
            if len(waits) == 2:
                self.fcntl.flock(self.other, self.fcntl.LOCK_UN)
        lock, holder = ALL.acquire_lock(ALL.LOCK_WAIT_S, sleep)
        self.addCleanup(ALL.release_lock, lock)
        self.assertEqual((lock is not None, holder, len(waits)), (True, "", 2))

    def test_without_waiting_and_after_the_limit_it_reports_the_holder(self):
        waits = []
        self.assertIsNone(ALL.acquire_lock()[0])
        self.assertIsNone(ALL.acquire_lock(3, waits.append)[0])
        self.assertEqual(len(waits), 3)


if __name__ == "__main__":
    unittest.main()
