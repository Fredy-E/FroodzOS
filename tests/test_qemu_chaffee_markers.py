#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure tests for the Chaffee (0.2) QEMU marker table and the persistence-disk command contract."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qemu_public_chaffee", ROOT / "builder" / "public-image" / "qemu-public.py")
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["qemu_public_chaffee"] = MOD
SPEC.loader.exec_module(MOD)

GOOD = """
Compat layer: Wine (native ARM64): windows program
EXPLAINRC=0
{
  "command": "fz-open",
  "files": [
FLATPAK=Flatpak 1.18.6
/usr/bin/plasma-discover
RESTOREUNIT=enabled
PERSISTSVC=active
fz-persist: home of live is persistent
MNTS:
/var/lib/flatpak
/var/cache/pacman/pkg
/var/lib/waydroid
fz-app: persistent storage
STATUSRC=0
DRYBINDS=6
"""


def entry_block(options, getty="inactive", graphics="active", persist="inactive", home="", sound="0", uki="x.efi", release="7.3.0-rc3"):
    return ("===ENTRY===\nBOOT_IMAGE=/EFI/Linux/%s archisobasedir=froodzos %s\nGETTY_%s_END\nGRAPHICS_%s_END\n"
            "PERSIST_%s_END\nHOMEMNT_%s_END\nSOUNDSKIP_%s_END\nKREL_%s_END\n"
            % (uki, options, getty, graphics, persist, home, sound, release))


def units(*names, count=None):
    """The ===UNITS=== section as the guest prints it: the failed units, then how many systemd counted."""
    lines = "".join("● %s loaded failed failed x\n" % name for name in names)
    return "===UNITS===\nenabled\n%sFAILEDCOUNT_%d_END\n" % (lines, len(names) if count is None else count)


SOUND_FAILED = units("fz-sound-setup.service")


def booted(block):
    """The words the booted command line of a block holds: what the chosen menu entry would have asked for."""
    return [w for line in block.splitlines() if "archisobasedir=" in line for w in line.split()]


MENU = """set default=0
menuentry 'one' {
    linux /EFI/Linux/a.efi archisobasedir=froodzos $platform_cmdline fz_touchpad=1
}
menuentry 'two' {
    linux /EFI/Linux/b.efi archisobasedir=froodzos $platform_cmdline fz_touchpad=1 fz_sound=1
}
menuentry 'Firmware boot menu' {
    exit
}
"""


