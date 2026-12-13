#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the opt-in 0.5 load gate (fz-05-load) and Android (fz-waydroid) legs of fz-04-all."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import test_fz_04_all as T
from test_fz_04_autorun import AUTO

ALL = T.ALL

B5_PASS = ("\nB5-load verdict: PASS (pass 5, fail 0)\n"
           "Report: /bm/Logs/b5/fz-05-load-1.json\n"
           "SUMMARY B5-load PASS: 45 min, max 70.0 C at x86_pkg_temp, guard cap: policy0 none\n"
           "NEXT: shut down\n")
ANDROID_BEFORE = ("fz-waydroid lifecycle: before restart; nothing is downloaded\n"
                  "fz-waydroid lifecycle: RESULT: PREPARED (1 app(s); DNS ok; HTTPS ok; ABI arm64-v8a; state /p)\n")
ANDROID_AFTER = ("fz-waydroid lifecycle: after restart\n"
                 "fz-waydroid lifecycle: RESULT: PASS (1 app(s) installed and launched after a restart; DNS ok; "
                 "HTTPS ok; ABI arm64-v8a)\n")
RECOVERY_TEXT = "\nRecovery verdict: PASS (pass 3, fail 0)\nReport: /bm/Logs/b3/fz-04-recovery-1.txt\n"


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.bootmnt = Path(self.temp.name) / "bootmnt"
        (self.bootmnt / "boot" / "grub").mkdir(parents=True)
        (self.bootmnt / "boot" / "grub" / "grub.cfg").write_text(
            T.GRUB_CFG_WITH_WINDOWS
            + "menuentry 'self-test' --id fz_selftest {\n    boot\n}\n"
            + "menuentry 'recovery' --id fz_recovery {\n    boot\n}\n")
        (self.bootmnt / "boot" / "grub" / "grubenv").write_bytes(ALL.fz_diag.grubenv_encode({"saved_entry": "0"}))
        (self.bootmnt / "FroodzOS-autorun").mkdir()
        self.apks = self.bootmnt / "FroodzOS-addons" / "android-apks"
        self.apks.mkdir(parents=True)
        (self.apks / "apps.tsv").write_text("org.example\tapp.apk\n")
        self.waydroid = Path(self.temp.name) / "waydroid"
        (self.waydroid / "images").mkdir(parents=True)
        (self.waydroid / "images" / "system.img").write_text("system\n")
        (self.waydroid / "images" / "vendor.img").write_text("vendor\n")
        self.texts.update({"gate05": B5_PASS, "android-before": ANDROID_BEFORE, "android-after": ANDROID_AFTER})
        persist = str(self.persist)
        for patcher in (mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.bootmnt)),
                        mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(self.bootmnt))),
                        mock.patch.object(ALL, "run_tool", self.fake_run_tool),
                        mock.patch.dict(os.environ, {"FZ_WAYDROID_DIR": str(self.waydroid)})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run_tool(self, tool, tool_args, timeout):
        tool_args = list(tool_args)
        name = str(tool)
        if "fz-05-load" in name:
            self.runs.append(("gate05", tool_args))
            return 0, self.texts["gate05"]
        if "fz-waydroid" in name:
            phase = "before" if "--before" in tool_args else "after"
            self.runs.append(("android-" + phase, tool_args))
            return 0, self.texts["android-" + phase]
        if "fz-04-recovery" in name:
            self.runs.append(("recovery", tool_args))
            return 0, RECOVERY_TEXT
        return super().fake_run_tool(tool, tool_args, timeout)

    def begin(self, **kw):
        self.call(ALL.start, no_reboot=True, **kw)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")


