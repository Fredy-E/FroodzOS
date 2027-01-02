#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the opt-in recovery leg (B3) of fz-04-all: restart into the recovery entry, run it once, then end."""
import io
import json
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import test_fz_04_all as T

ALL = T.ALL

RECOVERY_MENU = (T.GRUB_CFG_WITH_WINDOWS
                 + "menuentry 'FroodzOS - 0.4 self-test (restarts once)' --id fz_selftest {\n    boot\n}\n"
                 + "menuentry 'recovery - text console, nothing saved' --id fz_recovery {\n    boot\n}\n")
RECOVERY_TEXT = ("\nRecovery verdict: PASS (pass 3, fail 0)\n"
                 "Report: /bm/Logs/b3/fz-04-recovery-1.txt\nNEXT: power off normally\n")


@unittest.skipIf(sys.platform == "win32", "uses POSIX paths and fake children")
class RecoveryBase(T.Base):
    def setUp(self):
        super().setUp()
        self.bootmnt = Path(self.temp.name) / "bootmnt"
        (self.bootmnt / "boot" / "grub").mkdir(parents=True)
        self.cfg = self.bootmnt / "boot" / "grub" / "grub.cfg"
        self.cfg.write_text(RECOVERY_MENU)
        self.envfile = self.bootmnt / "boot" / "grub" / "grubenv"
        self.envfile.write_bytes(ALL.fz_diag.grubenv_encode({"saved_entry": "0"}))
        self.request_dir = self.bootmnt / "FroodzOS-autorun"
        self.request_dir.mkdir()
        self.request_present_at_run = []
        persist = str(self.persist)
        for patcher in (mock.patch.object(ALL.fz_diag, "BOOTMNT", str(self.bootmnt)),
                        mock.patch.object(ALL.os.path, "ismount", lambda p: str(p) in (persist, str(self.bootmnt))),
                        mock.patch.object(ALL, "run_tool", self.fake_run_tool)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run_tool(self, tool, tool_args, timeout):
        if "fz-04-recovery" in str(tool):
            self.runs.append(("recovery", list(tool_args)))
            self.request_present_at_run.append((self.request_dir / "recovery.json").exists())
            return 0, RECOVERY_TEXT
        return super().fake_run_tool(tool, tool_args, timeout)

    def env(self):
        return ALL.fz_diag.grubenv_decode(self.envfile.read_bytes())

    def begin(self, **kw):
        self.call(ALL.start, no_reboot=True, **kw)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-two")

    def pending(self, **kw):
        body = {"version": 1, "id": "20261208T000000Z", "created_epoch": int(time.time()), "then": "poweroff",
                "rearm": False, "load_requested": False, "stamp": ALL.fz_diag.utc_stamp(),
                "started_epoch": time.time(), "boot1": {"verdict": "INCOMPLETE", "counts": "", "report": "/b1"},
                "boot2": {"verdict": "PASS", "counts": "", "report": "/b2"}, "load": {},
                "dirs": [str(self.out)]}
        body.update(kw)
        (self.request_dir / "recovery.json").write_text(json.dumps(body))
        return body

    def call_leg(self, on_entry=True):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), \
                mock.patch.object(ALL, "on_recovery_entry", lambda: on_entry):
            rc = ALL.recovery_leg(sleep=lambda _s: None)
        return rc, out.getvalue(), err.getvalue()


