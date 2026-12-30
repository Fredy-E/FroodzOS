#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for tools/endurance-report.py with made-up evidence folders."""
import contextlib, importlib.util, io, json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("endurance_report", ROOT / "tools" / "endurance-report.py")
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["endurance_report"] = MOD
SPEC.loader.exec_module(MOD)
def report(boot="b1", utc="20260101T000000Z", fail=0, passed=1, skip=0, tool="fz-04-boot1", build="img", **extra):
    body = {"tool": tool, "verdict": "PASS" if fail == 0 else "FAIL",
            "counts": {"pass": passed, "fail": fail, "skip": skip},
            "boot": boot, "utc": utc, "results": [
                {"id": "identity", "status": "pass", "detail": "version 0.8 build %s kernel k1" % build}]}
    body.update(extra)
    return body
def write_boot(root, ident, reports=None, journal="kernel: clean log\n", status=None):
    folder = Path(root) / "Logs" / ("boot-" + ident)
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in (reports or []):
        path = folder / name
        if isinstance(body, bytes): path.write_bytes(body)
        elif isinstance(body, str): path.write_text(body, encoding="utf-8")
        else: path.write_text(json.dumps(body), encoding="utf-8")
    if journal is not None:
        path = folder / "03-userspace-journal.log"
        if isinstance(journal, bytes): path.write_bytes(journal)
        else: path.write_text(journal, encoding="utf-8")
    if status is not None: (folder / "00-status.txt").write_text(status, encoding="utf-8")
    return folder
def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = MOD.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()
def json_report(*args):
    code, out, _ = run(*args, "--json")
    return code, json.loads(out)
