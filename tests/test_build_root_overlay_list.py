#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The image build copies a fixed list of overlay files: every listed name must exist, or the build stops late."""
import unittest
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "builder" / "public-image"


class OverlayList(unittest.TestCase):
    def test_every_listed_overlay_file_exists(self):
        script = (PUBLIC / "build-root.sh").read_text(encoding="utf-8")
        lines = [l for l in script.split("\n") if l.startswith("for f in etc/")]
        self.assertTrue(lines, "overlay list not found")
        for line in lines:
            listed = line[len("for f in "):].split("; do")[0].split()
            missing = [f for f in listed if not (PUBLIC / "rootfs-overlay" / f).is_file()]
            self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
