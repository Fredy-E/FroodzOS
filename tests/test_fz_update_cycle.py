#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-update-cycle: the four-start update cycle, failures, request field and static wiring."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin"
SBIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin"
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
DIAG = OVERLAY / "usr/local/lib/fz-diag"
if str(DIAG) not in sys.path:
    sys.path.insert(0, str(DIAG))
import fz_diag  # noqa: E402


def load(name, folder=BIN, modname=None):
    loader = importlib.machinery.SourceFileLoader(modname or name.replace("-", "_"), str(folder / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


CYCLE = load("fz-update-cycle", BIN, "fz_update_cycle_tool")
AUTO = load("fz-04-autorun", BIN, "fz_04_autorun_cycle_test")


class FakeEnv:
    def __init__(self, report_dir):
        self.report_dir = str(report_dir)
        self.state = None
        self.active = "a"
        self.kernel = "kernel-0"
        self.build = "build-orig"
        self.version = "0.6.0"
        self.slot_problem = None
        self.record_slot = None
        self.manifests = {
            "update-1": {"version": "0.6.0", "build_id": "build-1", "files": []},
            "update-2": {"version": "0.6.1", "build_id": "build-2", "files": []},
        }
        self.calls = []
        self.report_writes = []
        self.finished = []
        self.saved = []
        self.cleared = 0
        self.mounted = False
        self.mount_balanced = True
        self.charger_result = (True, "AC(Mains)=1")
        self.key_result = (True, "/etc/froodzos/update.pub")
        self.verify_errors = {}
        self.apply_errors = {}
        self.mark_good_error = None
        self.rollback_error = None
        self.arm_result = (True, "")
        self.disarmed = 0
        self.menu_available_value = True
        self.set_menu_result = (True, "")
        self.menu_cleared = 0
        self.reboot_result = (0, "")
        self.windows_entry = True
        self.updates_root = "/run/fz-update-cycle-test"

    def set_boot(self, slot, kernel, build, version="0.6.0"):
        self.active = slot
        self.kernel = kernel
        self.build = build
        self.version = version

    def probe(self):
        self.calls.append(("probe",))
        return {"active": self.active, "slot": self.active, "kernel": self.kernel,
                "version": self.version, "build_id": self.build,
                "slot_problem": self.slot_problem,
                "record_slot": self.record_slot if self.record_slot is not None else self.active,
                "record_version": self.version}

    def load_state(self):
        self.calls.append(("load-state",))
        return None if self.state is None else json.loads(json.dumps(self.state))

    def save_state(self, state):
        self.calls.append(("save-state", state.get("step"), state.get("step_done")))
        self.state = json.loads(json.dumps(state))
        self.saved.append(json.loads(json.dumps(state)))

    def clear_state(self):
        self.calls.append(("clear-state",))
        self.state = None
        self.cleared += 1

    @contextlib.contextmanager
    def updates(self):
        if self.mounted:
            self.mount_balanced = False
        self.mounted = True
        self.calls.append(("mount-updates",))
        try:
            yield self.updates_root
        finally:
            self.mounted = False
            self.calls.append(("umount-updates",))

    def verify(self, folder):
        name = os.path.basename(folder)
        self.calls.append(("verify", name))
        if name in self.verify_errors:
            raise CYCLE.CycleError(self.verify_errors[name])
        return dict(self.manifests.get(name, {"version": "?", "build_id": "?", "files": []}))

    def apply(self, folder):
        name = os.path.basename(folder)
        self.calls.append(("apply", name))
        if name in self.apply_errors:
            raise CYCLE.CycleError(self.apply_errors[name])

    def mark_good(self):
        self.calls.append(("mark-good",))
        if self.mark_good_error:
            raise CYCLE.CycleError(self.mark_good_error)

    def rollback(self):
        self.calls.append(("rollback",))
        if self.rollback_error:
            raise CYCLE.CycleError(self.rollback_error)

    def key_status(self):
        self.calls.append(("key",))
        return self.key_result

    def arm_firmware(self):
        self.calls.append(("arm-firmware",))
        return self.arm_result

    def disarm_firmware(self):
        self.calls.append(("disarm-firmware",))
        self.disarmed += 1

    def menu_available(self):
        self.calls.append(("menu-available",))
        return self.menu_available_value

    def set_menu_entry(self):
        self.calls.append(("set-menu",))
        return self.set_menu_result

    def clear_menu_entry(self):
        self.calls.append(("clear-menu",))
        self.menu_cleared += 1

    def reboot(self):
        self.calls.append(("reboot",))
        return self.reboot_result

    def charger(self):
        self.calls.append(("charger",))
        return self.charger_result

    def make_writable(self):
        return True, ""

    def resolve_then(self, then):
        if then == "windows" and not self.windows_entry:
            return "poweroff", "no windows entry"
        return then, ""

    def finish(self, then, written, sleep):
        self.calls.append(("finish", then))
        self.finished.append((then, list(written)))
        return then

    def report_dirs(self):
        return [self.report_dir]

    def write_reports(self, results, started, extra, stamp):
        written = fz_diag.write_reports(CYCLE.TOOL, results, self.report_dirs(), started,
                                        extra=extra, stamp=stamp)
        self.report_writes.append({"results": json.loads(json.dumps(results)),
                                   "extra": json.loads(json.dumps(extra)),
                                   "stamp": stamp, "paths": list(written)})
        return written


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fz-update-cycle-test-")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.reports = self.temp / "reports"
        self.reports.mkdir()
        self.env = FakeEnv(self.reports)
        self.stamp_n = 0

        def stamp():
            self.stamp_n += 1
            return "20260101T0000%02dZ" % self.stamp_n

        patcher = mock.patch.object(CYCLE.fz_diag, "utc_stamp", side_effect=stamp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def calls(self):
        return self.env.calls

    def kinds(self):
        return [call[0] for call in self.env.calls]

    def last_report(self):
        self.assertTrue(self.env.report_writes)
        return self.env.report_writes[-1]

    def rows(self, write=None):
        write = write or self.last_report()
        return {row["id"]: row for row in write["results"]}

    def report_file(self, write, ext):
        self.assertTrue(write["paths"], "no report written")
        return Path(write["paths"][0]) / ("fz-update-cycle-%s.%s" % (write["stamp"], ext))


class HappyPath(Base):
    def test_four_starts_two_updates_one_undo_reports_and_end(self):
        env = self.env
        env.set_boot("a", "kernel-0", "build-orig", "0.5.0")
        self.assertEqual(0, CYCLE.start_cycle("windows", True, env=env))
        self.assertEqual(("apply", "update-1"), [c for c in self.calls() if c[0] == "apply"][-1])
        self.assertIn(("verify", "update-1"), self.calls())
        self.assertIn(("verify", "update-2"), self.calls())
        self.assertIn(("arm-firmware",), self.calls())
        self.assertIn(("set-menu",), self.calls())
        self.assertIn(("reboot",), self.calls())
        self.assertEqual("start-1", env.state["step"])
        self.assertTrue(env.state["step_done"])
        self.assertEqual(2, env.state["start"])
        self.assertEqual("kernel-0", env.state["summary"]["update-1"]["before_kernel"])
        self.assertFalse(env.mounted)
        self.assertTrue(env.mount_balanced)
        first_write = self.last_report()

        env.calls.clear()
        env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.assertEqual(0, CYCLE.resume_cycle(env=env))
        order = [c for c in self.calls() if c[0] in ("mark-good", "apply", "reboot")]
        self.assertEqual([("mark-good",), ("apply", "update-2"), ("reboot",)], order)
        self.assertEqual("kernel-1", env.state["summary"]["update-1"]["after_kernel"])
        self.assertEqual("kernel-1", env.state["summary"]["update-2"]["before_kernel"])
        self.assertEqual(3, env.state["start"])
        second_write = self.last_report()

        env.calls.clear()
        env.set_boot("a", "kernel-2", "build-2", "0.6.1")
        self.assertEqual(0, CYCLE.resume_cycle(env=env))
        order = [c for c in self.calls() if c[0] in ("mark-good", "rollback", "reboot")]
        self.assertEqual([("mark-good",), ("rollback",), ("reboot",)], order)
        self.assertEqual("kernel-2", env.state["summary"]["update-2"]["after_kernel"])
        self.assertEqual("kernel-2", env.state["summary"]["undo"]["before_kernel"])
        self.assertEqual(4, env.state["start"])
        third_write = self.last_report()

        env.calls.clear()
        env.set_boot("b", "kernel-3", "build-1", "0.6.0")
        self.assertEqual(0, CYCLE.resume_cycle(env=env))
        self.assertIsNone(env.state)
        self.assertEqual(1, env.cleared)
        self.assertEqual(("finish", "windows"), [c for c in self.calls() if c[0] == "finish"][-1])
        self.assertNotIn("reboot", [c[0] for c in self.calls()])
        fourth = self.last_report()

        self.assertEqual(4, len(env.report_writes))
        self.assertFalse(env.mounted)
        self.assertTrue(env.mount_balanced)
        rows = self.rows(fourth)
        self.assertEqual("pass", rows["update-1"]["status"])
        self.assertIn("kernel kernel-0 -> kernel-1", rows["update-1"]["detail"])
        self.assertIn("kernel kernel-1 -> kernel-2", rows["update-2"]["detail"])
        self.assertIn("kernel kernel-2 -> kernel-3", rows["undo"]["detail"])
        text = self.report_file(fourth, "txt").read_text(encoding="utf-8")
        for needle in ("[PASS] Update 1: kernel kernel-0 -> kernel-1",
                       "[PASS] Update 2: kernel kernel-1 -> kernel-2",
                       "[PASS] Undo: kernel kernel-2 -> kernel-3"):
            self.assertIn(needle, text)
        for write in (first_write, second_write, third_write, fourth):
            body = json.loads(self.report_file(write, "json").read_text(encoding="utf-8"))
            self.assertEqual("PASS", body["verdict"])
            for key in ("tool", "verdict", "counts", "boot", "utc", "board", "results"):
                self.assertIn(key, body)
            self.assertTrue(self.report_file(write, "txt").is_file())


class Failures(Base):
    def to_start2(self, then="poweroff"):
        self.env.set_boot("a", "kernel-0", "build-orig", "0.5.0")
        self.assertEqual(0, CYCLE.start_cycle(then, False, env=self.env))
        self.env.calls.clear()
        self.env.report_writes.clear()

    def assert_failed(self, write, fragment):
        body = json.loads(self.report_file(write, "json").read_text(encoding="utf-8"))
        self.assertEqual("FAIL", body["verdict"])
        rows = {row["id"]: row for row in body["results"]}
        self.assertIn("cycle-fail", rows)
        self.assertEqual("fail", rows["cycle-fail"]["status"])
        self.assertIn(fragment, rows["cycle-fail"]["detail"])
        self.assertIsNone(self.env.state)
        self.assertTrue(self.env.finished)

    def test_wrong_slot_at_start_2_fails_and_never_applies(self):
        self.to_start2()
        self.env.set_boot("a", "kernel-0", "build-orig", "0.5.0")
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("mark-good", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assertEqual(1, self.env.cleared)
        self.assert_failed(self.last_report(), "wrong slot: expected b, found a")

    def test_wrong_build_at_start_2_fails_with_expected_and_found(self):
        self.to_start2()
        self.env.set_boot("b", "kernel-1", "build-2", "0.6.1")
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assert_failed(self.last_report(), "wrong build for update-1: expected build-1, found build-2")

    def test_begun_but_unfinished_step_fails_without_repeating_it(self):
        self.env.state = {"version": 1, "id": "old", "created": "20260101T000000Z",
                          "created_epoch": time.time(), "then": "stay", "rearm_bootnext": False,
                          "start": 2, "step": "start-2", "step_done": False,
                          "updates": {"update-1": {"version": "0.6.0", "build_id": "build-1"},
                                      "update-2": {"version": "0.6.1", "build_id": "build-2"}},
                          "boots": {}, "summary": {}}
        self.env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertNotIn("mark-good", self.kinds())
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assertIn(("finish", "stay"), self.calls())
        self.assert_failed(self.last_report(), "begun but not finished")

    def test_failed_apply_of_update_1_stops_the_cycle(self):
        self.env.apply_errors["update-1"] = "the unused slot is too small"
        self.assertEqual(1, CYCLE.start_cycle("stay", False, env=self.env))
        self.assertNotIn("arm-firmware", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assertIn(("finish", "stay"), self.calls())
        self.assertFalse(self.env.mounted)
        self.assertTrue(self.env.mount_balanced)
        self.assert_failed(self.last_report(), "the unused slot is too small")

    def test_failed_apply_of_update_2_stops_the_cycle(self):
        self.to_start2()
        self.env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.env.apply_errors["update-2"] = "SHA-256 mismatch for EFI/Linux/froodzos-next.efi"
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertIn(("mark-good",), self.calls())
        self.assertNotIn("reboot", self.kinds())
        self.assert_failed(self.last_report(), "SHA-256 mismatch")

    def test_failed_verify_changes_nothing(self):
        self.env.verify_errors["update-2"] = "signature verification failed"
        self.assertEqual(1, CYCLE.start_cycle("windows", False, env=self.env))
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("arm-firmware", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assert_failed(self.last_report(), "signature verification failed")

    def test_firmware_arming_failure_does_not_restart(self):
        self.env.arm_result = (False, "this boot was not started from the one-shot entry")
        self.assertEqual(1, CYCLE.start_cycle("windows", True, env=self.env))
        self.assertIn("apply", self.kinds())
        self.assertNotIn("set-menu", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assert_failed(self.last_report(), "not started from the one-shot entry")

    def test_menu_arming_failure_takes_the_one_time_start_back_and_stops(self):
        self.env.set_menu_result = (False, "the boot medium is read-only")
        self.assertEqual(1, CYCLE.start_cycle("windows", True, env=self.env))
        self.assertNotIn("reboot", self.kinds())
        self.assertEqual(1, self.env.disarmed)
        self.assert_failed(self.last_report(), "menu could not be set to start the self-test entry")

    def test_failed_restart_takes_both_settings_back(self):
        self.env.reboot_result = (1, "Failed to connect to bus")
        self.assertEqual(1, CYCLE.start_cycle("poweroff", True, env=self.env))
        self.assertEqual(1, self.env.disarmed)
        self.assertEqual(1, self.env.menu_cleared)
        self.assert_failed(self.last_report(), "restart command failed")

    def test_charger_missing_fails_before_any_update(self):
        self.env.charger_result = (False, "charger not online (AC(Mains)=0)")
        self.assertEqual(1, CYCLE.start_cycle("stay", False, env=self.env))
        self.assertNotIn("key", self.kinds())
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("arm-firmware", self.kinds())
        self.assertIn(("finish", "stay"), self.calls())
        self.assert_failed(self.last_report(), "charger not online")

    def test_charger_missing_at_start_2_fails_before_mark_good(self):
        self.to_start2()
        self.env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.env.charger_result = (False, "no AC/USB power supply with an online flag")
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertNotIn("mark-good", self.kinds())
        self.assertNotIn("apply", self.kinds())
        self.assert_failed(self.last_report(), "no AC/USB power supply")

    def test_stale_state_on_resume_fails_and_ends_as_asked(self):
        self.env.state = {"version": 1, "id": "old", "created": "20260101T000000Z",
                          "created_epoch": time.time() - 13 * 3600, "then": "stay", "rearm_bootnext": False,
                          "start": 2, "step": "start-1", "step_done": True,
                          "updates": {"update-1": {"version": "0.6.0", "build_id": "build-1"},
                                      "update-2": {"version": "0.6.1", "build_id": "build-2"}},
                          "boots": {}, "summary": {}}
        self.env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.assertEqual(1, CYCLE.resume_cycle(env=self.env))
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("mark-good", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assertIn(("finish", "stay"), self.calls())
        self.assert_failed(self.last_report(), "older than 12 hours")

    def test_a_stale_state_is_set_aside_by_a_new_start(self):
        self.env.state = {"version": 1, "id": "old", "created": "20260101T000000Z",
                          "created_epoch": time.time() - 13 * 3600, "then": "stay", "rearm_bootnext": False,
                          "start": 3, "step": "start-2", "step_done": True, "updates": {}, "boots": {}, "summary": {}}
        self.env.set_boot("a", "kernel-0", "build-orig", "0.5.0")
        self.assertEqual(0, CYCLE.start_cycle("poweroff", False, env=self.env))
        self.assertGreaterEqual(self.env.cleared, 1)
        self.assertEqual(2, self.env.state["start"])
        self.assertIn(("apply", "update-1"), self.calls())

    def test_resume_without_state_does_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, CYCLE.resume_cycle(env=self.env))
        self.assertEqual(["load-state"], self.kinds())
        self.assertEqual([], self.env.report_writes)
        self.assertEqual([], self.env.finished)
        self.assertIn("nothing pending", out.getvalue())

    def test_status_prints_the_state_and_changes_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, CYCLE.status(env=self.env))
        self.assertIn("nothing pending", out.getvalue())
        self.env.state = {"version": 1, "id": "x", "created": "now", "created_epoch": 1.0,
                          "then": "stay", "start": 2, "step": "start-1", "step_done": True,
                          "updates": {}, "boots": {}, "summary": {}}
        before = json.dumps(self.env.state, sort_keys=True)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, CYCLE.status(env=self.env))
        self.assertIn("start 2", out.getvalue())
        self.assertIn('"step_done": true', out.getvalue())
        self.assertEqual(before, json.dumps(self.env.state, sort_keys=True))
        self.assertEqual([], self.env.finished)

    def test_dry_run_prints_the_plan_and_changes_nothing(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, CYCLE.main(["--dry-run"]))
        text = out.getvalue()
        for needle in ("Start 1", "Start 2", "Start 3", "Start 4", "no changes"):
            self.assertIn(needle, text)
        self.assertEqual([], self.env.report_writes)

    def test_wrong_start_1_slot_fails(self):
        self.env.set_boot("b", "kernel-1", "build-1", "0.6.0")
        self.assertEqual(1, CYCLE.start_cycle("windows", False, env=self.env))
        self.assertNotIn("apply", self.kinds())
        self.assertNotIn("reboot", self.kinds())
        self.assert_failed(self.last_report(), "wrong slot: expected a, found b")

    def test_missing_update_key_fails_before_verify(self):
        self.env.key_result = (False, "no update key in this image")
        self.assertEqual(1, CYCLE.start_cycle("poweroff", False, env=self.env))
        self.assertNotIn(("mount-updates",), self.calls())
        self.assertNotIn("apply", self.kinds())
        self.assert_failed(self.last_report(), "no update key in this image")


class AutorunUpdateCycle(unittest.TestCase):
    def request(self, **kw):
        body = {"version": 1, "id": "cycle1", "created_epoch": int(time.time()),
                "load": False, "minutes": 10, "then": "windows"}
        body.update(kw)
        return json.dumps(body)

    def test_update_cycle_is_optional_bool_and_cleaned(self):
        got, why = AUTO.validate(self.request())
        self.assertEqual("", why)
        self.assertIs(False, got["update_cycle"])
        got, why = AUTO.validate(self.request(update_cycle=True))
        self.assertEqual("", why)
        self.assertIs(True, got["update_cycle"])
        self.assertEqual("cycle1", got["id"])

    def test_update_cycle_refuses_a_non_boolean(self):
        for value in ("yes", 1, None, []):
            with self.subTest(value=value):
                got, why = AUTO.validate(self.request(update_cycle=value))
                self.assertIsNone(got)
                self.assertIn("update_cycle must be true or false", why)

    def test_update_cycle_excludes_load_recovery_gate05_fan_compare_android_and_extra(self):
        cases = (
            ({"load": True}, "load"),
            ({"recovery": True}, "recovery"),
            ({"gate05": True, "load": True}, "gate05"),
            ({"gate05": True, "fan_compare": True}, "fan_compare"),
            ({"android": True}, "android"),
            ({"extra": ["fan"]}, "extra"),
        )
        for fields, name in cases:
            with self.subTest(field=name):
                got, why = AUTO.validate(self.request(update_cycle=True, **fields))
                self.assertIsNone(got)
                self.assertIn("update_cycle cannot be combined with", why)
                self.assertIn(name, why)

    def test_update_cycle_can_use_the_normal_minutes_and_ending_fields(self):
        for then in ("windows", "poweroff", "stay"):
            got, why = AUTO.validate(self.request(update_cycle=True, minutes=10, then=then))
            self.assertIsNotNone(got, why)
            self.assertEqual(then, got["then"])

    def test_run_starts_the_update_cycle_instead_of_fz_04_all(self):
        with tempfile.TemporaryDirectory(prefix="fz-autorun-cycle-") as tmp:
            mnt = Path(tmp)
            (mnt / "FroodzOS-autorun").mkdir()
            calls = []

            def fake_call(argv):
                calls.append(list(argv))
                return 0

            with mock.patch.object(AUTO.fz_diag, "BOOTMNT", str(mnt)), \
                    mock.patch.object(AUTO, "is_root", lambda: True), \
                    mock.patch.object(AUTO.fz_diag, "boot_id", lambda: "boot-one"), \
                    mock.patch.object(AUTO.fz_diag, "PERSIST", str(mnt / "no-persist")), \
                    mock.patch.object(AUTO.fz_diag, "ensure_stick_writable", lambda: (True, "")), \
                    mock.patch.object(AUTO, "all_tool", lambda: "/usr/local/bin/fz-04-all"), \
                    mock.patch.object(AUTO, "cycle_tool", lambda: "/usr/local/bin/fz-update-cycle"), \
                    mock.patch.object(AUTO.subprocess, "call", fake_call):
                (mnt / "FroodzOS-autorun" / "request.json").write_text(
                    self.request(update_cycle=True, rearm=True))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(0, AUTO.main([]))
                self.assertEqual([["/usr/local/bin/fz-update-cycle", "--start", "--then", "windows",
                                   "--rearm-bootnext"]], calls)
                calls.clear()
                (mnt / "FroodzOS-autorun" / "request.json").write_text(self.request())
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(0, AUTO.main([]))
                self.assertEqual([["/usr/local/bin/fz-04-all", "--auto", "--then", "windows"]], calls)

    def test_check_names_the_update_cycle_only_when_present(self):
        with tempfile.TemporaryDirectory(prefix="fz-autorun-cycle-check-") as tmp:
            mnt = Path(tmp)
            (mnt / "FroodzOS-autorun").mkdir()
            with mock.patch.object(AUTO.fz_diag, "BOOTMNT", str(mnt)):
                (mnt / "FroodzOS-autorun" / "request.json").write_text(self.request(update_cycle=True))
                out = io.StringIO()
                with redirect_stdout(out):
                    AUTO.main(["--check"])
                self.assertIn("update cycle", out.getvalue())
                (mnt / "FroodzOS-autorun" / "request.json").write_text(self.request())
                out = io.StringIO()
                with redirect_stdout(out):
                    AUTO.main(["--check"])
                self.assertNotIn("update cycle", out.getvalue())


class UnitWiring(unittest.TestCase):
    UNIT = OVERLAY / "etc/systemd/system/fz-update-cycle.service"
    BUILD = ROOT / "builder/public-image/build-root.sh"

    def test_the_resume_unit_runs_only_on_a_test_entry_and_not_beside_other_tests(self):
        unit = self.UNIT.read_text(encoding="ascii")
        self.assertIn("ConditionKernelCommandLine=fz_test_autorun=1", unit)
        self.assertNotIn("ConditionPathExists", unit)
        self.assertIn("ExecStart=/usr/local/bin/fz-update-cycle --resume", unit)
        self.assertIn("fz-04-all-resume.service", unit)
        self.assertIn("fz-04-autorun.service", unit)
        after = next(line for line in unit.splitlines() if line.startswith("After="))
        self.assertLess(after.index("fz-04-all-resume.service"), after.index("fz-04-autorun.service"))
        self.assertIn("WantedBy=multi-user.target", unit)

    def test_the_tool_and_unit_are_installed_and_executable(self):
        build = self.BUILD.read_text(encoding="utf-8")
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        modes = next(line for line in build.splitlines() if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/bin/fz-update-cycle ", install)
        self.assertIn(" etc/systemd/system/fz-update-cycle.service ", install)
        self.assertIn("usr/local/bin/fz-update-cycle", modes)
        self.assertTrue((OVERLAY / "usr/local/bin/fz-update-cycle").is_file())
        self.assertTrue(self.UNIT.is_file())

    def test_the_cycle_unit_is_enabled_only_with_fz_slots(self):
        build = self.BUILD.read_text(encoding="utf-8")
        block = build[build.index('if [ "${FZ_SLOTS:-0}" = 1 ]; then'):]
        block = block[:block.index("\nfi")]
        self.assertIn("fz-update-mark-good fz-update-cycle", block)
        self.assertIn("multi-user.target.wants/$u.service", block)
        self.assertNotIn("multi-user.target.wants/fz-update-cycle.service", build)
        self.assertNotIn("../../fz-update-cycle.service", build)

    def test_new_files_are_lf_ascii_and_the_tool_has_its_spdx_header(self):
        for path in (BIN / "fz-update-cycle", self.UNIT):
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                self.assertNotIn(b"\r", raw)
                raw.decode("ascii")
        tool = (BIN / "fz-update-cycle").read_text(encoding="ascii")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", tool[:400])


@unittest.skipIf(sys.platform == "win32", "needs POSIX flock and an executable script")
class UpdateSubprocessLock(unittest.TestCase):
    def test_a_fz_update_subprocess_can_take_the_lock_while_updates_yields(self):
        with tempfile.TemporaryDirectory(prefix="fz-cycle-lock-") as tmp:
            base = Path(tmp)
            folder = base / "update-1"
            folder.mkdir()
            manifest = {"version": "0.6.0", "build_id": "build-1", "min_version": "0.4.0",
                        "files": [
                            {"target": "EFI/Linux/froodzos-next.efi", "size": 1, "sha256": "0" * 64},
                            {"target": "froodzos/aarch64/airootfs.sfs", "size": 1, "sha256": "0" * 64}]}
            (folder / "manifest.json").write_text(json.dumps(manifest), encoding="ascii")
            mark = base / "mark.txt"
            tool = base / "fake-fz-update"
            tool.write_text(
                "#!/usr/bin/env python3\n"
                "import fcntl, os, sys\n"
                "handle = open(os.environ['FZ_UPDATE_LOCK'], 'a')\n"
                "try:\n"
                "    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
                "except OSError:\n"
                "    print('LOCKED')\n"
                "    sys.exit(9)\n"
                "open(os.environ['FZ_FAKE_TOOL_MARK'], 'w').write('got lock')\n", encoding="ascii")
            tool.chmod(0o755)
            mountpoint = base / "updates-mnt"
            mountpoint.mkdir()
            result = mock.Mock(returncode=0, stdout="", stderr="")
            real_run = CYCLE.subprocess.run

            def fake_run(argv, *args, **kwargs):
                if argv and argv[0] in ("mount", "umount"):
                    return result
                return real_run(argv, *args, **kwargs)

            environ = dict(os.environ, FZ_UPDATE_LOCK=str(base / "update.lock"),
                           FZ_UPDATE_TOOL=str(tool), FZ_FAKE_TOOL_MARK=str(mark))
            with mock.patch.dict(os.environ, environ, clear=True), \
                    mock.patch.object(CYCLE.fz_diag, "_STICK_LOCK", {"path": None, "handle": None, "depth": 0}), \
                    mock.patch.object(CYCLE.UPDATE, "discover",
                                      lambda: {"boot_disk": "sdb", "boot_dev": "/dev/sdb2"}), \
                    mock.patch.object(CYCLE.UPDATE, "read_lsblk",
                                      lambda: [{"name": "/dev/sdb3", "pkname": "/dev/sdb",
                                                "label": "FZ_UPDATES", "uuid": ""}]), \
                    mock.patch.object(CYCLE.tempfile, "mkdtemp", lambda **kw: str(mountpoint)), \
                    mock.patch.object(CYCLE.subprocess, "run", side_effect=fake_run):
                env = CYCLE.LiveEnv()
                with env.updates() as root:
                    self.assertEqual(root, str(mountpoint))
                    env.verify(str(folder))
                self.assertTrue(mark.is_file())
                self.assertEqual(mark.read_text(), "got lock")


class PowerShellUpdateCycle(unittest.TestCase):
    SCRIPT = (ROOT / "tools/fz-stick-test.ps1").read_text(encoding="utf-8")

    def test_the_switch_is_alone_and_refuses_the_other_test_parts(self):
        self.assertIn("[switch]$UpdateCycle", self.SCRIPT)
        refusal = ("if ($UpdateCycle -and ($Load -or $Recovery -or $Gate05 -or $FanCompare -or "
                   "$Android -or $Full -or $PSBoundParameters.ContainsKey('Extra'))) { throw 'Refusing: "
                   "-UpdateCycle cannot be combined with -Load, -Recovery, -Gate05, -FanCompare, -Android, "
                   "-Full or -Extra.' }")
        self.assertIn(refusal, self.SCRIPT)
        self.assertLess(self.SCRIPT.index("if ($Full) { $Load = $true"), self.SCRIPT.index("if ($UpdateCycle -and"))

    def test_the_same_disk_labels_and_both_manifest_files_are_checked_before_arming(self):
        fn = self.SCRIPT[self.SCRIPT.index("function Assert-UpdateCycleStick"):self.SCRIPT.index("function Invoke-Run")]
        for needle in ("Get-Partition -DiskNumber $Stick.Disk", "Get-Volume", "FROODZ_B", "FZ_UPDATES",
                       "DriveLetter", "update-1", "update-2", "manifest.json", "manifest.sig",
                       "Test-Path -LiteralPath"):
            self.assertIn(needle, fn)
        run = self.SCRIPT[self.SCRIPT.index("function Invoke-Run"):self.SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("if ($UpdateCycle) { Assert-UpdateCycleStick $Stick }", run)
        self.assertLess(run.index("Assert-UpdateCycleStick $Stick"), run.index("Set-NextEntry"))
        self.assertLess(run.index("Assert-UpdateCycleStick $Stick"), run.index("request.json"))
        one = self.SCRIPT[self.SCRIPT.index("'OneShot' {"):self.SCRIPT.index("'Start' {")]
        self.assertIn("if ($UpdateCycle) { Assert-UpdateCycleStick $stick }", one)
        self.assertLess(one.index("Assert-UpdateCycleStick $stick"), one.index("Invoke-Setup"))

    def test_update_cycle_field_is_written_only_when_the_switch_is_given(self):
        run = self.SCRIPT[self.SCRIPT.index("function Invoke-Run"):self.SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("if ($UpdateCycle) { $request['update_cycle'] = $true }", run)
        self.assertEqual(1, self.SCRIPT.count("$request['update_cycle']"))
        self.assertLess(run.index("if ($UpdateCycle) { $request['update_cycle'] = $true }"),
                        run.index("$json = ($request | ConvertTo-Json"))

    def test_the_help_text_names_the_update_cycle(self):
        help_text = self.SCRIPT[self.SCRIPT.index(".DESCRIPTION"):self.SCRIPT.index("#>")]
        self.assertIn("-UpdateCycle", help_text)
        self.assertIn("update_cycle", help_text)
        self.assertIn("FROODZ_B", help_text)
        self.assertIn("FZ_UPDATES", help_text)


if __name__ == "__main__":
    unittest.main()