class Gate05(Base):
    def test_the_load_leg_uses_fz_05_load_with_the_recorded_minutes(self):
        self.begin(gate05=True, minutes=45.0)
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "gate05"])
        self.assertEqual(self.runs[1][1], ["--minutes", "45"])
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "pass")
        self.assertIn("verdict PASS", rows["load"]["detail"])
        self.assertIn("SUMMARY B5-load PASS: 45 min, max 70.0 C", rows["load"]["detail"])
        self.assertIn("fz-05-load", rows["load"]["title"])
        self.assertEqual(self.summary()["verdict"], "PASS")
        self.assertIn("fz-05-load, 0.5 gate", out)

    def test_gate05_implies_the_load_and_keeps_the_default_45_minutes(self):
        self.call(ALL.start, no_reboot=True, gate05=True, minutes=45.0)
        state = self.state()
        self.assertEqual((state["load"], state["gate05"], state["minutes"]), (True, True, 45.0))
        self.assertNotIn("android", state)

    def test_the_command_line_defaults_gate05_to_45_and_plain_load_to_10(self):
        seen = []

        def fake_start(namespace, sleep=None):
            seen.append(namespace.minutes)
            return 0
        with mock.patch.object(ALL, "start", fake_start):
            ALL.main(["--gate05"])
            ALL.main([])
        self.assertEqual(seen, [45.0, 10.0])

    def test_an_incomplete_gate_result_is_not_pass(self):
        self.texts["gate05"] = ("\nB5-load verdict: INCOMPLETE (pass 2, fail 0)\n"
                                "SUMMARY B5-load INCOMPLETE: 45 min planned, no load was started (no charger)\n")
        self.begin(gate05=True, minutes=45.0)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "fail")
        self.assertIn("verdict INCOMPLETE", rows["load"]["detail"])
        self.assertIn("SUMMARY B5-load INCOMPLETE", rows["load"]["detail"])
        self.assertEqual(self.summary()["verdict"], "FAIL")

    def test_a_missing_gate_result_is_not_pass(self):
        self.texts["gate05"] = "Traceback ...\n"
        self.begin(gate05=True, minutes=45.0)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "fail")
        self.assertIn("no verdict", rows["load"]["detail"])

    def test_a_pass_without_the_summary_line_is_not_pass(self):
        self.texts["gate05"] = "\nB5-load verdict: PASS (pass 5, fail 0)\n"
        self.begin(gate05=True, minutes=45.0)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["load"]["status"], "fail")
        self.assertIn("no SUMMARY", rows["load"]["detail"])


