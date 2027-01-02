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


def lsblk_rows(rows):
    return "\n".join('NAME="%s" PKNAME="%s" LABEL="%s" UUID=""' % row[:3] for row in rows) + "\n"


class CopyAFolder(unittest.TestCase):
    """copy A while copy B runs: same-disk lookup, transient mount, writable contexts and nested use."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-diag-copy-a-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.slot_a = self.base / "slot_a"
        self.slot_b = self.base / "slot_b"
        (self.slot_a / "boot" / "grub").mkdir(parents=True)
        (self.slot_a / "boot" / "grub" / "grubenv").write_bytes(MOD.grubenv_encode({"fz_slot": "b"}))
        (self.slot_a / "boot" / "grub" / "grub.cfg").write_text(
            "menuentry 'Windows' --id fz_windows {\n    boot\n}\n", encoding="utf-8")
        (self.slot_a / "FroodzOS-autorun").mkdir()
        (self.slot_a / "FroodzOS-autorun" / "request.json").write_text("{}", encoding="utf-8")
        (self.slot_b / "EFI" / "Linux").mkdir(parents=True)
        (self.slot_b / "froodzos" / "aarch64").mkdir(parents=True)
        self.mounts = self.base / "mounts"
        self.mounts.write_text("", encoding="utf-8")
        self.cmdline = self.base / "cmdline"
        self.cmdline.write_text("", encoding="utf-8")
        self.cmds = []
        self.syncs = 0
        self.mount_dev = ""
        for patcher in (mock.patch.object(MOD, "_COPY_A_OPEN", {"path": None, "device": None,
                                                               "write": False, "depth": 0}),
                        mock.patch.object(MOD, "_STICK_LOCK", {"path": None, "handle": None, "depth": 0}),
                        mock.patch.object(MOD, "_sync_filesystem", self.fake_sync)):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("FZ_DIAG_LSBLK", "FZ_DIAG_LSBLK_OUTPUT", "FZ_DIAG_LSBLK_OUTPUT_FILE",
                     "FZ_DIAG_BOOT_DEV", "FZ_DIAG_MOUNTS", "FZ_DIAG_CMDLINE", "FZ_UPDATE_LOCK"):
            self.addCleanup(os.environ.pop, name, None)

    def fake_sync(self):
        self.syncs += 1

    def fake_run(self, argv, timeout=30):
        self.cmds.append(list(argv))
        if argv[:3] in (["mount", "-o", "noatime,ro"], ["mount", "-o", "noatime,rw"]) and len(argv) == 5:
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

    def env(self, active="b", rows=None, cmdline="archisolabel=FROODZ_B\n", boot_dev="/dev/sdb2"):
        if rows is None:
            rows = (("/dev/sdb", "", "", ""),
                    ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
                    ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""))
        self.cmdline.write_text(cmdline, encoding="utf-8")
        os.environ["FZ_DIAG_MOUNTS"] = str(self.mounts)
        os.environ["FZ_DIAG_CMDLINE"] = str(self.cmdline)
        os.environ["FZ_DIAG_BOOT_DEV"] = boot_dev
        os.environ["FZ_DIAG_LSBLK_OUTPUT"] = lsblk_rows(rows)
        os.environ["FZ_UPDATE_LOCK"] = str(self.base / "update.lock")
        boot = self.slot_a if active == "a" else self.slot_b
        for patcher in (mock.patch.object(MOD, "BOOTMNT", str(boot)),
                        mock.patch.object(MOD, "COPY_A_DIR", str(self.slot_a)),
                        mock.patch.object(MOD, "_root_ok", lambda: True),  # the suite runs as a normal user
                        mock.patch.object(MOD, "run", self.fake_run)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def mounted_paths(self):
        return [line.split()[1] for line in self.mounts.read_text(encoding="utf-8").splitlines() if line.split()]

    def test_copy_a_one_copy_and_other_labels_return_bootmnt_with_no_command(self):
        self.env(active="a", cmdline="archisolabel=KESTREL_A64\n")
        for label in ("archisolabel=KESTREL_A64\n", "archisolabel=ANOTHER_IMAGE\n", ""):
            with self.subTest(label=label):
                self.cmdline.write_text(label, encoding="utf-8")
                with MOD.copy_a() as folder:
                    self.assertEqual(folder, str(self.slot_a))
                with MOD.copy_a(write=True) as folder:
                    self.assertEqual(folder, str(self.slot_a))
                self.assertEqual(self.cmds, [])

    def test_copy_b_mounts_read_only_for_the_context_and_unmounts_afterward(self):
        self.env(active="b")
        with MOD.copy_a() as folder:
            self.assertEqual(folder, str(self.slot_a))
            self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.slot_a)]])
            self.assertEqual(self.mounted_paths(), [str(self.slot_a)])
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.slot_a)],
                                     ["umount", str(self.slot_a)]])
        self.assertEqual(self.mounted_paths(), [])
        self.assertEqual(self.syncs, 1)

    def test_copy_b_mounts_read_write_when_asked_and_unmounts(self):
        self.env(active="b")
        with MOD.copy_a(write=True) as folder:
            self.assertEqual(folder, str(self.slot_a))
            self.assertEqual(self.cmds, [["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.slot_a)]])
            self.assertEqual(self.mounted_paths(), [str(self.slot_a)])
        self.assertEqual(self.cmds[-1], ["umount", str(self.slot_a)])
        self.assertEqual(self.mounted_paths(), [])
        self.assertEqual(self.syncs, 1)

    def test_copy_b_unmounts_and_syncs_after_an_error_in_the_context(self):
        self.env(active="b")
        with self.assertRaisesRegex(RuntimeError, "boom"):
            with MOD.copy_a(write=True):
                raise RuntimeError("boom")
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.slot_a)],
                                     ["umount", str(self.slot_a)]])
        self.assertEqual(self.mounted_paths(), [])
        self.assertEqual(self.syncs, 1)

    def test_copy_b_uses_copy_a_for_grubenv_and_grub_cfg_with_balanced_mounts(self):
        self.env(active="b")
        self.assertTrue(MOD.windows_entry_available())
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.slot_a)],
                                     ["umount", str(self.slot_a)]])
        self.assertEqual(MOD.set_next_boot_entry("fz_windows"), (True, ""))
        variables = MOD.grubenv_decode((self.slot_a / "boot" / "grub" / "grubenv").read_bytes())
        self.assertEqual(variables, {"fz_slot": "b", "next_entry": "fz_windows"})
        self.assertFalse((self.slot_b / "boot").exists())
        self.assertEqual(self.cmds[-2:], [["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.slot_a)],
                                          ["umount", str(self.slot_a)]])
        self.assertEqual(self.mounted_paths(), [])

    def test_nested_reads_and_writes_reuse_the_mount_and_do_not_remount(self):
        self.env(active="b")
        with MOD.copy_a() as outer:
            with MOD.copy_a() as inner:
                self.assertEqual((outer, inner), (str(self.slot_a), str(self.slot_a)))
            self.assertEqual(len(self.cmds), 1)
        self.assertEqual(len(self.cmds), 2)
        with MOD.copy_a(write=True) as outer:
            with MOD.copy_a() as read_inside:
                self.assertEqual(read_inside, outer)
            with MOD.copy_a(write=True) as write_inside:
                self.assertEqual(write_inside, outer)
            self.assertEqual(self.cmds[-1], ["mount", "-o", "noatime,rw", "/dev/sdb1", str(self.slot_a)])
            self.assertEqual(len(self.cmds), 3)
        self.assertEqual(self.cmds[-1], ["umount", str(self.slot_a)])
        self.assertEqual(self.cmds.count(["umount", str(self.slot_a)]), 2)
        self.assertEqual(self.mounted_paths(), [])

    def test_nested_write_inside_a_read_is_refused_without_a_remount(self):
        self.env(active="b")
        with MOD.copy_a() as outer:
            with self.assertRaises(MOD.CopyARefused) as caught:
                with MOD.copy_a(write=True):
                    pass
            self.assertIn("nested write", str(caught.exception))
            self.assertEqual(outer, str(self.slot_a))
        self.assertEqual(self.cmds, [["mount", "-o", "noatime,ro", "/dev/sdb1", str(self.slot_a)],
                                     ["umount", str(self.slot_a)]])
        self.assertEqual(self.mounted_paths(), [])

    def test_copy_a_on_another_disk_is_refused_without_mounting(self):
        rows = (("/dev/sdb", "", "", ""), ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""),
                ("/dev/sdc", "", "", ""), ("/dev/sdc1", "/dev/sdc", "KESTREL_A64", ""))
        self.env(active="b", rows=rows)
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("another disk", str(caught.exception))
        self.assertEqual(self.cmds, [])

    def test_copy_a_on_an_internal_disk_is_refused_without_mounting(self):
        rows = (("/dev/sdb", "", "", ""), ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""),
                ("/dev/nvme0n1", "", "", ""), ("/dev/nvme0n1p1", "/dev/nvme0n1", "KESTREL_A64", ""))
        self.env(active="b", rows=rows)
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("internal disk", str(caught.exception))
        self.assertEqual(self.cmds, [])
        rows = (("/dev/nvme0n1", "", "", ""),
                ("/dev/nvme0n1p1", "/dev/nvme0n1", "KESTREL_A64", ""),
                ("/dev/nvme0n1p2", "/dev/nvme0n1", "FROODZ_B", ""))
        os.environ["FZ_DIAG_LSBLK_OUTPUT"] = lsblk_rows(rows)
        os.environ["FZ_DIAG_BOOT_DEV"] = "/dev/nvme0n1p2"
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("internal disk", str(caught.exception))
        self.assertEqual(self.cmds, [])

    def test_a_missing_or_ambiguous_copy_a_is_refused_without_mounting(self):
        self.env(active="b", rows=(("/dev/sdb", "", "", ""), ("/dev/sdb2", "/dev/sdb", "FROODZ_B", "")))
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("no partition with exact label KESTREL_A64", str(caught.exception))
        rows = (("/dev/sdb", "", "", ""),
                ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
                ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""),
                ("/dev/sdb3", "/dev/sdb", "KESTREL_A64", ""))
        os.environ["FZ_DIAG_LSBLK_OUTPUT"] = lsblk_rows(rows)
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("more than one", str(caught.exception))
        self.assertEqual(self.cmds, [])

    def test_a_normal_user_is_refused_before_anything_is_mounted(self):
        self.env(active="b")
        with mock.patch.object(MOD, "_root_ok", lambda: False), self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("root-only", str(caught.exception))
        self.assertEqual(self.cmds, [])

    def test_another_mount_already_at_the_private_folder_is_refused(self):
        self.env(active="b")
        self.mounts.write_text("/dev/sdc1 %s vfat ro 0 0\n" % self.slot_a, encoding="utf-8")
        with self.assertRaises(MOD.CopyARefused) as caught:
            with MOD.copy_a():
                pass
        self.assertIn("already", str(caught.exception))
        self.assertEqual(self.cmds, [])


@unittest.skipIf(sys.platform == "win32", "needs POSIX flock")
class StickLock(unittest.TestCase):
    def test_it_is_reentrant_and_releases_after_an_error(self):
        import fcntl
        with tempfile.TemporaryDirectory(prefix="fz-diag-lock-") as tmp:
            path = os.path.join(tmp, "update.lock")
            old = os.environ.get("FZ_UPDATE_LOCK")
            os.environ["FZ_UPDATE_LOCK"] = path
            state = mock.patch.object(MOD, "_STICK_LOCK", {"path": None, "handle": None, "depth": 0})
            state.start()
            self.addCleanup(state.stop)
            try:
                with MOD.stick_lock():
                    with MOD.stick_lock():
                        self.assertEqual(MOD._STICK_LOCK["depth"], 2)
                    self.assertEqual(MOD._STICK_LOCK["depth"], 1)
                self.assertEqual(MOD._STICK_LOCK["depth"], 0)
                with self.assertRaises(RuntimeError):
                    with MOD.stick_lock():
                        raise RuntimeError("x")
                self.assertEqual(MOD._STICK_LOCK["depth"], 0)
                with open(path, "a") as held:
                    fcntl.flock(held, fcntl.LOCK_EX)
                    with self.assertRaises(MOD.StickLockError) as caught:
                        with MOD.stick_lock(timeout=0, sleep=lambda _s: None, clock=lambda: 0):
                            pass
                self.assertIn("try again later", str(caught.exception))
            finally:
                if old is None:
                    os.environ.pop("FZ_UPDATE_LOCK", None)
                else:
                    os.environ["FZ_UPDATE_LOCK"] = old


if __name__ == "__main__":
    unittest.main()