class EntryMarkers(unittest.TestCase):
    def passed(self, block, listing=units(), disk=True):
        m = MOD.evaluate_entry_markers(block, listing, disk, booted(block))
        return {k: m[k] for k in MOD.ENTRY_MARKER_KEYS}

    def test_keep_files_entry(self):
        block = entry_block("fz_sound=1 fz_persist=1", persist="active", home="ext4", sound="1")
        m = MOD.evaluate_entry_markers(block, SOUND_FAILED, True, booted(block))
        self.assertTrue(all(m.values()), m)

    def test_keep_files_entry_without_the_mount_or_the_disk_fails(self):
        self.assertFalse(self.passed(entry_block("fz_persist=1", persist="active"))["entry_persistence_ok"])
        self.assertFalse(self.passed(entry_block("fz_persist=1", persist="active"), disk=False)["entry_persistence_ok"])
        mounted = entry_block("fz_persist=1", persist="active", home="ext4")  # looks right, but no disk was attached
        self.assertFalse(self.passed(mounted, disk=False)["entry_persistence_ok"])

    def test_menu_with_two_copies_is_compared_with_the_values_of_copy_a(self):
        menu = """function fz_pick_slot {
    set fz_boot_slot=a
    set fz_uki_root=
    set fz_archisolabel=KESTREL_A64
    if [ "$fz_boot_slot" = b ]; then
        set fz_uki_root="($fz_b_root)"
        set fz_archisolabel=FROODZ_B
    fi
}
menuentry 'main' {
    fz_pick_slot
    linux $fz_uki_root/EFI/Linux/a.efi archisobasedir=froodzos archisolabel=$fz_archisolabel $platform_cmdline kestrel_graphics=1
}
menuentry 'recovery' --id fz_recovery {
    fz_pick_slot
    linux $fz_uki_root/EFI/Linux/a.efi archisobasedir=froodzos archisolabel=$fz_archisolabel $platform_cmdline kestrel_graphics=0
}
"""
        want = MOD.chosen_entry_words(menu, 1)
        self.assertEqual(want, ["BOOT_IMAGE=/EFI/Linux/a.efi", "archisobasedir=froodzos", "archisolabel=KESTREL_A64", "kestrel_graphics=0"])
        for line, ok in (("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos archisolabel=KESTREL_A64 kestrel_graphics=0", True),
                         ("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos archisolabel=KESTREL_A64 kestrel_graphics=1", False),
                         ("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos archisolabel=FROODZ_B kestrel_graphics=0", False)):
            with self.subTest(line=line):
                self.assertEqual(MOD.evaluate_entry_markers(line, "", False, want)["entry_is_the_chosen_one"], ok)

    def test_chosen_entry_is_read_from_the_menu_and_compared(self):
        want = MOD.chosen_entry_words(MENU, 0)
        self.assertEqual(want, ["BOOT_IMAGE=/EFI/Linux/a.efi", "archisobasedir=froodzos", "fz_touchpad=1"])
        self.assertEqual(MOD.chosen_entry_words(MENU, 2), [])
        for line, ok in (("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos arm64.nopauth fz_touchpad=1", True),
                         ("BOOT_IMAGE=/EFI/Linux/b.efi archisobasedir=froodzos fz_touchpad=1", False),
                         ("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos fz_touchpad=1 fz_sound=1", False),
                         ("BOOT_IMAGE=/EFI/Linux/a.efi archisobasedir=froodzos", False)):
            with self.subTest(line=line):
                self.assertEqual(MOD.evaluate_entry_markers(line + "\n", "", False, want)["entry_is_the_chosen_one"], ok)

    def test_each_kernel_runs_on_its_own_entries_only(self):
        for uki, release, ok in (("x.efi", "7.3.0-rc3", True), ("x.efi", "7.3.10-fz1", False),
                                 ("froodzos-next.efi", "7.3.10-fz1", True), ("froodzos-next.efi", "7.3.0-rc3", False),
                                 ("froodzos-maverick-dspN2.efi", "7.3.0-rc3", True),
                                 ("froodzos-maverick-tp.efi", "7.3.0-rc3", True),
                                 ("froodzos-maverick-dspN2.efi", "7.3.10-fz1", False)):
            with self.subTest(uki=uki, release=release):
                self.assertEqual(self.passed(entry_block("quiet", uki=uki, release=release))["entry_kernel_ok"], ok)

    def test_named_entries_select_the_same_kinds_of_menu_entries(self):
        menu = """set default=0
menuentry 'FroodzOS main' {
    linux /EFI/Linux/froodzos-next.efi archisobasedir=froodzos
}
menuentry 'recovery' --id fz_recovery {
    linux /EFI/Linux/froodzos-next.efi archisobasedir=froodzos
}
menuentry 'prev self-test' --id fz_selftest_prev {
    linux /EFI/Linux/froodzos-maverick-dspN2.efi archisobasedir=froodzos
}
menuentry 'FroodzOS - previous kernel 7.3-rc3 (use if the normal start fails)' {
    linux /EFI/Linux/froodzos-maverick-dspN2.efi archisobasedir=froodzos
}
menuentry 'Windows' --id fz_windows {
    chainloader /x.efi
}
"""
        self.assertEqual(MOD.entry_index_for(menu, "main"), 0)
        self.assertEqual(MOD.entry_index_for(menu, "cycle"), 0)
        self.assertEqual(MOD.entry_index_for(menu, "recovery"), 1)
        for name in ("prev", "next"):
            self.assertEqual(MOD.entry_index_for(menu, name), 3)
        self.assertEqual(MOD.entry_index_for(menu, "2"), 2)
        with self.assertRaisesRegex(ValueError, "unknown menu entry"):
            MOD.entry_index_for(menu, "frobnicate")

    def test_recovery_entry_keeps_nothing(self):
        good = entry_block("kestrel_graphics=0", getty="active", graphics="inactive")
        self.assertTrue(all(self.passed(good).values()))
        self.assertFalse(self.passed(entry_block("kestrel_graphics=0"))["entry_console_ok"])
        self.assertFalse(self.passed(entry_block("kestrel_graphics=0", "active", "inactive", "active", "ext4"))["entry_persistence_ok"])

    def test_only_the_sound_refusal_is_an_expected_failure(self):
        for options, listing, sound in (("fz_sound=1", SOUND_FAILED, "0"), ("quiet", SOUND_FAILED, "1"),
                                        ("fz_sound=1", units("fz-sound-setup.service", "other.service"), "1")):
            with self.subTest(options=options, sound=sound):
                block = entry_block(options, sound=sound)
                m = MOD.evaluate_entry_markers(block, listing, False, booted(block))
                self.assertFalse(m["entry_failed_units_ok"])
                self.assertFalse(m["entry_only_expected_failure"])

    def test_a_missing_or_cut_off_unit_listing_proves_nothing(self):
        block = entry_block("quiet")
        self.assertTrue(self.passed(block)["entry_failed_units_ok"])
        for listing in ("", "===UNITS===\nenabled\n", units(count=3)):
            with self.subTest(listing=listing):
                self.assertFalse(self.passed(block, listing)["entry_failed_units_ok"])
        sound = entry_block("fz_sound=1", sound="1")
        cut = units("fz-sound-setup.service", count=2)  # systemd counted one unit more than the listing names
        m = MOD.evaluate_entry_markers(sound, cut, False, booted(sound))
        self.assertFalse(m["entry_failed_units_ok"])
        self.assertFalse(m["entry_only_expected_failure"])

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "needs a POSIX bash")
    def test_units_command_prints_what_systemd_counted(self):
        fake = 'systemctl() { case "$1" in is-enabled) echo enabled;; *) printf %s "$FAKE"; return "$RC";; esac; }\n'
        two = "● a.service loaded failed failed x\n● b.mount not-found failed failed y\n"
        for listing, rc, last in (("", "0", "FAILEDCOUNT_0_END"), (two, "0", "FAILEDCOUNT_2_END"), ("", "1", "enabled")):
            with self.subTest(rc=rc, last=last):
                out = subprocess.run(["bash", "-c", fake + MOD.UNITS_CMD.decode()], env=dict(os.environ, FAKE=listing, RC=rc),
                                     capture_output=True, encoding="utf-8").stdout
                self.assertEqual(out.split("\n")[-2], last, out)  # an unreachable systemd leaves no count line
                self.assertEqual(self.passed(entry_block("quiet"), out)["entry_failed_units_ok"], last == "FAILEDCOUNT_0_END")

    def test_echoed_command_line_is_not_output(self):
        echoed = MOD.ENTRY_CMD.decode()
        self.assertFalse(any(self.passed(echoed).values()))
        self.assertFalse(self.passed(entry_block("quiet"), MOD.UNITS_CMD.decode())["entry_failed_units_ok"])


