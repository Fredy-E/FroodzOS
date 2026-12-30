#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The 0.4 candidate recipe: refuses to start without its identity, pins its inputs, and uses only known stages."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder" / "public-image"
RECIPE = PUBLIC / "build-candidate.sh"
BASH = shutil.which("bash")
STAGES = ["check", "root", "uki", "menu", "image", "contents", "qemu", "compare"]


class CandidateRecipe(unittest.TestCase):
    def setUp(self):
        self.text = RECIPE.read_text(encoding="utf-8")

    def test_lf_only_and_shebang(self):
        data = RECIPE.read_bytes()
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.startswith(b"#!/bin/bash\n"))

    def test_every_input_is_pinned_by_a_sha256(self):
        for name in ("LOWER_SHA", "UKI_MAIN_SHA", "UKI_TP_SHA", "KERNEL_SHA"):
            match = re.search(r"^%s=([0-9a-f]{64})$" % name, self.text, re.M)
            self.assertIsNotNone(match, name)
        self.assertIn("KERNEL_UNAME_V='#4 SMP PREEMPT_DYNAMIC", self.text)

    def test_stage_list_matches_the_dispatcher(self):
        for stage in STAGES:
            self.assertIn("stage_%s()" % stage, self.text)
        self.assertIn("check|root|uki|menu|image|contents|qemu|compare)", self.text)

    def test_root_uses_add_only_and_the_pin_file(self):
        self.assertIn("FZ_ADD_ONLY=1", self.text)
        self.assertIn("FZ_KERNEL_BACKSTOP_FILE=", self.text)
        self.assertIn("pkgs-0.4-extra.txt", self.text)
        self.assertNotIn("FZ_SKIP_PACMAN", self.text.replace("FZ_SKIP_PACMAN is not", ""))

    def test_pin_file_keys_match_the_device_check(self):
        for key in ("uname_version=", "thermal_emergency_poweroff_delay_ms=10000"):
            self.assertIn(key, self.text)

    def test_never_overwrites(self):
        self.assertGreaterEqual(self.text.count("exists"), 4)

    @unittest.skipIf(BASH is None, "bash is not available")
    def test_syntax(self):
        result = subprocess.run([BASH, "-n", str(RECIPE)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipIf(BASH is None, "bash is not available")
    def test_refuses_without_commit_and_name(self):
        result = subprocess.run([BASH, str(RECIPE), "check"], capture_output=True, text=True,
                                env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("CAND_COMMIT is not set", result.stderr)

    @unittest.skipIf(BASH is None, "bash is not available")
    def test_refuses_a_bad_commit_and_an_unknown_stage(self):
        env = {"PATH": "/usr/bin:/bin", "CAND_NAME": "t", "CAND_BUILD_ID": "x"}
        bad = subprocess.run([BASH, str(RECIPE), "check"], capture_output=True, text=True,
                             env=dict(env, CAND_COMMIT="XYZ"))
        self.assertEqual(bad.returncode, 2)
        self.assertIn("40 lowercase hex", bad.stderr)
        unknown = subprocess.run([BASH, str(RECIPE), "frobnicate"], capture_output=True, text=True,
                                 env=dict(env, CAND_COMMIT="0" * 40))
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("unknown stage", unknown.stderr)
        # every name is checked before the first stage runs, and before any other program is needed
        late = subprocess.run([BASH, str(RECIPE), "check", "frobnicate"], capture_output=True, text=True,
                              env=dict(env, CAND_COMMIT="0" * 40))
        self.assertIn("unknown stage: frobnicate", late.stderr)
        self.assertNotIn("== stage", late.stdout)


if __name__ == "__main__":
    unittest.main()
