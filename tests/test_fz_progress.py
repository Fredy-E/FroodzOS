#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the progress bar of the hands-off laptop test (fz_progress and its use in fz-04-all)."""
import importlib.machinery
import importlib.util
import io
import os
import re
import select
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "builder/public-image/rootfs-overlay/usr/local"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.modules[name] = module
    loader.exec_module(module)
    return module


BAR = load("fz_progress_under_test", LOCAL / "lib/fz-diag/fz_progress.py")
ALL = load("fz_04_all_progress", LOCAL / "bin/fz-04-all")


def step(**kw):
    data = {"step": 5, "steps": 6, "label": "load test", "expected_s": 2700.0, "began": 1000.0, "pid": os.getpid()}
    data.update(kw)
    return data


class Render(unittest.TestCase):
    def test_it_names_the_step_the_part_done_and_the_time(self):
        line = BAR.render(step(), 0, 100, 1000 + 1350)
        self.assertIn("Step 5 of 6: load test [", line)
        self.assertIn("] 50% 22:30 of about 45:00", line)

    def test_every_frame_looks_different_even_when_nothing_else_changes(self):
        lines = [BAR.render(step(), frame, 100, 1010) for frame in range(40)]
        for before, after in zip(lines, lines[1:]):
            self.assertNotEqual(before, after)

    def test_it_never_fills_the_whole_line(self):
        for columns in (10, 40, 60, 80, 100, 240):
            for elapsed in (0, 1350, 9999):
                self.assertLess(len(BAR.render(step(), 3, columns, 1000 + elapsed)), columns)

    def test_a_late_step_is_called_late_and_never_done(self):
        line = BAR.render(step(), 0, 120, 1000 + 2760)
        self.assertIn("99% 46:00 of about 45:00, taking longer than usual", line)
        self.assertNotIn("100%", line)


class StateFile(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fz-progress-")
        self.addCleanup(temp.cleanup)
        self.path = os.path.join(temp.name, "progress.json")

    def test_a_step_is_written_read_and_cleared(self):
        self.assertTrue(BAR.write_step(2, 6, "Android apps", 90, path=self.path, clock=lambda: 7.0))
        self.assertEqual(BAR.read_step(self.path), step(step=2, label="Android apps", expected_s=90.0, began=7.0))
        BAR.clear_step(self.path)
        BAR.clear_step(self.path)
        self.assertIsNone(BAR.read_step(self.path))

    def test_a_place_that_cannot_be_written_or_a_broken_file_is_only_no_bar(self):
        self.assertFalse(BAR.write_step(1, 2, "x", 1, path=os.path.join(self.path, "no", "dir")))
        Path(self.path).write_text("{\"step\": ", encoding="utf-8")
        self.assertIsNone(BAR.read_step(self.path))

    def test_the_window_shows_the_bar_and_says_when_the_test_is_gone(self):
        BAR.write_step(1, 6, "first checks", 260, path=self.path)
        out, ticks = io.StringIO(), []

        def sleep(_seconds):
            ticks.append(1)

        self.assertEqual(BAR.watch(out, self.path, sleep, alive=lambda pid: len(ticks) < 5), 0)
        text = out.getvalue()
        self.assertEqual(text.count("Step 1 of 6: first checks"), 5)
        self.assertIn("The test is not running any more.", text)
        self.assertTrue(text.endswith("\033[?25h"))

    @unittest.skipIf(sys.platform == "win32", "needs a POSIX terminal")
    def test_the_screen_bar_keeps_to_the_bottom_line_and_gives_the_screen_back(self):
        import fcntl
        import pty
        import struct
        import termios
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 25, 80, 0, 0))
        BAR.write_step(5, 6, "load test", 2700, path=self.path)
        shown = BAR.ScreenBar(os.ttyname(slave), state_path=self.path, frame_s=0.02)
        self.assertTrue(shown.start())
        time.sleep(0.3)
        shown.stop()
        shown.stop()
        # The terminal hands its output over in pieces: read on until the end has arrived (5 s at most).
        restored = "\0337\033[r\033[25;1H\033[2K\0338"
        text, deadline = "", time.monotonic() + 5
        while not text.endswith(restored) and select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            text += os.read(master, 65536).decode()
        self.assertIn("\033[1;24r", text)
        self.assertGreater(len(re.findall(r"\0337\033\[25;1H\033\[2K\033\[7m[|/\\-] Step 5 of 6: load test \[", text)), 3)
        self.assertTrue(text.endswith(restored))

    def test_a_file_is_not_a_screen(self):
        Path(self.path).write_text("", encoding="utf-8")
        self.assertFalse(BAR.ScreenBar(self.path).start())
        self.assertFalse(BAR.ScreenBar("").start())
        self.assertEqual(Path(self.path).read_text(encoding="utf-8"), "")


class InTheTest(unittest.TestCase):
    def test_the_steps_follow_what_was_asked_for(self):
        self.assertEqual([row[0] for row in ALL.run_steps()], ["boot1", "boot2"])
        full = ALL.run_steps(load=True, minutes=45, android=True, recovery=True)
        self.assertEqual([row[0] for row in full], ["boot1", "android1", "boot2", "android2", "load", "recovery"])
        self.assertEqual(dict((row[0], row[2]) for row in full)["load"], 2720.0)

    def test_a_step_gets_its_number_and_an_unknown_one_is_ignored(self):
        with mock.patch.object(ALL.fz_progress, "write_step", return_value=True) as write:
            self.assertTrue(ALL.progress(ALL.run_steps(load=True, minutes=45, android=True, recovery=True), "load"))
            self.assertFalse(ALL.progress(ALL.run_steps(), "load"))
        write.assert_called_once_with(5, 6, "load test", 2720.0)

    def test_the_visible_screen_is_only_a_plain_text_screen(self):
        for name, path in (("tty1", "/dev/tty1"), ("", ""), ("../sda", ""), ("tty1 tty2", "")):
            with mock.patch.object(ALL.fz_diag, "read", return_value=name):
                self.assertEqual(ALL.active_screen(), path)

    def test_the_image_gets_the_module(self):
        recipe = (ROOT / "builder/public-image/build-root.sh").read_text(encoding="utf-8")
        self.assertIn(" usr/local/lib/fz-diag/fz_progress.py", recipe)


if __name__ == "__main__":
    unittest.main()
