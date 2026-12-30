#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Static safety checks for tools/fz-stick-test.ps1 and its launcher (One-Shot BootNext, Windows side).

The script changes firmware boot settings, so these tests pin what it may and may not do. They mostly read the text: the
script itself needs Windows, an elevated shell and the real stick. Only its displayorder parser is run (with pwsh, on
sample bcdedit output), when pwsh is installed.
"""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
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
        self.assertIn("'Status', 'Setup', 'Run', 'OneShot', 'Start', 'Cancel', 'Report', 'Remove'", SCRIPT)

    def test_every_changing_action_needs_yes(self):
        for action in ("Setup", "Run", "OneShot", "Start", "Remove"):
            with self.subTest(action=action):
                self.assertRegex(SCRIPT, r"'%s' \{\s*\n(\s*#[^\n]*\n)*\s*if \(-not \$Yes\) \{ throw" % action)

    def test_start_needs_yes_and_an_entry(self):
        block = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        self.assertRegex(block, r"\A'Start' \{\s*\n\s*if \(-not \$Yes\) \{ throw")
        self.assertRegex(block, r"if \(-not \$Entry\) \{ throw")

    def test_start_refuses_while_a_test_request_is_waiting(self):
        block = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        self.assertIn("'FroodzOS-autorun\\request.json'", block)
        self.assertRegex(block, r"if \(Test-Path -LiteralPath \$request\) \{ throw '[^']*request is waiting[^']*Cancel first")

    def test_start_validates_the_entry_against_the_menu(self):
        block = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        self.assertIn("Resolve-MenuEntry $stick $menuEntry", block)
        self.assertIn("$title", block)
        fn = SCRIPT[SCRIPT.index("function Resolve-MenuEntry"):SCRIPT.index("function Set-OneTimeStart")]
        self.assertIn("boot\\grub\\grub.cfg", fn)
        self.assertIn("^menuentry ", fn)
        self.assertIn("--id", fn)
        self.assertIn("[regex]::Escape($Entry)", fn)
        self.assertIn("'^\\d+$'", fn)
        self.assertIn(r"^menuentry\s+'([^']*)'", fn)

    def test_start_checks_the_stick_before_it_arms_anything(self):
        block = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        order = [block.index(x) for x in ("Get-TestStick", "Assert-StickReady", "request.json", "Resolve-MenuEntry",
                                          "Get-OurEntry", "Set-NextEntry", "Set-OneTimeStart")]
        self.assertEqual(order, sorted(order))

    def test_start_never_overwrites_the_entry_parameter(self):
        # PowerShell variable names ignore case: '$entry = ...' at script scope would replace -Entry
        block = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        self.assertNotRegex(block, r"(?i)\$entry\s*=")
        self.assertIn("Set-NextEntry $stick $menuEntry", block)

    def test_no_action_overwrites_the_entry_parameter(self):
        # -Entry is a [string] parameter: at script scope an object assigned to $entry turns into text and loses its Id
        # (Remove once ran "bcdedit /delete" with an empty id this way)
        block = SCRIPT[SCRIPT.index("switch ($Action) {"):]
        self.assertNotRegex(block, r"(?i)\$entry\s*=[^=]")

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
        fn = SCRIPT.index("function Set-OneTimeStart")
        fn_end = SCRIPT.index("function Invoke-Restart")
        deletes = [i for i in sets if SCRIPT[i - 60:i].count("deletevalue")]
        setters = [i for i in sets if i not in deletes]
        self.assertEqual(len(setters), 1)
        self.assertTrue(fn < setters[0] < fn_end)
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        start = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        self.assertIn("Set-OneTimeStart $entry", run)
        self.assertIn("Set-OneTimeStart $fwEntry", start)

    def test_the_stick_is_identified_before_anything_changes(self):
        for needle in ("$StickLabel = 'KESTREL_A64'", "$StickModel = 'Kingston DataTraveler 3.0'",
                       "$disk.BusType -ne 'USB'", "NOT Dirty", "Expected exactly one volume"):
            self.assertIn(needle, SCRIPT)
        for fn in ("Invoke-Setup (Get-TestStick)", "Invoke-Run (Get-TestStick)"):
            self.assertIn(fn, SCRIPT)

    def test_oneshot_checks_the_stick_before_it_creates_the_entry(self):
        block = SCRIPT[SCRIPT.index("'OneShot' {"):SCRIPT.index("'Cancel' {")]
        order = [block.index(x) for x in ("Get-TestStick", "Assert-StickReady", "Assert-RunComplete", "Invoke-Setup",
                                          "Invoke-Run")]
        self.assertEqual(order, sorted(order))

    def test_remove_deletes_only_the_entry_it_created(self):
        block = SCRIPT[SCRIPT.index("'Remove' {"):]
        self.assertIn("Get-OurEntry", block)
        self.assertIn("'/delete', $fwEntry.Id", block)
        self.assertNotRegex(block, r"/delete', '\{")
        self.assertIn("$_.Description -eq $EntryName", SCRIPT)

    def test_the_request_lets_the_stick_set_the_one_time_start_once_more_unless_told_not_to(self):
        self.assertIn("rearm = (-not $NoRearm)", SCRIPT)
        self.assertIn("[switch]$NoRearm", SCRIPT)
        # the stick, not this script, sets the second one-time start: this script still sets bootsequence in one place only
        self.assertEqual(len(re.findall(r"'bootsequence'", SCRIPT)), 3)    # Run sets it, Undo-Arm and Remove clear it

    def test_the_recovery_leg_is_an_opt_in_request_field_off_by_default(self):
        self.assertIn("[switch]$Recovery", SCRIPT)
        self.assertIn("recovery = [bool]$Recovery", SCRIPT)
        self.assertIn("$request = [ordered]@{ version = 1;", SCRIPT)
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("--id fz_recovery", run)
        self.assertLess(run.index("'--id fz_recovery'"), run.index("Set-OneTimeStart"))

    def test_newer_kernel_flag_is_kept_and_previous_kernel_flag_is_added(self):
        self.assertIn("[switch]$NewKernel", SCRIPT)
        self.assertIn("[switch]$PreviousKernel", SCRIPT)
        self.assertIn("if ($NewKernel -and $PreviousKernel) { throw", SCRIPT)
        self.assertLess(SCRIPT.index("$NewKernel -and $PreviousKernel"), SCRIPT.index("function Invoke-Run"))
        self.assertIn("$SelftestId = 'fz_selftest'", SCRIPT)
        self.assertIn("$OldNextSelftestId = 'fz_selftest_next'", SCRIPT)
        self.assertIn("$PrevSelftestId = 'fz_selftest_prev'", SCRIPT)
        fn = SCRIPT[SCRIPT.index("function Get-SelftestTarget"):SCRIPT.index("function Set-NextEntry")]
        self.assertIn("if ($PreviousKernel)", fn)
        self.assertIn("if (-not (Test-MenuEntryId $Stick $PrevSelftestId)) { throw", fn)
        self.assertIn("if ($NewKernel)", fn)
        self.assertIn("if (Test-MenuEntryId $Stick $OldNextSelftestId) { return $OldNextSelftestId }", fn)
        self.assertIn("if (Test-MenuEntryId $Stick $SelftestId) { return $SelftestId }", fn)
        self.assertLess(fn.index("if ($PreviousKernel)"), fn.index("$PrevSelftestId"))
        self.assertLess(fn.index("throw"), fn.index("return $PrevSelftestId"))
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("$target = Get-SelftestTarget $Stick", run)
        self.assertIn("if ($target) {", run)
        self.assertIn("Set-NextEntry $Stick $target", run)
        self.assertIn("Get-ArmedProblems $Stick.Root $json $(if ($target) { $target })", run)
        self.assertLess(run.index("Get-SelftestTarget"), run.index("Set-NextEntry"))
        self.assertLess(run.index("Get-SelftestTarget"), run.index("request.json"))

    def test_the_gate05_and_android_legs_are_opt_in_request_fields_off_by_default(self):
        self.assertIn("[switch]$Gate05", SCRIPT)
        self.assertIn("[switch]$Android", SCRIPT)
        self.assertIn("if ($Gate05) { $request['gate05'] = $true }", SCRIPT)
        self.assertIn("if ($Android) { $request['android'] = $true }", SCRIPT)
        # -Gate05 implies the load and defaults it to 45 minutes, without changing the plain -Load default of 10
        self.assertIn("$loadRequested = [bool]($Load -or $Gate05)", SCRIPT)
        self.assertIn("if ($Gate05 -and -not $PSBoundParameters.ContainsKey('Minutes')) { $Gate05Minutes = 45 }", SCRIPT)
        self.assertIn("[ValidateRange(1, 60)]", SCRIPT)
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("$request = [ordered]@{ version = 1;", run)
        self.assertLess(run.index("$loadRequested ="), run.index("$request = [ordered]@{"))
        self.assertIn("if ($Full) { $Load = $true; $Gate05 = $true; $Android = $true; $Recovery = $true }", SCRIPT)
        self.assertLess(SCRIPT.index("if ($Full)"), SCRIPT.index("if ($Gate05 -and -not"))

    def test_extra_is_a_validated_string_array_written_only_when_used(self):
        self.assertIn("[ValidateSet('fan', 'fantest', 'bluetooth', 'audio', 'speakers', 'firewall', "
                      "'keepguard', 'openfiles')]", SCRIPT)
        self.assertIn("[string[]]$Extra", SCRIPT)
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        self.assertIn("if ($Extra) {", run)
        self.assertIn("$request['extra'] = @($Extra)", run)
        self.assertLess(run.index("if ($Extra) {"), run.index("$json = ($request | ConvertTo-Json"))
        self.assertIn("-Extra", SCRIPT[SCRIPT.index(".DESCRIPTION"):SCRIPT.index("#>")])
        self.assertIn("audio, speakers", SCRIPT[SCRIPT.index(".DESCRIPTION"):SCRIPT.index("#>")])
        self.assertIn("firewall, keepguard", SCRIPT[SCRIPT.index(".DESCRIPTION"):SCRIPT.index("#>")])
        self.assertIn("openfiles", SCRIPT[SCRIPT.index(".DESCRIPTION"):SCRIPT.index("#>")])
        self.assertIn("fan, fantest, bluetooth", SCRIPT[SCRIPT.index(".DESCRIPTION"):SCRIPT.index("#>")])

    @unittest.skipUnless(shutil.which("powershell"), "needs Windows PowerShell")
    def test_extra_is_written_as_a_json_array_in_windows_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "t.ps1"
            script.write_text(
                "$request = [ordered]@{ version = 1 }\n"
                "$Extra = @('fan')\n"
                "if ($Extra) { $request['extra'] = @($Extra) }\n"
                "$request | ConvertTo-Json -Compress\n", encoding="utf-8")
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                  "-File", str(script)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(out.stdout.strip().replace(" ", ""), '{"version":1,"extra":["fan"]}')

    def test_run_checks_first_arms_then_reads_back_and_only_then_restarts(self):
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        order = [run.index(x) for x in ("Assert-RunComplete", "Repair-Marker", "Set-NextEntry", "request.json",
                                        "Set-OneTimeStart", "Get-ArmedProblems", "Undo-Arm", "throw (\"Not restarting",
                                        "Invoke-Restart")]
        self.assertEqual(order, sorted(order))
        self.assertIn('The Android app check is included', run)
        self.assertIn('The 0.5 load gate (fz-05-load) is included', run)

    def test_the_restart_is_opt_in_and_cancellable(self):
        block = SCRIPT[SCRIPT.index("function Invoke-Restart"):SCRIPT.index("function Assert-StickReady")]
        self.assertLess(block.index("if ($Restart) {"), block.index("& shutdown.exe $how /t $Delay"))
        self.assertIn("shutdown /a", SCRIPT)
        self.assertEqual(len(re.findall(r"& shutdown\.exe", SCRIPT)), 1)

    def test_signing_in_again_is_opt_in_and_leaves_passwords_alone(self):
        # Windows' own restart sign-on (/g) ends at a locked screen; the tool must never touch the stored-password way
        self.assertIn("$how = if ($SignIn) { '/g' } else { '/r' }", SCRIPT)
        self.assertNotRegex(SCRIPT, r"(?i)AutoAdminLogon|DefaultPassword|Winlogon")
        self.assertNotIn("-SignIn", LAUNCHER)

    def test_only_the_stick_files_are_written(self):
        written = re.findall(r"WriteAllText\(\(Join-Path \$dir '([^']+)'\)|\$Stick\.Root '([^']+)'", SCRIPT)
        names = {a or b for a, b in written}
        self.assertTrue(names <= {"request.json", "boot\\grub\\grubenv", "FroodzOS-autorun", "boot\\grub\\grub.cfg",
                                  "FroodzOS-autorun\\request.json", "FroodzOS-autorun\\recovery.json", "FroodzOS-autorun\\done", "Logs",
                                  "FroodzOS-autorun\\last-result.txt"}, names)
        self.assertIn("$MarkerName = 'KESTREL-LOG-TARGET'", SCRIPT)
        self.assertEqual(len(re.findall(r"WriteAll(?:Text|Bytes)\(", SCRIPT)), 3)     # grubenv, request, marker


class GptStick(unittest.TestCase):
    """GPT test sticks (2026-12-08): the EFI system partition gets no drive letter, and Setup once left its entry in
    the normal boot order because only the first line of the multi-line displayorder was read."""

    def test_the_stick_is_found_without_a_drive_letter_and_lettered_only_after_the_usb_check(self):
        block = SCRIPT[SCRIPT.index("function Get-TestStick"):SCRIPT.index("function Get-FirmwareEntries")]
        self.assertNotIn("-and $_.DriveLetter", block)
        self.assertIn("$_.AccessPaths -contains $vol.Path", block)
        self.assertLess(block.index("$disk.BusType -ne 'USB'"), block.index("Add-PartitionAccessPath"))
        self.assertIn("-AssignDriveLetter", block)
        self.assertEqual(SCRIPT.count("Add-PartitionAccessPath"), 1)
        self.assertLess(block.index("Add-PartitionAccessPath"), block.index("NOT Dirty"))

    def test_every_displayorder_read_uses_the_multi_line_parser(self):
        parser = SCRIPT[SCRIPT.index("function Get-DisplayOrder"):SCRIPT.index("function Get-OurEntry")]
        self.assertEqual(len(re.findall(r"\^\(?displayorder", SCRIPT)), 1)
        self.assertRegex(parser, r"\^displayorder")
        setup = SCRIPT[SCRIPT.index("function Invoke-Setup"):SCRIPT.index("function Invoke-Run")]
        self.assertIn("if ((Get-DisplayOrder) -contains $id) { Invoke-Bcdedit", setup)
        self.assertIn("is still in the normal boot order", setup)


def _run_display_order(text):
    fn = SCRIPT[SCRIPT.index("function Get-DisplayOrder"):SCRIPT.index("function Get-OurEntry")]
    with tempfile.TemporaryDirectory() as tmp:
        sample = Path(tmp) / "fw.txt"
        sample.write_text(text, encoding="utf-8")
        code = fn + "\n(Get-DisplayOrder ([IO.File]::ReadAllText($args[0]))) -join ','\n"
        script = Path(tmp) / "t.ps1"
        script.write_text(code, encoding="utf-8")
        out = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(script), str(sample)],
                             capture_output=True, text=True, timeout=120, check=True)
    return out.stdout.strip()


PWSH = shutil.which("pwsh")
FWBOOTMGR = """Firmware Boot Manager
---------------------
identifier              {fwbootmgr}
displayorder            {bootmgr}
                        {b8d59113-93f8-11f1-9cb8-00155de6ba00}
                        {26f9b278-f336-11f1-9de1-806e6f6e6963}
