#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the read-only FroodzOS beta gate tool (rows 1-6 of BETA-CRITERIA)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "fz-beta-gate.py"

BOOT1 = "11111111-1111-4111-8111-111111111111"
BOOT2 = "22222222-2222-4222-8222-222222222222"
BOOT3 = "33333333-3333-4333-8333-333333333333"
EXTRA_BOOT = "44444444-4444-4444-8444-444444444444"
LATER_BOOT = "55555555-5555-4555-8555-555555555555"
BUILD = "test-build-0.5"
OTHER_BUILD = "test-build-other"
VERSION05 = "0.5.0-alpha.1"
VERSION04 = "0.4.0-alpha.1"


def res(cid, status="pass", detail=""):
    return {"id": cid, "title": cid, "status": status, "detail": str(detail)}


def report(tool, results, boot, utc, **extra):
    body = {"tool": tool, "verdict": "PASS", "counts": {}, "boot": boot.replace("-", ""),
            "utc": utc, "board": "83N3", "evidence": "live", "seconds": 0, "results": results}
    body.update(extra)
    return body


def base_files(version=VERSION05, build=BUILD):
    identity = res("identity", "pass",
                   "version %s build %s kernel 1.0-test machine 83N3" % (version, build))
    b1 = [
        identity,
        res("kernel-backstop", "pass", "pinned kernel-backstop delay=10000 ms; synthetic"),
        res("internal-ro", "pass", "all nodes read-only"),
        res("disk", "pass", "synthetic disk read-only"),
        res("touchpad", "pass", "found"),
        res("touchpad-tap", "pass", "tapToClick on event2: b true"),
        res("touchpad-natural-scroll", "pass", "naturalScroll on event2: b true"),
        res("volume-keys", "pass", "keys present"),
        res("backlight", "pass", "backlight 1/1"),
        res("wifi", "pass", "connected"),
        res("wifi-band", "info", "2400 MHz, band 2.4 GHz, channel 1"),
        res("wifi-band", "info", "5000 MHz, band 5 GHz, channel 36"),
        res("download", "pass", "synthetic download ok"),
        res("wifi-stayed", "pass", "0 disconnect events"),
        res("battery", "pass", "100%"),
        res("ac", "pass", "charger online"),
        res("windows-install-arm64", "pass", "install ok"),
        res("windows-run-arm64", "pass", "run ok"),
        res("windows-install-x64", "pass", "install ok"),
        res("windows-run-x64", "pass", "run ok"),
        res("windows-install-sumatra-arm64", "pass", "install ok"),
        res("windows-run-sumatra-arm64", "pass", "run ok"),
    ]
    b2 = [
        identity,
        res("internal-ro", "pass", "all nodes read-only"),
        res("disk", "pass", "synthetic disk read-only"),
        res("battery", "pass", "100%"),
        res("ac", "pass", "charger online"),
        res("prev-shutdown", "pass", "clean"),
        res("wifi", "pass", "connected"),
        res("windows-survived-arm64", "pass", "survived"),
        res("windows-survived-x64", "pass", "survived"),
        res("windows-survived-sumatra-arm64", "pass", "survived"),
    ]
    recovery = [
        res("recovery-console", "pass", "graphical.target=inactive getty@tty1=active"),
        res("recovery-usb", "pass", "write probe ok"),
        res("disk", "pass", "synthetic disk read-only"),
    ]
    all_results = [
        res("android-before", "pass", "lifecycle before PASS"),
        res("android-after", "pass", "lifecycle after PASS"),
    ]
    load_results = [res("load", "pass", "synthetic load completed")]
    load_dict = {"minutes": 45.0, "abort_c": 95.0, "max_c": 91.5, "stopped": "completed"}
    return {
        "b1": ("boot-%s/fz-04-boot1-20260101T000001Z.json" % BOOT1,
               report("fz-04-boot1", b1, BOOT1, "20260101T000001Z", boot_entry="B1")),
        "b2": ("boot-%s/fz-04-boot2-20260101T000002Z.json" % BOOT2,
               report("fz-04-boot2", b2, BOOT2, "20260101T000002Z", boot_entry="B2")),
        "recovery": ("boot-%s/fz-04-recovery-20260101T000003Z.json" % BOOT3,
                     report("fz-04-recovery", recovery, BOOT3, "20260101T000003Z", boot_entry="B3")),
        "all": ("boot-%s/fz-04-all-20260101T000004Z.json" % BOOT2,
                report("fz-04-all", all_results, BOOT3, "20260101T000004Z", boot_entry="ALL",
                       boot1={"report": "/run/archiso/bootmnt/Logs/boot-%s, /run/synthetic/persist" % BOOT1},
                       boot2={"report": "/run/archiso/bootmnt/Logs/boot-%s" % BOOT2},
                       recovery={"report": "/run/archiso/bootmnt/Logs/boot-%s" % BOOT3})),
        "load": ("boot-%s/fz-05-load-20260101T000005Z.json" % BOOT2,
                 report("fz-05-load", load_results, BOOT2, "20260101T000005Z",
                        boot_entry="B5-load", load=load_dict)),
    }


