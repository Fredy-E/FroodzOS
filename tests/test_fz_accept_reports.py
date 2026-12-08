#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Where fz-accept puts its reports: --report-dir on a crash, and never the boot folder of an unmounted stick."""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin/fz-accept"
LOADER = importlib.machinery.SourceFileLoader("fz_accept_reports", str(TOOL))
SPEC = importlib.util.spec_from_loader("fz_accept_reports", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_accept_reports"] = MOD
LOADER.exec_module(MOD)


class Reports(unittest.TestCase):
    def test_a_crash_writes_to_the_given_report_dir_and_exits_non_zero(self):
        import contextlib
        import io
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        self.addCleanup(setattr, MOD, "REPORT_DIR", "")
        seen = {}

        def fake_write_reports(stage, dirs, started):
            seen["stage"], seen["dirs"] = stage, dirs
            return "FAIL", {"fail": 1}, []

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(MOD.os, "geteuid", return_value=1000, create=True), \
                mock.patch.object(MOD, "load_state", side_effect=RuntimeError("boom")), \
                mock.patch.object(MOD, "write_reports", fake_write_reports), \
                mock.patch.object(MOD.sys, "argv", ["fz-accept", "--report-dir", d]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = MOD.run()
        self.assertEqual(rc, 1)
        self.assertEqual(seen["stage"], 0)
        self.assertEqual(seen["dirs"], [d])
        self.assertEqual([r["id"] for r in MOD.RESULTS if r["id"] == "crash"], ["crash"])
        self.assertEqual(MOD.verdict(MOD.RESULTS)[0], "FAIL")

    def test_report_dirs_never_picks_the_boot_folder_when_the_stick_is_not_mounted(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            bootmnt = os.path.join(d, "bootmnt")
            os.makedirs(os.path.join(bootmnt, "Logs", "boot-abcdef12"))
            persist = os.path.join(d, "persist")
            with mock.patch.object(MOD, "BOOTMNT", bootmnt), \
                    mock.patch.object(MOD, "PERSIST", persist), \
                    mock.patch.object(MOD, "boot_id", return_value="abcdef12-3456"), \
                    mock.patch.object(MOD.os.path, "ismount", return_value=False):
                self.assertEqual(MOD.report_dirs(""), [os.path.join(persist, "accept", "reports")])

    def test_report_dirs_uses_the_boot_folder_while_the_stick_is_mounted(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            bootmnt = os.path.join(d, "bootmnt")
            os.makedirs(os.path.join(bootmnt, "Logs", "boot-abcdef12"))
            persist = os.path.join(d, "persist")
            with mock.patch.object(MOD, "BOOTMNT", bootmnt), \
                    mock.patch.object(MOD, "PERSIST", persist), \
                    mock.patch.object(MOD, "boot_id", return_value="abcdef12-3456"), \
                    mock.patch.object(MOD.os.path, "ismount", return_value=True):
                self.assertEqual(MOD.report_dirs(""),
                                 [os.path.join(bootmnt, "Logs", "boot-abcdef12"),
                                  os.path.join(persist, "accept", "reports")])


if __name__ == "__main__":
    unittest.main()