timeout                 0
"""


@unittest.skipUnless(PWSH, "needs pwsh")
class DisplayOrderParser(unittest.TestCase):
    def test_reads_every_line_of_the_display_order(self):
        self.assertEqual(_run_display_order(FWBOOTMGR),
                         "{bootmgr},{b8d59113-93f8-11f1-9cb8-00155de6ba00},{26f9b278-f336-11f1-9de1-806e6f6e6963}")

    def test_windows_line_endings_and_a_following_bootsequence(self):
        text = FWBOOTMGR.replace("timeout                 0", "bootsequence            {abc}").replace("\n", "\r\n")
        self.assertEqual(_run_display_order(text).count("{"), 3)
        self.assertNotIn("{abc}", _run_display_order(text))

    def test_single_entry(self):
        self.assertEqual(_run_display_order("displayorder            {bootmgr}\ntimeout 0\n"), "{bootmgr}")


MARKER = "KESTREL_A64_USB_CAPTURE_V1"
WINDOWS_TESTS = ("7z2606-arm64.exe", "7z2606-x64.exe", "SumatraPDF-3.6.1-arm64-install.exe")


def _run_functions(root, code):
    """Run the script's own check functions on a folder that stands in for the stick (no elevation, no real stick)."""
    head = SCRIPT[SCRIPT.index("$GrubEnvSize = 1024"):SCRIPT.index("if ($Full)")]
    body = SCRIPT[SCRIPT.index("function Read-GrubEnv"):SCRIPT.index("function Clear-NextEntry")]
    checks = SCRIPT[SCRIPT.index("function Test-Marker"):SCRIPT.index("function Undo-Arm")]
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "t.ps1"
        script.write_text("param($Root)\n$ErrorActionPreference = 'Stop'\n" + head + body + checks + "\n" + code + "\n",
                          encoding="utf-8")
        out = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(script), str(root)],
                             capture_output=True, text=True, timeout=120, check=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