class Handover(RecoveryBase):
    """Boot 2 leaves a pending request on the stick and restarts into the recovery entry exactly once."""

    def test_no_recovery_request_means_the_run_ends_exactly_as_before(self):
        self.begin()
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        self.assertFalse((self.request_dir / "recovery.json").exists())
        self.assertNotIn("next_entry", self.env())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        self.assertNotIn("recovery", [row["id"] for row in self.summary()["results"]])

    def test_boot2_hands_over_to_the_recovery_entry_and_records_the_leg_first(self):
        self.begin(recovery=True)
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2"])
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        self.assertEqual(self.env(), {"next_entry": "fz_recovery", "fz_return": "1", "saved_entry": "0"})
        self.assertEqual(self.state()["stage"], "recovery-pending")
        body = json.loads((self.request_dir / "recovery.json").read_text())
        self.assertEqual((body["then"], body["load_requested"], body["dirs"]), ("poweroff", False, [str(self.out)]))
        self.assertEqual(body["boot1"]["verdict"], "INCOMPLETE")
        self.assertEqual(body["boot2"]["verdict"], "INCOMPLETE")
        self.assertIn("restarts by itself into the recovery entry", out)
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["recovery"]["status"], "skip")
        self.assertIn("pending", rows["recovery"]["detail"])

    def test_the_load_runs_before_the_recovery_handover(self):
        self.begin(recovery=True, load=True)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 0)
        self.assertEqual([name for name, _ in self.runs], ["b2", "load"])
        self.assertEqual(self.systemctl, [["--no-block", "reboot"]])
        body = json.loads((self.request_dir / "recovery.json").read_text())
        self.assertEqual((body["load_requested"], body["load"]["verdict"]), (True, "PASS"))

    def test_the_handover_keeps_the_summary_on_the_stick_not_the_persistent_copy(self):
        persist_reports = str(self.persist / "accept" / "reports")
        with mock.patch.object(ALL.fz_diag, "report_dirs",
                               lambda override="", create=False: [str(self.out), persist_reports]):
            self.begin(recovery=True)
            self.call(ALL.resume)
        body = json.loads((self.request_dir / "recovery.json").read_text())
        self.assertEqual(body["dirs"], [str(self.out)])

    def test_a_menu_without_the_recovery_entry_finishes_without_a_third_restart(self):
        self.cfg.write_text(T.GRUB_CFG_WITH_WINDOWS)
        self.begin(recovery=True)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        self.assertFalse((self.request_dir / "recovery.json").exists())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["recovery"]["status"], "fail")
        self.assertIn("no recovery entry", rows["recovery"]["detail"])
        self.assertNotIn("next_entry", self.env())

    def test_a_failed_rearm_means_no_third_restart(self):
        self.begin(recovery=True, rearm_bootnext=True)
        rc, _, _ = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        self.assertFalse((self.request_dir / "recovery.json").exists())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        self.assertNotIn("next_entry", self.env())
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertIn("could not be set again", rows["recovery"]["detail"])

    def test_a_failing_restart_command_takes_back_the_one_shot_settings_and_the_request(self):
        T.laptop_firmware(self.efivars)
        self.begin(recovery=True, rearm_bootnext=True)
        with mock.patch.object(ALL, "systemctl", lambda *a: self.systemctl.append(list(a)) or (1, "Failed")):
            rc, _, err = self.call(ALL.resume)
        self.assertEqual(rc, 1)
        self.assertIn("command failed", err)
        self.assertFalse((self.efivars / ("BootNext-" + T.GUID)).exists())
        self.assertNotIn("next_entry", self.env())
        self.assertFalse((self.request_dir / "recovery.json").exists())
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["recovery"]["status"], "fail")

    def test_a_finished_leg_does_not_block_the_next_manual_run(self):
        # the recovery boot cannot reach the persistent state file, so the marker is still there afterwards
        self.begin(recovery=True)
        self.call(ALL.resume)
        self.assertEqual(self.state()["stage"], "recovery-pending")
        self.runs.clear()
        rc, _, err = self.call(ALL.start, no_reboot=True)
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.state()["stage"], "boot1-done")

    def test_a_later_persistent_boot_forgets_the_handed_over_marker(self):
        self.begin(recovery=True)
        self.call(ALL.resume)
        self.runs.clear()
        rc, out, _ = self.call(ALL.resume)
        self.assertEqual((rc, self.runs), (0, []))
        self.assertFalse((self.persist / "accept" / "fz-04-all.json").exists())
        self.assertIn("handed over", out)