def boot_by_id(model, ident): return next(b for b in model["boots"] if b["boot_id"] == ident)
def goal_by_name(model, name): return next(g for g in model["goals"] if g["goal"] == name)
class EnduranceReportTests(unittest.TestCase):
    def test_listing_fields_and_clean_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            journal = ("Jan 1 host kernel: Kernel command line: BOOT_IMAGE=x panic=0\n"
                       "Jan 1 host kernel: [drm] Registered 1 planes with drm panic\n"
                       "Jan 1 host init: Command 'write /proc/sys/kernel/hung_task_panic 0' failed\n")
            body = report("boot-a", passed=5, skip=2, results=[{
                "id": "identity", "status": "pass",
                "detail": "version 0.8 build test-build kernel test-kernel-1 machine test-board"}])
            write_boot(root, "boot-a", [("fz-04-boot1-1.json", body)], journal=journal,
                       status="kernel:\nLinux (none) test-kernel-1 #1 test build\n")
            code, model = json_report(root)
            self.assertEqual(code, 0)
            boot = boot_by_id(model, "boot-a")
            self.assertEqual(boot["kernel"], "test-kernel-1")
            self.assertEqual(boot["build"], "test-build")
            self.assertEqual(boot["reports"], ["fz-04-boot1-1.json"])
            self.assertEqual(boot["counts"], {"pass": 5, "fail": 0, "skip": 2})
            self.assertEqual(boot["fault_lines"], [])
            self.assertTrue(boot["clean"])
            self.assertEqual(boot["status"], "clean")
    def test_clean_status_and_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            write_boot(root, "failed", [("fz-04-boot1-1.json", report(fail=1))])
            write_boot(root, "faulted", [("fz-04-boot1-1.json", report())],
                       journal="Jan 1 host kernel: BUG: unable to handle kernel data\n")
            write_boot(root, "no-journal", [("fz-04-boot1-1.json", report())], journal=None)
            write_boot(root, "no-report", [], journal="kernel: clean log\n")
            write_boot(root, "no-count", [("fz-04-boot1-1.json", {"tool": "fz-04-boot1"})])
            code, model = json_report(root)
            self.assertEqual(code, 0)
            failed = boot_by_id(model, "failed")
            self.assertFalse(failed["clean"])
            self.assertEqual(failed["status"], "not clean")
            self.assertIn("failure", failed["reason"])
            faulted = boot_by_id(model, "faulted")
            self.assertFalse(faulted["clean"])
            self.assertEqual(faulted["status"], "not clean")
            self.assertEqual(len(faulted["fault_lines"]), 1)
            self.assertIn("fault line", faulted["reason"])
            for ident, reason in (("no-journal", "no journal"), ("no-report", "no report"),
                                  ("no-count", "failure count")):
                boot = boot_by_id(model, ident)
                self.assertFalse(boot["clean"])
                self.assertEqual(boot["status"], "unknown")
                self.assertIn(reason, boot["reason"])
    def test_fault_terms_broken_json_and_non_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            journal = (b"kernel: Oops: bad\nkernel: BUG: bad\nkernel: Internal error\n"
                       b"kernel: hung task\nkernel: Kernel panic\nkernel: Oops \xff\n")
            write_boot(root, "faults", [("fz-04-boot1-1.json", report())], journal=journal)
            write_boot(root, "broken", [("fz-04-boot1-1.json", b'{"tool": "\xff')])
            code, model = json_report(root)
            self.assertEqual(code, 0)
            faults = boot_by_id(model, "faults")
            self.assertEqual(len(faults["fault_lines"]), 6)
            self.assertEqual(faults["status"], "not clean")
            broken = boot_by_id(model, "broken")
            self.assertFalse(broken["clean"])
            self.assertEqual(broken["status"], "unknown")
            self.assertIn("broken JSON", broken["reason"])
    def test_same_boot_id_once_across_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "first", Path(tmp) / "second"
            body = report("dup", passed=3, skip=1)
            write_boot(first, "dup-1", [("fz-04-boot1-1.json", body)])
            write_boot(second, "dup-1", [("fz-04-boot1-1.json", body)])
            code, model = json_report(first, second)
            self.assertEqual(code, 0)
            self.assertEqual(len(model["boots"]), 1)
            self.assertEqual(model["boots"][0]["counts"], {"pass": 3, "fail": 0, "skip": 1})
            goal = goal_by_name(model, "10 clean starts in a row")
            self.assertEqual(goal["count"], 1)
            self.assertEqual(goal["proof"], ["dup-1"])
    def test_sleep_and_update_goals_are_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            write_boot(root, "one", [("fz-04-boot1-1.json", report())])
            code, model = json_report(root)
            self.assertEqual(code, 0)
            for name in ("20 sleep cycles", "two kernel updates", "one undone update"):
                goal = goal_by_name(model, name)
                self.assertEqual(goal["status"], "unknown")
                self.assertEqual(goal["count"], 0)
                self.assertEqual(goal["proof"], [])
                self.assertIn(goal["reason"], ("no evidence format yet", "no update history in the files"))
            code, text, _ = run(root)
            self.assertEqual(code, 0)
            self.assertEqual((text.count("unknown: no evidence format yet"), text.count("unknown: no update history")), (1, 2))
    def goals_for(self, *items, extra=""):
        """items: (action, result, boot, running slot, target slot, kernel)"""
        with tempfile.TemporaryDirectory() as tmp:
            keys = ("action", "result", "boot_id", "running_slot", "target_slot", "running_kernel")
            text = "".join(json.dumps(dict(zip(keys, item), format=1, utc="20260101T0000%02dZ" % n)) + "\n" for n, item in enumerate(items))
            folders = [Path(tmp) / "one", Path(tmp) / "two"]
            for folder in folders:      # the same lines in two folders count once
                (folder / "Logs").mkdir(parents=True)
                (folder / "Logs" / "update-history.jsonl").write_text(text + extra, encoding="utf-8")
            model = json_report(*folders)[1]
            return [(goal_by_name(model, n)["status"], goal_by_name(model, n)["count"]) for n in ("two kernel updates", "one undone update")], model
    def test_two_kernel_updates_and_an_undone_one(self):
        first = [("apply", "ok", "1", "a", "b", "k1"), ("mark-good", "ok", "2", "b", "b", "k2")]
        second = [("apply", "ok", "2", "b", "a", "k2"), ("mark-good", "ok", "3", "a", "a", "k3")]
        undo = [("rollback", "ok", "3", "a", "b", "k3"), ("mark-good", "ok", "4", "b", "b", "k2")]
        self.assertEqual([("not met", 1), ("not met", 0)], self.goals_for(*first)[0])
        self.assertEqual([("met", 2), ("met", 1)], self.goals_for(*first, *second, *undo)[0])
    def test_update_steps_that_prove_nothing(self):
        apply = ("apply", "ok", "1", "a", "b", "k1")
        for rest in ([], [("mark-good", "ok", "1", "b", "b", "k2")], [("mark-good", "failed", "2", "b", "b", "k2")],
                     [("mark-good", "ok", "2", "b", "b", "k1")], [("rollback", "ok", "2", "b", "a", "k2")]):
            self.assertEqual([("not met", 0), ("not met", 0)], self.goals_for(apply, *rest)[0], rest)
        only_rollback = [("rollback", "ok", "1", "a", "b", "k1"), ("mark-good", "ok", "2", "b", "b", "k2")]
        self.assertEqual([("not met", 0), ("not met", 0)], self.goals_for(*only_rollback)[0])
    def test_new_copy_did_not_come_up_and_broken_lines(self):
        got, model = self.goals_for(("apply", "ok", "1", "a", "b", "k1"), ("mark-good", "ok", "2", "a", "a", "k1"), extra="{broken\n[]\n")
        self.assertEqual([("not met", 0), ("met", 1)], got)
        self.assertEqual(2, model["broken_history_lines"])
    def test_load_goal_uses_recorded_report_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good"
            body = report("load-ok", tool="fz-05-load", passed=8,
                          load={"minutes": 45.0, "max_c": 84.9, "stopped": "completed"})
            write_boot(good, "load-ok", [("fz-05-load-1.json", body)])
            code, model = json_report(good)
            self.assertEqual(code, 0)
            goal = goal_by_name(model, "one 45-minute load run below 85 C")
            self.assertEqual((goal["status"], goal["count"], goal["proof"]), ("met", 1, ["load-ok"]))
            hot = Path(tmp) / "hot"
            hot_body = report("load-hot", tool="fz-05-load", passed=8,
                              load={"minutes": 45.0, "max_c": 90.7, "stopped": "completed"})
            short_body = report("load-short", tool="fz-05-load", passed=1,
                                load={"minutes": 30.0, "max_c": 70.0, "stopped": "completed"})
            write_boot(hot, "load-hot", [("fz-05-load-1.json", hot_body)])
            write_boot(hot, "load-short", [("fz-05-load-1.json", short_body)])
            code, model = json_report(hot)
            self.assertEqual(code, 0)
            goal = goal_by_name(model, "one 45-minute load run below 85 C")
            self.assertEqual((goal["status"], goal["count"], goal["proof"]), ("not met", 0, []))
            self.assertIn("90.7 C", goal["reason"])
    def test_clean_row_is_ordered_and_broken_by_not_clean_or_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ordered"
            times = ["20260101T0000%02dZ" % i for i in range(7)]
            for ident, index, journal in (("c5", 6, "ok"), ("c3", 3, "ok"), ("c1", 0, "ok"),
                                          ("c4", 4, "ok"), ("c2", 1, "ok")):
                write_boot(root, ident, [("fz-04-boot1-1.json", report(utc=times[index]))], journal=journal)
            write_boot(root, "bad", [("fz-04-boot1-1.json", report(utc=times[2], fail=1))])
            write_boot(root, "unknown", [("fz-04-boot1-1.json", report(utc=times[5]))], journal=None)
            code, model = json_report(root)
            self.assertEqual(code, 0)
            goal = goal_by_name(model, "10 clean starts in a row")
            self.assertEqual((goal["status"], goal["count"], goal["proof"]), ("not met", 2, ["c1", "c2"]))
            ten = Path(tmp) / "ten"
            for index in range(10):
                utc = "20260101T0000%02dZ" % index
                write_boot(ten, "s%d" % index, [("fz-04-boot1-1.json", report(utc=utc))])
            code, model = json_report(ten)
            self.assertEqual(code, 0)
            goal = goal_by_name(model, "10 clean starts in a row")
            self.assertEqual(goal["status"], "met")
            mixed = Path(tmp) / "mixed"
            for index in range(10):
                write_boot(mixed, "m%d" % index, [("fz-04-boot1-1.json", report(
                    utc="20260101T0000%02dZ" % index, build="one" if index < 6 else "two"))])
            row = goal_by_name(json_report(mixed)[1], "10 clean starts in a row")
            self.assertEqual((row["status"], row["count"]), ("not met", 6))
            self.assertEqual(goal["count"], 10)
            self.assertEqual(goal["proof"], ["s%d" % i for i in range(10)])
    def test_exit_codes_and_no_files_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            write_boot(root, "one", [("fz-04-boot1-1.json", report())])
            before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
            code, text, _ = run(root)
            self.assertEqual(code, 0)
            self.assertIn("Boot one", text)
            code, model = json_report(root)
            self.assertEqual((code, len(model["boots"])), (0, 1))
            after = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
            self.assertEqual(before, after)
            code, _, err = run(Path(tmp) / "missing")
            self.assertEqual(code, 2)
            self.assertIn("not a folder", err)
            afile = Path(tmp) / "plain.txt"
            afile.write_text("x", encoding="utf-8")
            code, _, _ = run(afile)
            self.assertEqual(code, 2)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                MOD.main([])
            self.assertEqual(caught.exception.code, 2)
if __name__ == "__main__": unittest.main()
