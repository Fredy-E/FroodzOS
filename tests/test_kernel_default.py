#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The kernel-default change: the written map and the menu contract told to users."""
import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder" / "public-image"
DOC = ROOT / "docs" / "KERNEL-DEFAULT.md"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.modules[name] = module
    loader.exec_module(module)
    return module


MENU = load("fz_menu_default", PUBLIC / "make-menu-release.py")


class KernelDefaultDoc(unittest.TestCase):
    def test_doc_is_short_ascii_and_names_both_kernels_and_all_boot_images(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        raw.decode("ascii")
        text = raw.decode("ascii")
        self.assertLessEqual(len(text.splitlines()), 80)
        for needle in ("7.3.10", "7.3-rc3", "froodzos-next.efi", "froodzos-maverick-dspN2.efi",
                       "froodzos-maverick-tp.efi", "fz_selftest_prev", "regulator_ignore_unused",
                       "No command-line setting is lost", "Internal-disk read-only", "fallback touchpad"):
            self.assertIn(needle, text)

    def test_doc_lists_every_menu_entry_now_and_after(self):
        text = DOC.read_text(encoding="ascii")
        for title in ("FroodzOS - with sound setup", "keep files, with sound", "recovery - text console",
                      "0.4 self-test", "Windows (internal disk)", "Firmware boot menu"):
            self.assertIn(title, text)


class MenuContract(unittest.TestCase):
    def test_default_menu_has_both_kernels_and_one_default_entry(self):
        text = MENU.menu("0.5.0-alpha.1", "7.3.10")
        self.assertEqual(text.count("set default=0"), 1)
        self.assertEqual(text.count("froodzos-next.efi"), 5)
        self.assertEqual(text.count("froodzos-maverick-dspN2.efi"), 2)
        self.assertEqual(text.count("froodzos-maverick-tp.efi"), 1)
        self.assertEqual(text.count("--id fz_selftest_prev {"), 1)
        self.assertEqual(text.count("--id fz_selftest {"), 1)
        self.assertEqual(text.count("--id fz_windows"), 1)
        self.assertEqual(text.count("--id fz_recovery"), 1)
        self.assertIn("fz_test_autorun=1", text)
        self.assertIn("fz_recovery_autorun=1", text)

    def test_every_old_safety_token_survives_in_the_new_default_entries(self):
        old = MENU.menu("0.5.0-alpha.1")
        new = MENU.menu("0.5.0-alpha.1", "7.3.10")
        old_lines = [line for line in old.split("\n") if line.strip().startswith("linux ")]
        new_lines = [line for line in new.split("\n") if line.strip().startswith("linux ")]
        for index in range(6):
            if index == 3:
                self.assertEqual(old_lines[index], new_lines[index])
                continue
            old_words = old_lines[index].split()[2:]
            new_words = new_lines[index].split()[2:]
            for word in old_words:
                if word.startswith("module_blacklist="):
                    for item in word.split("=", 1)[1].split(","):
                        self.assertIn(item, ",".join(w.split("=", 1)[1] for w in new_words if w.startswith("module_blacklist=")))
                else:
                    self.assertIn(word, new_words)
            self.assertIn("regulator_ignore_unused", new_words)

    def test_previous_kernel_entries_sit_where_the_test_entries_were(self):
        old_like = MENU.menu("0.5.0-alpha.1", "7.3.10")
        lines = [line for line in old_like.split("\n") if line.startswith("menuentry ")]
        self.assertEqual("Windows (internal disk)", lines[8].split("'")[1])
        self.assertEqual("Firmware boot menu", lines[9].split("'")[1])
        self.assertIn("previous kernel", lines[6])
        self.assertIn("--id fz_selftest_prev", lines[7])


if __name__ == "__main__":
    unittest.main()