class StartupAndRecorder(unittest.TestCase):
    def test_degraded_counts_only_when_finished_with_the_expected_failure(self):
        none = {"multi_user": False, "system_running": False}
        expected = dict(none, entry_only_expected_failure=True)
        self.assertTrue(MOD.startup_healthy(expected, "No jobs running.\ndegraded\n"))
        self.assertFalse(MOD.startup_healthy(expected, "JOB UNIT TYPE STATE\nstarting\n"))
        self.assertFalse(MOD.startup_healthy(none, "degraded\n"))
        self.assertTrue(MOD.startup_healthy(dict(none, system_running=True), ""))
        self.assertTrue(MOD.startup_healthy(dict(none, multi_user=True), ""))

    def test_a_recorder_run_refuses_another_menu_entry(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(MOD, "C", Path(tmp)), \
                mock.patch.object(MOD, "IMG", Path(tmp) / "no.img"), mock.patch.object(MOD, "REC", "full"), \
                mock.patch.dict(os.environ, {"FZ_ENTRY": "2"}):
            with self.assertRaises(SystemExit) as stop:
                MOD.main()
        self.assertIn("FZ_ENTRY", str(stop.exception.code))


class ChaffeeMarkers(unittest.TestCase):
    def test_good_transcript_passes_every_marker(self):
        m = MOD.evaluate_chaffee_markers(GOOD)
        self.assertEqual(set(m), set(MOD.CHAFFEE_MARKER_KEYS))
        self.assertTrue(all(m.values()), m)

    def test_each_marker_can_fail(self):
        for needle, key in (("EXPLAINRC=0", "chaffee_open_explains_windows"), ('"command": "fz-open"', "chaffee_open_json"),
                            ("FLATPAK=Flatpak 1.18.6", "chaffee_flatpak_installed"), ("/usr/bin/plasma-discover", "chaffee_discover_installed"),
                            ("RESTOREUNIT=enabled", "chaffee_restore_unit_enabled"), ("PERSISTSVC=active", "chaffee_persist_mounted"),
                            ("STATUSRC=0", "chaffee_app_status_ok"), ("DRYBINDS=6", "chaffee_persist_binds_dry")):
            with self.subTest(key=key):
                self.assertFalse(MOD.evaluate_chaffee_markers(GOOD.replace(needle, "X"))[key])

    def test_missing_bind_fails(self):
        self.assertFalse(MOD.evaluate_chaffee_markers(GOOD.replace("/var/cache/pacman/pkg", ""))["chaffee_persist_mounted"])

    def test_persistence_disk_only_when_asked(self):
        plain = MOD.build_qemu_command(Path("image.img"), False, False, "", Path("m.mon"))
        self.assertNotIn("id=pers", " ".join(plain))
        pers = MOD.build_qemu_command(Path("image.img"), False, False, "", Path("m.mon"), True)
        self.assertIn("usb-storage,drive=pers", pers)
        self.assertTrue(any(a.startswith("if=none,id=pers,format=raw,snapshot=on") for a in pers))


if __name__ == "__main__":
    unittest.main()
