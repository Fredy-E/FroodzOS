#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the 0.5 first-run help: the XDG autostart entry and its once-per-user helper."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder" / "public-image" / "rootfs-overlay"
HELPER = OVERLAY / "usr/local/lib/fz-first-run-help/fz-first-run-help"
ENTRY = OVERLAY / "etc/xdg/autostart/fz-first-run-help.desktop"
BUILD = ROOT / "builder" / "public-image" / "build-root.sh"
SH = shutil.which("sh")


def desktop_value(key):
    for line in ENTRY.read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1]
    return None


class Entry(unittest.TestCase):
    def test_entry_starts_the_helper_once_in_a_window(self):
        self.assertEqual(desktop_value("Type"), "Application")
        self.assertEqual(desktop_value("Exec"), "/usr/local/lib/fz-first-run-help/fz-first-run-help")
        self.assertNotEqual((desktop_value("Hidden") or "").lower(), "true")
        self.assertNotEqual((desktop_value("Terminal") or "").lower(), "true")
        self.assertTrue(desktop_value("Name"))
        self.assertTrue(desktop_value("Comment"))


class BuildInstall(unittest.TestCase):
    def test_build_root_copies_the_helper_at_755_and_the_entry_at_644(self):
        lines = BUILD.read_text(encoding="utf-8").splitlines()
        listed = [line for line in lines if line.startswith("for f in etc/")]
        self.assertTrue(listed, "overlay list not found")
        self.assertIn("usr/local/lib/fz-first-run-help/fz-first-run-help", listed[0])
        self.assertIn("etc/xdg/autostart/fz-first-run-help.desktop", listed[0])
        modes = [line for line in lines if line.startswith("  mode=644;")]
        self.assertTrue(modes, "mode case not found")
        self.assertIn("usr/local/lib/fz-first-run-help/fz-first-run-help", modes[0])
        self.assertNotIn("etc/xdg/autostart/fz-first-run-help.desktop", modes[0])


@unittest.skipIf(sys.platform == "win32" or not SH, "needs a POSIX sh")
class Run(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-first-run-help-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.calls = self.root / "calls"
        self.bindir = self.root / "bin"
        self.bindir.mkdir()
        konsole = self.bindir / "konsole"
        konsole.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$FZ_CALLS"\n', encoding="utf-8")
        konsole.chmod(konsole.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def run_helper(self, path=None, state_home=None):
        env = {"HOME": str(self.home), "PATH": (path or str(self.bindir)) + os.pathsep + "/usr/bin:/bin",
               "FZ_CALLS": str(self.calls)}
        if state_home is not None:
            env["XDG_STATE_HOME"] = str(state_home)
        return subprocess.run([SH, str(HELPER)], env=env, capture_output=True, text=True, timeout=60)

    def marker(self, state_home=None):
        return (state_home or self.home / ".local/state") / "froodzos/first-run-help"

    def test_two_runs_open_one_window_with_the_real_help_and_keep_the_warnings_on_screen(self):
        first = self.run_helper()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(self.marker().is_file())
        second = self.run_helper()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.calls.read_text().splitlines(),
                         ["--hold", "-e", "/usr/local/bin/fz-help"])

    def test_xdg_state_home_is_used_instead_of_the_home_state_directory(self):
        state = self.root / "state"
        result = self.run_helper(state_home=state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.marker(state).is_file())
        self.assertFalse(self.marker().exists())

    def test_no_konsole_leaves_the_first_run_unused(self):
        empty = self.root / "empty"
        empty.mkdir()
        result = self.run_helper(path=str(empty))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.marker().exists())
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
