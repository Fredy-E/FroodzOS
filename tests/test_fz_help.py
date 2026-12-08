#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-help: the offline command list, its data-loss warnings and its build install."""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder" / "public-image" / "rootfs-overlay"
HELP = OVERLAY / "usr/local/bin/fz-help"
BUILD = ROOT / "builder" / "public-image" / "build-root.sh"
COMMAND_DIRS = ("usr/local/bin", "usr/local/sbin")
SH = shutil.which("sh")


def overlay_commands():
    names = set()
    for directory in COMMAND_DIRS:
        for path in (OVERLAY / directory).iterdir():
            if path.is_file() and path.name.startswith("fz-") and not path.name.endswith(".py"):
                names.add(path.name)
    return names


def listed_commands(text):
    return set(re.findall(r"^  (fz-[a-z0-9-]+)\s", text, re.MULTILINE))


@unittest.skipIf(sys.platform == "win32" or not SH, "needs a POSIX sh")
class Help(unittest.TestCase):
    def run_help(self, *args):
        return subprocess.run([SH, str(HELP), *args], capture_output=True, text=True, timeout=60)

    def test_plain_help_exits_zero_and_lists_every_overlay_command(self):
        result = self.run_help()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(listed_commands(result.stdout), overlay_commands())

    def test_help_flag_exits_zero(self):
        result = self.run_help("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("FroodzOS fz-* commands:", result.stdout)

    def test_every_listed_command_exists_in_the_overlay(self):
        for name in listed_commands(self.run_help().stdout):
            self.assertTrue(any((OVERLAY / directory / name).is_file() for directory in COMMAND_DIRS),
                            "%s is listed but missing from the overlay" % name)

    def test_data_loss_warnings_are_present(self):
        text = self.run_help().stdout.lower()
        for warning in ("re-writing the stick", "erases everything on it", "kept files",
                        "keep-files boot entry", "lost at power off",
                        "partial upgrades are unsupported", "pacman -sy"):
            self.assertIn(warning, text)


class BuildInstall(unittest.TestCase):
    def test_build_root_installs_help_with_mode_755(self):
        text = BUILD.read_text(encoding="utf-8")
        listed = [line for line in text.splitlines() if line.startswith("for f in etc/")]
        self.assertTrue(listed, "overlay list not found")
        self.assertIn("usr/local/bin/fz-help", listed[0])
        modes = [line for line in text.splitlines() if line.startswith("  mode=644;")]
        self.assertTrue(modes, "mode case not found")
        self.assertIn("usr/local/bin/fz-help", modes[0])


if __name__ == "__main__":
    unittest.main()