@unittest.skipUnless(PWSH and sys.platform == "win32", "needs pwsh on Windows (backslash paths)")
class StickChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("boot/grub", "FroodzOS-autorun", "FroodzOS-addons/windows-tests", "FroodzOS-addons/android-apks"):
            (self.root / name).mkdir(parents=True)
        for name in WINDOWS_TESTS:
            (self.root / "FroodzOS-addons/windows-tests" / name).write_bytes(b"x")
        apks = self.root / "FroodzOS-addons/android-apks"
        (apks / "a.apk").write_bytes(b"apk")
        (apks / "apps.tsv").write_text("# package\tapk file\tsha256\norg.a\ta.apk\t%s\n"
                                       % hashlib.sha256(b"apk").hexdigest())

    def problems(self, free="1GB", battery="$false"):
        return _run_functions(self.root, "Get-RunProblems $Root %s $true $true $true %s" % (free, battery))

    def test_a_complete_stick_has_no_problem(self):
        self.assertEqual(self.problems(), [])

    def test_the_c6_stick_is_refused(self):
        # what the run of 2026-12-26 was started with: both 7-Zip installers were missing
        for name in WINDOWS_TESTS[:2]:
            (self.root / "FroodzOS-addons/windows-tests" / name).unlink()
        self.assertEqual(len(self.problems()), 2)

    def test_each_other_gap_is_named(self):
        self.assertIn("free", self.problems(free="10MB")[0])
        self.assertIn("charger", self.problems(battery="$true")[0])
        apks = self.root / "FroodzOS-addons/android-apks"
        (apks / "a.apk").write_bytes(b"other")
        self.assertIn("damaged", self.problems()[0])
        (apks / "a.apk").unlink()
        self.assertIn("missing", self.problems()[0])
        (apks / "apps.tsv").unlink()
        self.assertIn("apps.tsv", self.problems()[0])

    def test_the_marker_is_put_back_exactly_as_the_boot_logger_reads_it(self):
        for old in (None, b"something else", (MARKER + "\r\n").encode()):
            with self.subTest(old=old):
                path = self.root / "KESTREL-LOG-TARGET"
                path.unlink(missing_ok=True)
                if old is not None:
                    path.write_bytes(old)
                _run_functions(self.root, "Repair-Marker $Root")
                self.assertEqual(path.read_bytes(), (MARKER + "\n").encode())

    def test_armed_state_is_read_back(self):
        env = "# GRUB Environment Block\nnext_entry=fz_selftest\n"
        (self.root / "boot/grub/grubenv").write_bytes(env.encode().ljust(1024, b"#"))
        (self.root / "KESTREL-LOG-TARGET").write_bytes((MARKER + "\n").encode())
        (self.root / "FroodzOS-autorun/request.json").write_text("{}")
        code = "Get-ArmedProblems $Root '{}' 'fz_selftest' '{abc}' \"timeout 0`r`nbootsequence            %s`r`n\""
        self.assertEqual(_run_functions(self.root, code % "{abc}"), [])
        self.assertEqual(len(_run_functions(self.root, code % "{other}")), 1)
        (self.root / "KESTREL-LOG-TARGET").unlink()
        (self.root / "FroodzOS-autorun/request.json").unlink()
        (self.root / "boot/grub/grubenv").unlink()
        self.assertEqual(len(_run_functions(self.root, code % "{abc}")), 3)


