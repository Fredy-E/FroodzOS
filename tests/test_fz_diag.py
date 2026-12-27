#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the shared fz_diag result, verdict and report-destination helpers."""
import importlib.machinery
import importlib.util
import json
import os
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DIAG = ROOT / "builder/public-image/rootfs-overlay/usr/local/lib/fz-diag/fz_diag.py"
LOADER = importlib.machinery.SourceFileLoader("fz_diag_tests", str(DIAG))
SPEC = importlib.util.spec_from_loader("fz_diag_tests", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_diag_tests"] = MOD
LOADER.exec_module(MOD)


class ResultLookup(unittest.TestCase):
    def test_result_status_can_require_the_source(self):
        results = [
            {"id": "thermal", "status": "pass", "source": "fz-accept-stage1"},
            {"id": "thermal", "status": "fail", "source": "fz-powercheck"},
        ]
        self.assertEqual(MOD.result_status(results, "thermal"), "pass")
        self.assertEqual(MOD.result_status(results, "thermal", source="fz-powercheck"), "fail")
        self.assertIsNone(MOD.result_status(results, "thermal", source="missing"))


class Verdict(unittest.TestCase):
    def test_a_skipped_required_human_check_is_incomplete(self):
        results = [{"id": "human-video", "status": MOD.SKIP, "required": True}]
        value, counts = MOD.verdict(results)
        self.assertEqual(value, "INCOMPLETE")
        self.assertEqual(counts[MOD.INCOMPLETE], 1)

    def test_answered_required_checks_can_pass(self):
        results = [{"id": "human-video", "status": MOD.PASS, "required": True}]
        self.assertEqual(MOD.verdict(results)[0], "PASS")

    def test_a_failure_still_wins_over_incomplete(self):
        results = [{"id": "human-video", "status": MOD.SKIP, "required": True},
                   {"id": "disk", "status": MOD.FAIL}]
        self.assertEqual(MOD.verdict(results)[0], "FAIL")

    def test_ask_yes_no_marks_skips_as_required(self):
        results = []
        item = MOD.ask_yes_no(results, "human-x", "X", "Question?", prompts=False)
        self.assertTrue(item["required"])
        self.assertEqual(item["status"], MOD.SKIP)
        self.assertEqual(MOD.verdict(results)[0], "INCOMPLETE")


class StickWritable(unittest.TestCase):
    """The boot leaves the stick read-only without the logger's marker file (c6, 2026-12-26: the test never started)."""

    def check(self, mounted, states, answer=(0, "")):
        states, calls = iter(states), []
        with mock.patch.object(MOD.os.path, "ismount", lambda p: mounted), \
                mock.patch.object(MOD, "stick_read_only", lambda: next(states)), \
                mock.patch.object(MOD, "run", lambda argv, timeout=30: calls.append(argv) or answer):
            return MOD.ensure_stick_writable(), calls

    def test_a_writable_stick_is_left_alone(self):
        self.assertEqual(self.check(True, [False]), ((True, ""), []))

    def test_a_read_only_stick_is_remounted_and_only_that_mount(self):
        got, calls = self.check(True, [True, False])
        self.assertEqual((got, calls), ((True, ""), [["mount", "-o", "remount,rw", MOD.BOOTMNT]]))

    def test_a_refused_or_ineffective_remount_is_an_error_with_the_reason(self):
        (ok, why), _ = self.check(True, [True], answer=(32, "write-protected"))
        self.assertFalse(ok)
        self.assertIn("write-protected", why)
        self.assertFalse(self.check(True, [True, True])[0][0])

    def test_nothing_is_mounted_by_it(self):
        got, calls = self.check(False, [])
        self.assertEqual((got[0], calls), (False, []))


class DesktopThermalStop(unittest.TestCase):
    """The desktop's 80 C stop (kestrel-graphics.service) must be detectable, and fail open."""

    def run_probe(self, stdout="", error=None, env=None):
        environ = {key: value for key, value in os.environ.items() if key != "FZ_DIAG_DESKTOP_STOP"}
        environ.update(env or {})
        with mock.patch.dict(os.environ, environ, clear=True), \
                mock.patch.object(MOD.subprocess, "run", side_effect=error,
                                  return_value=mock.Mock(stdout=stdout)) as run:
            answer = MOD.desktop_thermal_stop_active()
        self.last_run = run
        return answer

    def test_an_active_unit_means_the_stop_is_watching_the_session(self):
        self.assertTrue(self.run_probe("active\n"))

    def test_a_starting_unit_counts_because_the_session_is_about_to_exist(self):
        self.assertTrue(self.run_probe("activating\n"))

    def test_an_inactive_or_unknown_unit_does_not(self):
        for text in ("inactive\n", "failed\n", "unknown\n", ""):
            self.assertFalse(self.run_probe(text), text)

    def test_a_missing_systemctl_is_treated_as_no_stop(self):
        self.assertFalse(self.run_probe(error=FileNotFoundError("systemctl")))

    def test_the_probe_asks_about_the_graphics_unit_by_name(self):
        self.run_probe("inactive\n")
        self.assertEqual(self.last_run.call_args[0][0], ["systemctl", "is-active", "kestrel-graphics.service"])

    def test_the_environment_can_force_either_answer_without_calling_systemctl(self):
        self.assertTrue(self.run_probe("inactive\n", env={"FZ_DIAG_DESKTOP_STOP": "1"}))
        self.last_run.assert_not_called()
        self.assertFalse(self.run_probe("active\n", env={"FZ_DIAG_DESKTOP_STOP": "0"}))
        self.last_run.assert_not_called()

    def test_the_explanation_names_the_stop_and_the_limit(self):
        self.assertIn("80 C", MOD.DESKTOP_STOP_TEXT)
        self.assertIn("kestrel-graphics.service", MOD.DESKTOP_STOP_TEXT)


class PartialReports(unittest.TestCase):
    def test_the_same_stamp_replaces_the_earlier_report_in_place(self):
        with tempfile.TemporaryDirectory(prefix="fz-diag-partial-") as out:
            partial = [{"id": "a", "title": "a", "status": MOD.PASS, "detail": ""},
                       {"id": "load-pending", "title": "p", "status": MOD.SKIP, "detail": "", "required": True}]
            final = [{"id": "a", "title": "a", "status": MOD.PASS, "detail": ""}]
            first = MOD.write_reports("fz-test", partial, [out], stamp="20261206T140000Z")
            second = MOD.write_reports("fz-test", final, [out], stamp="20261206T140000Z")
            self.assertEqual((first, second), ([out], [out]))
            names = sorted(os.listdir(out))
            self.assertEqual(names, ["fz-test-20261206T140000Z.json", "fz-test-20261206T140000Z.txt"])
            with open(os.path.join(out, names[0]), encoding="utf-8") as fh:
                body = json.load(fh)
            self.assertEqual(body["verdict"], "PASS")
            self.assertEqual([r["id"] for r in body["results"]], ["a"])
            self.assertEqual(body["utc"], "20261206T140000Z")


class ReportDirs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-diag-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bootmnt = self.base / "bootmnt"
        self.bootmnt.mkdir()
        self.persist = self.base / "persist"
        self.persist.mkdir()
        for name, value in (("BOOTMNT", str(self.bootmnt)), ("PERSIST", str(self.persist))):
            patch = mock.patch.object(MOD, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_override_is_the_only_destination(self):
        self.assertEqual(MOD.report_dirs(str(self.base / "out")), [str(self.base / "out")])

    def test_a_leftover_persist_directory_is_not_a_mount(self):
        with mock.patch.object(MOD.os.path, "ismount", return_value=False):
            self.assertEqual(MOD.report_dirs(), [])

    def test_a_leftover_boot_mount_directory_takes_no_report(self):
        with mock.patch.object(MOD.os.path, "ismount", return_value=False):
            self.assertEqual(MOD.report_dirs(create=True), [])

    def test_a_real_persist_mount_is_a_destination(self):
        with mock.patch.object(MOD.os.path, "ismount", side_effect=lambda path: path == str(self.persist)):
            self.assertEqual(MOD.report_dirs(), [os.path.join(self.persist, "accept", "reports")])

    @unittest.skipIf(sys.platform == "win32", "needs POSIX signals")
    def test_a_slow_child_can_still_write_its_report_when_it_is_stopped(self):
        child = self.base / "child.py"
        child.write_text(
            "import json, os, signal, sys, time\n"
            "def stop(*a):\n"
            "    open(os.path.join(sys.argv[2], 'r.json'), 'w').write(json.dumps({'results': [{'id': 'partial', 'status': 'fail'}]}))\n"
            "    sys.exit(0)\n"
            "signal.signal(signal.SIGTERM, stop)\n"
            "time.sleep(60)\n", encoding="utf-8")
        results = []
        MOD.run_and_collect(sys.executable, [str(child)], str(self.base / "report"), 1, results, "child")
        self.assertIn("partial", [item["id"] for item in results])

    @unittest.skipIf(sys.platform == "win32", "needs POSIX signals")
    def test_an_interrupted_run_merges_the_childs_stop_report_once(self):
        child = self.base / "child.py"
        child.write_text(
            "import json, os, signal, sys, time\n"
                        "open(os.path.join(sys.argv[2], 'r.json'), 'w').write(json.dumps({'results': [{'id': 'partial', 'status': 'fail'}]}))\n"
            "os.kill(os.getppid(), signal.SIGUSR1)\n"
            "time.sleep(1)\n", encoding="utf-8")

        def interrupt(signum, frame):
            raise KeyboardInterrupt

        self.addCleanup(signal.signal, signal.SIGUSR1, signal.signal(signal.SIGUSR1, interrupt))
        results = []
        with self.assertRaises(KeyboardInterrupt):
            MOD.run_and_collect(sys.executable, [str(child)], str(self.base / "report"), 60, results, "child")
        self.assertEqual([item["id"] for item in results], ["partial"])


    @unittest.skipIf(sys.platform == "win32", "needs POSIX signals")
    def test_a_second_stop_signal_does_not_cut_off_the_childs_report(self):
        child = self.base / "child.py"
        child.write_text(
            "import json, os, signal, sys, time\n"
            "def stop(*a):\n"
            "    time.sleep(0.5)\n"  # two signals that are pending together would count as one
            "    os.kill(os.getppid(), signal.SIGTERM)\n"
            "    time.sleep(0.5)\n"
            "    open(os.path.join(sys.argv[2], 'r.json'), 'w').write(json.dumps({'results': [{'id': 'load', 'status': 'fail'}]}))\n"
            "    sys.exit(0)\n"
            "signal.signal(signal.SIGTERM, stop)\n"
            "os.kill(os.getppid(), signal.SIGTERM)\n"
            "os.kill(os.getpid(), signal.SIGTERM)\n"
            "time.sleep(60)\n", encoding="utf-8")
        for name in ("SIGTERM", "SIGHUP"):
            self.addCleanup(signal.signal, getattr(signal, name), signal.getsignal(getattr(signal, name)))
        MOD.catch_stop_signals()
        results = []
        with MOD.report_even_if_stopped(results, "test", "Test"):
            MOD.run_and_collect(sys.executable, [str(child)], str(self.base / "report"), 60, results, "child")
        self.assertEqual([item["id"] for item in results], ["load", "interrupt"])

    def test_a_live_child_keeps_its_progress_out_of_the_captured_output(self):
        with mock.patch.object(MOD.subprocess, "Popen", side_effect=OSError("stop here")) as popen:
            MOD.run_and_collect("tool", [], str(self.base / "report"), 5, [], "child", live=True)
            MOD.run_and_collect("tool", [], str(self.base / "report"), 5, [], "child")
        self.assertEqual([call.kwargs["stderr"] for call in popen.call_args_list], [None, MOD.subprocess.STDOUT])


if __name__ == "__main__":
    unittest.main()
