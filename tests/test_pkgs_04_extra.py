#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 0.4 extra package list: small, documented, and usable as PKGS for build-root.sh."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder" / "public-image"
LIST = PUBLIC / "pkgs-0.4-extra.txt"
BUILD = PUBLIC / "build-root.sh"
EXPECTED = ["bluez", "bluez-utils", "pdfarranger", "poppler-qt6", "usbutils", "xournalpp"]
NAME = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")


def parse(text):
    """The PKGS value the documented `sed 's/#.*//' ... | xargs` recipe produces."""
    return " ".join(line.split("#", 1)[0].strip() for line in text.splitlines()
                    if line.split("#", 1)[0].strip())


class ExtraPackages(unittest.TestCase):
    def test_file_lists_the_packages_with_a_reason_each(self):
        text = LIST.read_text(encoding="utf-8")
        packages, reasons = [], []
        for number, line in enumerate(text.splitlines(), 1):
            content, sep, reason = line.partition("#")
            content = content.strip()
            if not content:
                continue
            self.assertRegex(content, NAME, "line %d is not one package name" % number)
            self.assertTrue(sep and reason.strip(), "line %d has no reason" % number)
            packages.append(content)
            reasons.append(reason.strip())
        self.assertEqual(sorted(packages), EXPECTED)
        self.assertEqual(len(packages), len(set(packages)))
        self.assertEqual(len(reasons), len(packages))

    def test_documented_recipe_yields_the_pkgs_value(self):
        self.assertEqual(parse(LIST.read_text(encoding="utf-8")), " ".join(EXPECTED))

    def test_build_root_points_at_this_list_without_changing_its_defaults(self):
        script = BUILD.read_text(encoding="utf-8")
        self.assertIn("pkgs-0.4-extra.txt", script)
        self.assertIn('PKGS="${PKGS:-}"', script)

    def test_the_file_uses_lf_endings(self):
        self.assertNotIn(b"\r", LIST.read_bytes())


if __name__ == "__main__":
    unittest.main()