@unittest.skipUnless(PWSH, "needs pwsh")
class SelfTestTarget(unittest.TestCase):
    def resolve(self, ids, new=False, prev=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "boot/grub").mkdir(parents=True)
            menu = "set default=0\n" + "".join("menuentry 'x' --id %s {\n    boot\n}\n" % ident for ident in ids)
            (root / "boot/grub/grub.cfg").write_text(menu, encoding="utf-8")
            funcs = SCRIPT[SCRIPT.index("function Test-MenuEntryId"):SCRIPT.index("function Set-NextEntry")]
            consts = ("$SelftestId = 'fz_selftest'; $OldNextSelftestId = 'fz_selftest_next'; "
                      "$PrevSelftestId = 'fz_selftest_prev'\n")
            script = Path(tmp) / "t.ps1"
            script.write_text(
                "param($Root, [int]$New, [int]$Prev)\n$ErrorActionPreference = 'Stop'\n"
                "$NewKernel = ($New -eq 1); $PreviousKernel = ($Prev -eq 1)\n" + consts + funcs +
                "\n$Stick = [pscustomobject]@{ Root = $Root }\n"
                "try { $r = Get-SelftestTarget $Stick; if ($null -eq $r) { 'NULL' } else { $r } } "
                "catch { 'ERR ' + $_.Exception.Message }\n", encoding="utf-8")
            out = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(script), str(root),
                                  "1" if new else "0", "1" if prev else "0"],
                                 capture_output=True, text=True, timeout=120)
        return out.stdout.strip()

    def test_new_stick_and_old_stick_selection(self):
        new_stick = ("fz_selftest", "fz_selftest_prev")
        old_stick = ("fz_selftest", "fz_selftest_next")
        self.assertEqual("fz_selftest", self.resolve(new_stick))
        self.assertEqual("fz_selftest", self.resolve(new_stick, new=True))
        self.assertEqual("fz_selftest_prev", self.resolve(new_stick, prev=True))
        self.assertEqual("fz_selftest_next", self.resolve(old_stick, new=True))
        self.assertEqual("fz_selftest", self.resolve(old_stick))
        self.assertIn("fz_selftest_prev", self.resolve(old_stick, prev=True))
        self.assertIn("ERR", self.resolve(old_stick, prev=True))
        self.assertIn("ERR", self.resolve(("fz_selftest_prev",), new=True))
        self.assertEqual("NULL", self.resolve(("fz_selftest_next",)))


