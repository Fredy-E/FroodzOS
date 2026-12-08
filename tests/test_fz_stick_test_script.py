#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Static safety checks for tools/fz-stick-test.ps1 and its launcher (One-Shot BootNext, Windows side).

The script changes firmware boot settings, so these tests pin what it may and may not do. They read the text only: the
script itself needs Windows, an elevated shell and the real stick.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "tools/fz-stick-test.ps1").read_text(encoding="utf-8")
LAUNCHER = (ROOT / "tools/one-shot-bootnext.cmd").read_text(encoding="utf-8")


def bcdedit_calls(text):
    """Every Invoke-Bcdedit / bcdedit.exe argument list in the script, as written."""
    calls = re.findall(r"Invoke-Bcdedit @\(([^)]*)\)", text)
    calls += re.findall(r"bcdedit\.exe ([^\n]*)", text)
    return calls


class Safety(unittest.TestCase):
    def test_actions(self):
        self.assertIn("'Status', 'Setup', 'Run', 'OneShot', 'Cancel', 'Report', 'Remove'", SCRIPT)

    def test_every_changing_action_needs_yes(self):
        for action in ("Setup", "Run", "OneShot", "Remove"):
            with self.subTest(action=action):
                self.assertRegex(SCRIPT, r"'%s' \{\s*\n(\s*#[^\n]*\n)*\s*if \(-not \$Yes\) \{ throw" % action)

    def test_the_windows_boot_manager_entry_is_only_ever_copied(self):
        for call in bcdedit_calls(SCRIPT):
            if "{bootmgr}" in call:
                self.assertIn("'/copy'", call, call)
        self.assertNotRegex(SCRIPT, r"/(set|delete|deletevalue)'?,?\s*'?\{(bootmgr|current|default|globalsettings)\}")

    def test_the_firmware_boot_order_is_never_extended_or_replaced(self):
        for forbidden in ("/addfirst", "/addlast", "/addbefore", "/addafter", "'default'", "'timeout'", "/bootsequence"):
            self.assertNotIn(forbidden, SCRIPT)
        for call in bcdedit_calls(SCRIPT):
            if "displayorder" in call and "{fwbootmgr}" in call and "'/set'" in call:
                self.assertIn("'/remove'", call, call)

    def test_the_one_shot_start_is_set_in_one_place_only(self):
        sets = [m.start() for m in re.finditer(r"'bootsequence'", SCRIPT)]
        runs = SCRIPT.index("function Invoke-Run")
        ends = SCRIPT.index("if (-not (Test-Admin))")
        deletes = [i for i in sets if SCRIPT[i - 60:i].count("deletevalue")]
        setters = [i for i in sets if i not in deletes]
        self.assertEqual(len(setters), 1)
        self.assertTrue(runs < setters[0] < ends)

    def test_the_stick_is_identified_before_anything_changes(self):
        for needle in ("$StickLabel = 'KESTREL_A64'", "$StickModel = 'Kingston DataTraveler 3.0'",
                       "$disk.BusType -ne 'USB'", "NOT Dirty", "Expected exactly one volume"):
            self.assertIn(needle, SCRIPT)
        for fn in ("Invoke-Setup (Get-TestStick)", "Invoke-Run (Get-TestStick)"):
            self.assertIn(fn, SCRIPT)

    def test_oneshot_checks_the_stick_before_it_creates_the_entry(self):
        block = SCRIPT[SCRIPT.index("'OneShot' {"):SCRIPT.index("'Cancel' {")]
        order = [block.index(x) for x in ("Get-TestStick", "Assert-StickReady", "Invoke-Setup", "Invoke-Run")]
        self.assertEqual(order, sorted(order))

    def test_remove_deletes_only_the_entry_it_created(self):
        block = SCRIPT[SCRIPT.index("'Remove' {"):]
        self.assertIn("Get-OurEntry", block)
        self.assertIn("'/delete', $entry.Id", block)
        self.assertNotRegex(block, r"/delete', '\{")
        self.assertIn("$_.Description -eq $EntryName", SCRIPT)

    def test_the_request_lets_the_stick_set_the_one_time_start_once_more_unless_told_not_to(self):
        self.assertIn("rearm = (-not $NoRearm)", SCRIPT)
        self.assertIn("[switch]$NoRearm", SCRIPT)
        # the stick, not this script, sets the second one-time start: this script still sets bootsequence in one place only
        self.assertEqual(len(re.findall(r"'bootsequence'", SCRIPT)), 2)    # Run sets it, Remove clears it

    def test_the_restart_is_opt_in_and_cancellable(self):
        self.assertRegex(SCRIPT, r"if \(\$Restart\) \{\s*\n\s*& shutdown\.exe /r /t \$Delay")
        self.assertIn("shutdown /a", SCRIPT)
        self.assertEqual(len(re.findall(r"shutdown\.exe /r", SCRIPT)), 1)

    def test_only_the_stick_files_are_written(self):
        written = re.findall(r"WriteAllText\(\(Join-Path \$dir '([^']+)'\)|\$Stick\.Root '([^']+)'", SCRIPT)
        names = {a or b for a, b in written}
        self.assertTrue(names <= {"request.json", "boot\\grub\\grubenv", "FroodzOS-autorun", "boot\\grub\\grub.cfg",
                                  "FroodzOS-autorun\\request.json", "FroodzOS-autorun\\done", "Logs"}, names)


class Launcher(unittest.TestCase):
    def test_it_asks_for_administrator_rights_and_a_key_press(self):
        self.assertIn("net session", LAUNCHER)
        self.assertIn("-Verb RunAs", LAUNCHER)
        self.assertLess(LAUNCHER.index("pause >nul"), LAUNCHER.index("fz-stick-test.ps1\" OneShot"))

    def test_it_runs_exactly_the_documented_command(self):
        self.assertIn('fz-stick-test.ps1" OneShot -Yes -Then windows -Restart -Delay 60', LAUNCHER)
        self.assertNotRegex(LAUNCHER, r"(?i)bcdedit|diskpart|format |del |rmdir")

    def test_it_says_what_it_will_do(self):
        for needle in ("ONE firmware boot entry", "ONE-TIME start", "shutdown /a", "charger"):
            self.assertIn(needle, LAUNCHER)


if __name__ == "__main__":
    unittest.main()