class Legacy(RecoveryBase):
    """The --recovery-leg mode: only the recovery entry, only a valid pending request, and only once."""

    def test_the_recovery_check_runs_once_and_the_final_summary_has_every_half(self):
        self.begin(recovery=True)
        self.call(ALL.resume)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-three")
        rc, out, _ = self.call_leg()
        self.assertEqual(rc, 0)
        self.assertEqual(self.runs, [("recovery", [])])
        self.assertEqual(self.request_present_at_run, [False])          # archived before fz-04-recovery ran
        self.assertFalse((self.request_dir / "recovery.json").exists())
        (done,) = list((self.request_dir / "done").glob("*-recovery.json"))
        self.assertEqual(json.loads(done.read_text())["outcome"], "started")
        self.assertEqual(self.systemctl, [["--no-block", "poweroff"]])
        files = sorted(self.out.glob("fz-04-all-*.json"))
        self.assertEqual(len(files), 1)                                 # the preliminary summary was replaced in place
        body = json.loads(files[0].read_text())
        rows = {row["id"]: row for row in body["results"]}
        self.assertEqual(rows["boot1"]["status"], "info")
        self.assertEqual(rows["boot2"]["status"], "info")
        self.assertEqual(rows["load"]["status"], "skip")
        self.assertEqual(rows["recovery"]["status"], "pass")
        self.assertEqual(body["then"], "poweroff")

    def test_a_second_run_finds_nothing_and_cannot_loop(self):
        self.begin(recovery=True)
        self.call(ALL.resume)
        self.runs.clear()
        self.systemctl.clear()
        self.boot_ids.append("boot-three")
        self.call_leg()
        self.runs.clear()
        self.systemctl.clear()
        rc, out, _ = self.call_leg()
        self.assertEqual((rc, self.runs, self.systemctl), (0, [], []))
        self.assertIn("no recovery check is pending", out)

    def test_no_request_on_the_recovery_entry_does_nothing(self):
        rc, out, _ = self.call_leg()
        self.assertEqual((rc, self.runs, self.systemctl), (0, [], []))
        self.assertIn("no recovery check is pending", out)

    def test_the_leg_does_nothing_on_any_other_boot_even_with_a_request(self):
        self.pending()
        rc, out, _ = self.call_leg(on_entry=False)
        self.assertEqual((rc, self.runs, self.systemctl), (0, [], []))
        self.assertIn("not the recovery entry", out)
        self.assertTrue((self.request_dir / "recovery.json").exists())

    def test_an_invalid_request_is_refused_and_set_aside_without_running_anything(self):
        (self.request_dir / "recovery.json").write_text("{")
        rc, out, _ = self.call_leg()
        self.assertEqual((rc, self.runs, self.systemctl), (1, [], []))
        self.assertIn("refused", out)
        self.assertFalse((self.request_dir / "recovery.json").exists())
        (done,) = list((self.request_dir / "done").glob("*-recovery.json"))
        self.assertIn("refused", json.loads(done.read_text())["outcome"])

    def test_a_recovery_failure_still_writes_the_summary_and_ends_as_asked(self):
        self.pending(then="stay")
        self.fake_run_tool = lambda tool, a, t: (1, "\nRecovery verdict: FAIL (pass 2, fail 1)\n")
        with mock.patch.object(ALL, "run_tool", self.fake_run_tool):
            rc, _, _ = self.call_leg()
        self.assertEqual(rc, 1)
        self.assertEqual(self.systemctl, [])                            # --then stay
        rows = {row["id"]: row for row in self.summary()["results"]}
        self.assertEqual(rows["recovery"]["status"], "fail")

    def test_an_old_or_malformed_request_is_refused(self):
        self.pending(created_epoch=int(time.time()) - ALL.RECOVERY_MAX_AGE_S - 60)
        rc, _, _ = self.call_leg()
        self.assertEqual((rc, self.runs), (1, []))
        self.assertFalse((self.request_dir / "recovery.json").exists())

    def test_the_validator_refuses_unknown_or_unsafe_requests(self):
        good = self.pending()
        self.assertIsNotNone(ALL.validate_recovery(json.dumps(good))[0])
        for change, fragment in ((dict(then="reboot"), "unknown ending"), (dict(rearn=True), "unknown field"),
                                 (dict(id="../x"), "unsafe id"), (dict(dirs=[]), "dirs"),
                                 (dict(stamp="x"), "stamp"), (dict(started_epoch="now"), "started_epoch")):
            with self.subTest(change=change):
                body = dict(good, **change)
                got, why = ALL.validate_recovery(json.dumps(body))
                self.assertIsNone(got)
                self.assertIn(fragment, why)


class Wiring(unittest.TestCase):
    def test_the_recovery_autorun_unit_is_gated_by_the_recovery_entry_and_checks_for_the_request_itself(self):
        unit = (T.OVERLAY / "etc/systemd/system/fz-04-recovery-autorun.service").read_text()
        self.assertIn("ConditionKernelCommandLine=fz_recovery_autorun=1", unit)
        self.assertNotIn("ConditionPathExists=", unit)   # copy A may be the other partition when B runs
        self.assertIn("ExecStart=/usr/local/bin/fz-04-all --recovery-leg", unit)
        self.assertIn("After=fz-smartlog.service", unit)
        self.assertNotIn("fz_persist=1", unit)
        self.assertNotIn("ConditionPathExists=/run/fz-persist", unit)

    def test_build_root_installs_the_unit_and_enables_it(self):
        build = (T.ROOT / "builder/public-image/build-root.sh").read_text()
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        self.assertIn(" etc/systemd/system/fz-04-recovery-autorun.service ", install)
        self.assertRegex(build, r'ln -sf \.\./fz-04-recovery-autorun\.service '
                                r'"\$BASE/merged/etc/systemd/system/multi-user\.target\.wants/')

    def test_parse_stage_reads_the_recovery_verdict(self):
        info = ALL.parse_stage(RECOVERY_TEXT)
        self.assertEqual((info["verdict"], info["counts"]), ("PASS", "pass 3, fail 0"))
        self.assertTrue(info["report"].endswith("fz-04-recovery-1.txt"))

    def test_the_command_line_accepts_the_opt_in_switch(self):
        seen = {}
        with mock.patch.object(ALL, "start", lambda namespace, sleep=None: seen.setdefault("args", namespace) and 0):
            ALL.main(["--recovery"])
        self.assertTrue(seen["args"].recovery)
        with mock.patch.object(ALL, "recovery_leg", lambda: seen.setdefault("leg", True) and 0):
            self.assertEqual(ALL.main(["--recovery-leg"]), 0)
        self.assertTrue(seen["leg"])


if __name__ == "__main__":
    unittest.main()