class StaleEntry(unittest.TestCase):
    """A new image changes the partition id: the entry of the last image then points at nothing (laptop, 2026-12-28)."""

    # exit code of the listing, device line of our entry, does setting the one-time start fail
    MOCK = """
$EntryName = 'FroodzOS test stick (one-shot)'
$script:device = '%s'; $script:calls = @()
function bcdedit.exe {
    $line = $args -join ' '
    $script:calls += $line
    $global:LASTEXITCODE = 0
    if ($line -eq '/enum firmware') {
        "Firmware Boot Manager`r`n---`r`nidentifier              {fwbootmgr}`r`n"
        %s
        if ($script:device -eq 'unknown') { 'A device which does not exist was specified.'; $global:LASTEXITCODE = 1 }
    } elseif ($line -like '/enum *') { "identifier              {abc}`r`ndevice                  $($script:device)`r`n" }
    elseif ($line -like '/set {abc} device *') { $script:device = $args[3] }
    elseif ($line -like '*bootsequence {abc}') { if (%s) { 'A device which does not exist was specified.'; $global:LASTEXITCODE = 1 } }
}
function Clear-NextEntry { param($Stick) $script:calls += 'clear next_entry' }
$Stick = [pscustomobject]@{ Letter = 'E'; Root = [IO.Path]::GetTempPath() }
"""
    OURS = "\"identifier              {abc}`r`ndescription             $EntryName`r`n\""

    def run_code(self, code, device="unknown", listed=True, start_fails="$false"):
        def cut(first, after):
            return SCRIPT[SCRIPT.index("function " + first):SCRIPT.index("function " + after)]
        parts = [cut("Invoke-Bcdedit", "Invoke-Quiet"), cut("Get-FirmwareEntries", "Get-DisplayOrder"),
                 cut("Get-OurEntry", "Read-GrubEnv"), cut("Set-OneTimeStart", "Invoke-Restart"), cut("Undo-Arm", "Show-Status")]
        mock = self.MOCK % (device, self.OURS if listed else "", start_fails)
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "t.ps1"
            script.write_text("$ErrorActionPreference = 'Stop'\n" + "\n".join(parts) + mock + code + "\n$script:calls\n", encoding="utf-8")
            out = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(script)], capture_output=True, text=True, timeout=120)
        return out.stdout

    @unittest.skipUnless(PWSH, "needs pwsh")
    def test_a_stale_entry_is_found_and_pointed_at_the_stick(self):
        out = self.run_code("$e = Get-OurEntry\nRepair-EntryTarget $Stick $e")
        self.assertIn("/set {abc} device partition=E:", out)
        self.assertIn("current boot partition again", out)

    @unittest.skipUnless(PWSH, "needs pwsh")
    def test_a_good_entry_is_left_alone(self):
        out = self.run_code("$e = Get-OurEntry\nRepair-EntryTarget $Stick $e", device="partition=E:")
        self.assertIn("/enum {abc}", out)
        self.assertNotIn("/set", out)

    @unittest.skipUnless(PWSH, "needs pwsh")
    def test_a_failed_listing_without_our_entry_is_an_error_not_a_missing_entry(self):
        out = self.run_code("try { Get-OurEntry; 'NO ERROR' } catch { \"ERROR $_\" }", listed=False)
        self.assertIn("ERROR bcdedit /enum firmware failed", out)

    @unittest.skipUnless(PWSH, "needs pwsh")
    def test_a_refused_one_time_start_is_taken_back(self):
        out = self.run_code("try { Set-OneTimeStart ([pscustomobject]@{Id='{abc}'}) $Stick; 'NO ERROR' } catch { \"ERROR $_\" }",
                            start_fails="$true")
        self.assertIn("ERROR Not restarting, everything was taken back", out)
        self.assertIn("/deletevalue {fwbootmgr} bootsequence", out)
        self.assertIn("clear next_entry", out)

    def test_every_start_repairs_the_entry_first(self):
        run = SCRIPT[SCRIPT.index("function Invoke-Run"):SCRIPT.index("if (-not (Test-Admin))")]
        start = SCRIPT[SCRIPT.index("'Start' {"):SCRIPT.index("'Cancel' {")]
        setup = SCRIPT[SCRIPT.index("function Invoke-Setup"):SCRIPT.index("function Assert-RunComplete")]
        for block in (run, start):
            self.assertLess(block.index("Repair-EntryTarget"), block.index("Set-NextEntry"))
        self.assertIn("Repair-EntryTarget $Stick $existing", setup)


class Cancel(unittest.TestCase):
    def test_cancel_goes_on_when_nothing_is_pending(self):
        block = SCRIPT[SCRIPT.index("'Cancel' {"):SCRIPT.index("'Report' {")]
        self.assertIn("Invoke-Quiet { shutdown.exe /a }", block)
        self.assertIn("Invoke-Quiet { bcdedit.exe /deletevalue '{fwbootmgr}' bootsequence }", block)
        self.assertNotIn("& shutdown.exe", block)

    @unittest.skipUnless(sys.platform == "win32", "needs Windows PowerShell")
    def test_a_harmless_failure_does_not_end_the_script(self):
        # Windows PowerShell 5.1, which runs the tool elevated, is the one that turned the error text into an end
        fn = SCRIPT[SCRIPT.index("function Invoke-Quiet"):SCRIPT.index("function Get-TestStick")]
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "t.ps1"
            script.write_text("$ErrorActionPreference = 'Stop'\n" + fn
                              + "\n$rc = Invoke-Quiet { cmd.exe /c 'echo no 1>&2 & exit 5' }\n\"went on $rc\"\n", encoding="utf-8")
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                                  str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "went on 5")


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