def set_status(files, key, cid, status, occurrence=0):
    matches = [r for r in files[key][1]["results"] if r.get("id") == cid]
    if occurrence < len(matches):
        matches[occurrence]["status"] = status
    else:
        files[key][1]["results"].append(res(cid, status, "synthetic"))


def remove_id(files, key, cid):
    body = files[key][1]
    body["results"] = [r for r in body["results"] if r.get("id") != cid]


class BetaGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-beta-gate-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.evidence = self.base / "evidence"

    def write_files(self, files, root=None):
        root = Path(root or self.evidence)
        for rel, body in files.values():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, indent=1), encoding="utf-8")
        return root

    def run_gate(self, *args):
        return subprocess.run([sys.executable, "-I", str(TOOL)] + [str(a) for a in args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=60)

    def assert_row(self, output, number, status):
        prefix = "%d. " % number
        line = next((line for line in output.splitlines() if line.startswith(prefix)), "")
        self.assertTrue(line, output)
        self.assertTrue(line.endswith(": " + status), line)

    def test_all_pass_05_build_exits_zero_with_gate_pass(self):
        root = self.write_files(base_files())
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for row in range(1, 7):
            self.assert_row(proc.stdout, row, "PASS")
        self.assertIn("GATE: PASS", proc.stdout)
        self.assertIn("rows 7-9", proc.stdout)
        self.assertIn("owner's acceptance", proc.stdout)

    def test_same_evidence_with_04_version_is_rehearsal_never_pass(self):
        root = self.write_files(base_files(version=VERSION04))
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        for row in range(1, 7):
            self.assert_row(proc.stdout, row, "PASS")
        self.assertIn("REHEARSAL:", proc.stdout)
        self.assertNotIn("GATE: PASS", proc.stdout)

    def test_each_row_missing_and_fail_case(self):
        def drop_5ghz(files):
            files["b1"][1]["results"] = [r for r in files["b1"][1]["results"]
                                         if not (r.get("id") == "wifi-band"
                                                 and "band 5 GHz" in r.get("detail", ""))]

        def drop_sumatra(files):
            for cid in ("windows-install-sumatra-arm64", "windows-run-sumatra-arm64"):
                remove_id(files, "b1", cid)
            remove_id(files, "b2", "windows-survived-sumatra-arm64")

        cases = [
            (1, "MISSING", lambda f: remove_id(f, "b1", "kernel-backstop")),
            (1, "FAIL", lambda f: set_status(f, "b1", "kernel-backstop", "fail")),
            (2, "MISSING", lambda f: remove_id(f, "b1", "touchpad")),
            (2, "FAIL", lambda f: set_status(f, "b1", "volume-keys", "fail")),
            (3, "MISSING", drop_5ghz),
            (3, "FAIL", lambda f: set_status(f, "b1", "download", "fail")),
            (4, "MISSING", lambda f: f.pop("load")),
            (4, "FAIL", lambda f: set_status(f, "load", "load", "fail")),
            (5, "MISSING", drop_sumatra),
            (5, "FAIL", lambda f: set_status(f, "b1", "windows-run-x64", "fail")),
            (6, "MISSING", lambda f: remove_id(f, "all", "android-after")),
            (6, "FAIL", lambda f: set_status(f, "all", "android-before", "fail")),
        ]
        for number, expected, mutate in cases:
            with self.subTest(row=number, expected=expected):
                files = base_files()
                mutate(files)
                root = self.write_files(files, self.base / ("case-%d-%s" % (number, expected)))
                proc = self.run_gate(root, "--build", BUILD)
                self.assert_row(proc.stdout, number, expected)
                self.assertIn("fz-04-", proc.stdout)
                self.assertEqual(proc.returncode, 1 if expected == "FAIL" else 2,
                                 proc.stdout + proc.stderr)

    def test_emulator_and_other_board_reports_are_ignored_and_counted(self):
        files = base_files()
        emulator = report("fz-04-boot1", [res("download", "fail", "emulator failure")],
                          EXTRA_BOOT, "20260102T000001Z")
        emulator["evidence"] = "emulator"
        other_board = report("fz-04-boot2", [res("download", "fail", "other board failure")],
                             EXTRA_BOOT, "20260102T000002Z")
        other_board["board"] = "other-board"
        files["emu"] = ("boot-emu/fz-04-boot1-20260102T000001Z.json", emulator)
        files["board"] = ("boot-board/fz-04-boot2-20260102T000002Z.json", other_board)
        root = self.write_files(files)
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GATE: PASS", proc.stdout)
        self.assertIn("ignored 2 report(s)", proc.stdout)
        self.assertIn("evidence=emulator", proc.stdout)
        self.assertIn("board=other-board", proc.stdout)

    def test_another_build_is_not_counted_and_is_listed_as_untied(self):
        files = base_files()
        other = report("fz-04-boot1", [
            res("identity", "pass", "version 0.5.0-alpha.9 build %s kernel 1.0-test machine 83N3"
                % OTHER_BUILD),
            res("download", "fail", "other build failure"),
        ], EXTRA_BOOT, "20260102T000001Z")
        files["other"] = ("boot-other/fz-04-boot1-20260102T000001Z.json", other)
        root = self.write_files(files)
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GATE: PASS", proc.stdout)
        self.assertIn("not tied to build %s" % BUILD, proc.stdout)
        self.assertIn("boot-other/fz-04-boot1-20260102T000001Z.json", proc.stdout)
        other_proc = self.run_gate(root, "--build", OTHER_BUILD)
        self.assertNotEqual(other_proc.returncode, 0, other_proc.stdout + other_proc.stderr)
        self.assertNotIn("GATE: PASS", other_proc.stdout)

    def test_fail_plus_later_pass_stays_fail(self):
        files = base_files()
        set_status(files, "b1", "download", "fail")
        later = report("fz-04-boot1", [
            res("identity", "pass", "version %s build %s kernel 1.0-test machine 83N3" % (VERSION05, BUILD)),
            res("download", "pass", "later pass"),
        ], LATER_BOOT, "20260102T000001Z")
        files["later"] = ("boot-later/fz-04-boot1-20260102T000001Z.json", later)
        root = self.write_files(files)
        proc = self.run_gate(root, "--build", BUILD)
        self.assert_row(proc.stdout, 3, "FAIL")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("download: fail", proc.stdout)

    def test_failed_check_that_no_row_names_blocks_the_gate(self):
        files = base_files()
        files["b1"][1]["results"].append(res("kernel", "fail", "synthetic oops"))
        root = self.write_files(files)
        proc = self.run_gate(root, "--build", BUILD)
        for row in range(1, 7):
            self.assert_row(proc.stdout, row, "PASS")
        self.assertIn("GATE: FAIL", proc.stdout)
        self.assertIn("kernel: fail (boot-%s/" % BOOT1, proc.stdout)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    def test_fail_verdict_without_a_failed_check_blocks_the_gate(self):
        files = base_files()
        files["recovery"][1]["verdict"] = "FAIL"
        proc = self.run_gate(self.write_files(files), "--build", BUILD)
        self.assertIn("verdict FAIL (boot-%s/" % BOOT3, proc.stdout)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    def test_run_whose_second_half_never_started_counts_as_a_failure(self):
        files = base_files()
        files["halted"] = ("boot-%s/fz-04-all-20260102T000009Z.json" % BOOT1, report(
            "fz-04-all", [res("boot2", "fail", "second half impossible")], BOOT1, "20260102T000009Z",
            boot1={"report": "/run/archiso/bootmnt/Logs/boot-%s" % BOOT1}))
        proc = self.run_gate(self.write_files(files), "--build", BUILD)
        self.assertIn("boot2: fail", proc.stdout)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    def test_wifi_must_reconnect_after_the_restart(self):
        files = base_files()
        remove_id(files, "b2", "wifi")
        proc = self.run_gate(self.write_files(files), "--build", BUILD)
        self.assert_row(proc.stdout, 3, "MISSING")
        self.assertIn("wifi reconnect after the restart: missing", proc.stdout)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_load_duration_temperature_and_abort_limits_are_rejected(self):
        for field, value in (("minutes", 29.0), ("minutes", 61.0),
                             ("max_c", 95.0), ("abort_c", 100.0)):
            with self.subTest(field=field, value=value):
                files = base_files()
                files["load"][1]["load"][field] = value
                root = self.write_files(files, self.base / ("load-%s-%s" % (field, value)))
                proc = self.run_gate(root, "--build", BUILD)
                self.assert_row(proc.stdout, 4, "FAIL")
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("fz-05-load-", proc.stdout)

    def test_5ghz_out_of_scope_with_and_without_reason(self):
        def without_5ghz():
            files = base_files()
            files["b1"][1]["results"] = [r for r in files["b1"][1]["results"]
                                         if not (r.get("id") == "wifi-band"
                                                 and "band 5 GHz" in r.get("detail", ""))]
            return self.write_files(files, self.base / "out-5ghz")

        root = without_5ghz()
        missing = self.run_gate(root, "--build", BUILD)
        self.assert_row(missing.stdout, 3, "MISSING")
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)

        reason = "no 5 GHz access point in the test room"
        passed = self.run_gate(root, "--build", BUILD, "--out-of-scope", "5ghz=" + reason)
        self.assert_row(passed.stdout, 3, "PASS")
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("OUT 5ghz: " + reason, passed.stdout)
        self.assertIn("GATE: PASS", passed.stdout)

        empty = self.run_gate(root, "--build", BUILD, "--out-of-scope", "5ghz=")
        self.assert_row(empty.stdout, 3, "MISSING")
        self.assertEqual(empty.returncode, 2, empty.stdout + empty.stderr)
        self.assertNotIn("GATE: PASS", empty.stdout)

    def test_duplicate_reports_are_dropped(self):
        files = base_files()
        rel, body = files["b1"]
        files["copy"] = ("boot-copy/" + Path(rel).name, body)
        root = self.write_files(files)
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("dropped duplicate report", proc.stdout)
        self.assertIn("GATE: PASS", proc.stdout)

    def test_broken_and_foreign_json_are_skipped_with_notes(self):
        root = self.write_files(base_files())
        (root / "fz-04-boot1-broken.json").write_text("{not valid json", encoding="utf-8")
        (root / "08-graphics.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
        proc = self.run_gate(root, "--build", BUILD)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GATE: PASS", proc.stdout)
        self.assertIn("fz-04-boot1-broken.json", proc.stdout)
        self.assertIn("not valid JSON", proc.stdout)
        self.assertIn("skipped 1 JSON file(s) that are not test reports", proc.stdout)

    def test_json_refuses_inside_evidence_and_writes_relative_paths_outside(self):
        root = self.write_files(base_files())
        inside = root / "out.json"
        refused = self.run_gate(root, "--build", BUILD, "--json", inside)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertFalse(inside.exists())
        self.assertIn("refusing to write JSON inside an evidence directory", refused.stderr)

        outside = self.base / "result.json"
        written = self.run_gate(root, "--build", BUILD, "--json", outside)
        self.assertEqual(written.returncode, 0, written.stdout + written.stderr)
        text = outside.read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual(data["overall"], "GATE: PASS")
        self.assertEqual(len(data["rows"]), 6)
        self.assertTrue(all(row["status"] == "PASS" for row in data["rows"]))
        self.assertNotIn(str(root.resolve()), text)
        self.assertNotIn(root.resolve().as_posix(), text)
        self.assertTrue(any(rel.startswith("boot-%s/" % BOOT1) for rel in data["tied_reports"]))

    def test_without_build_lists_build_ids_and_exits_two(self):
        root = self.write_files(base_files())
        proc = self.run_gate(root)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("build ids found:", proc.stdout)
        self.assertIn(BUILD, proc.stdout)
        self.assertNotIn("GATE: PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