class Android(Base):
    def test_boot1_and_boot2_results_are_one_item_each_and_use_the_persistent_state(self):
        rc, out, _ = self.call(ALL.start, no_reboot=True, android=True)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b1", "android-before"])
        before = self.runs[1][1]
        self.assertEqual(before[:3], ["lifecycle", "--before", "--apks"])
        self.assertEqual(before[3], str(self.apks))
        self.assertEqual(before[before.index("--state") + 1], str(self.persist / "accept" / "fz-waydroid-lifecycle.state"))
        report = before[before.index("--report") + 1]
        self.assertTrue(report.startswith(str(self.persist)))
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "android-after"])
        self.assertIn("--after", self.runs[1][1])
        body = self.summary()
        rows = {row["id"]: row for row in body["results"]}
        self.assertEqual(rows["android-before"]["status"], "pass")
        self.assertIn("RESULT: PREPARED", rows["android-before"]["detail"])
        self.assertEqual(rows["android-after"]["status"], "pass")
        self.assertIn("RESULT: PASS", rows["android-after"]["detail"])
        self.assertEqual(body["verdict"], "PASS")
        self.assertIn("Android app check", out)

    def test_a_missing_apps_tsv_records_skip_and_incomplete(self):
        (self.apks / "apps.tsv").unlink()
        rc, out, _ = self.call(ALL.start, no_reboot=True, android=True)
        self.assertEqual(rc, 0)
        self.assertIn("Android check is skipped", out)
        self.assertIn("apps.tsv is missing", self.state()["android_before"]["skip"])
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        body = self.summary()
        rows = {row["id"]: row for row in body["results"]}
        for cid in ("android-before", "android-after"):
            self.assertEqual(rows[cid]["status"], "skip")
            self.assertIn("apps.tsv is missing", rows[cid]["detail"])
            self.assertTrue(rows[cid]["required"])
        self.assertEqual(body["verdict"], "INCOMPLETE")
        self.assertEqual([name for name, _ in self.runs], ["b2"])

    def test_uninitialised_images_and_a_missing_apk_folder_are_skip_reasons(self):
        (self.waydroid / "images" / "vendor.img").unlink()
        with mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (str(self.persist), str(self.bootmnt))):
            self.assertIn("not initialised", ALL.android_skip_reason())
        (self.waydroid / "images" / "vendor.img").write_text("vendor\n")
        (self.apks / "apps.tsv").unlink()
        self.apks.rmdir()
        self.assertIn("APK folder is missing", ALL.android_skip_reason())

    def test_a_missing_persistent_partition_is_a_skip_reason(self):
        with mock.patch.object(ALL.os.path, "ismount", lambda p: False):
            self.assertIn("persistent partition is not mounted", ALL.android_skip_reason())

    def test_a_failed_after_check_makes_the_run_fail(self):
        self.texts["android-after"] = ("fz-waydroid lifecycle: RESULT: FAIL (1 problem(s); see lines above)\n")
        self.begin(android=True)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["android-before"]["status"], "pass")
        self.assertEqual(rows["android-after"]["status"], "fail")
        self.assertIn("RESULT: FAIL", rows["android-after"]["detail"])

    def test_without_the_option_nothing_android_runs_and_no_item_appears(self):
        self.begin()
        self.call(ALL.resume)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        ids = [row["id"] for row in self.summary()["results"]]
        self.assertNotIn("android-before", ids)
        self.assertNotIn("android-after", ids)
        self.assertNotIn("gate05", self.state() if (self.persist / "accept" / "fz-04-all.json").exists() else {})

    def test_the_android_items_survive_the_recovery_handover(self):
        self.begin(android=True, recovery=True)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        body = json.loads((self.bootmnt / "FroodzOS-autorun" / "recovery.json").read_text())
        self.assertEqual(body["android_before"]["verdict"], "PREPARED")
        self.assertEqual(body["android_after"]["verdict"], "PASS")
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-three")
        with mock.patch.object(ALL, "on_recovery_entry", lambda: True):
            rc = ALL.recovery_leg(sleep=lambda _s: None)
        self.assertEqual(rc, 0)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["android-before"]["status"], "pass")
        self.assertEqual(rows["android-after"]["status"], "pass")
        self.assertEqual(self.summary()["verdict"], "PASS")


class Request(unittest.TestCase):
    def request(self, **kw):
        body = {"version": 1, "id": "20261207T100000Z", "created_epoch": int(time.time()), "then": "windows"}
        body.update(kw)
        return json.dumps(body)

    def test_the_new_fields_are_booleans_and_gate05_defaults_to_45_minutes(self):
        got, why = AUTO.validate(self.request(gate05=True))
        self.assertEqual((got["gate05"], got["minutes"]), (True, 45.0), why)
        got, why = AUTO.validate(self.request(android=True, minutes=12))
        self.assertEqual((got["android"], got["minutes"]), (True, 12.0), why)
        for field in ("gate05", "android"):
            got, why = AUTO.validate(self.request(**{field: "yes"}))
            self.assertIsNone(got)
            self.assertIn("%s must be" % field, why)

    def test_the_minutes_bounds_are_unchanged(self):
        for minutes in (1, 45, 60):
            self.assertIsNotNone(AUTO.validate(self.request(gate05=True, minutes=minutes))[0])
        for minutes in (0, 0.5, 61):
            got, why = AUTO.validate(self.request(gate05=True, minutes=minutes))
            self.assertIsNone(got)
            self.assertIn("minutes must be", why)


if __name__ == "__main__":
    unittest.main()
