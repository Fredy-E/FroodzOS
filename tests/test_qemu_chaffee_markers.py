#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure tests for the Chaffee (0.2) QEMU marker table and the persistence-disk command contract."""
import importlib.util
import sys
import unittest
from pathlib import Path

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


def entry_block(options, getty="inactive", graphics="active", persist="inactive", home="", sound="0"):
    return ("===ENTRY===\nBOOT_IMAGE=/EFI/Linux/x.efi archisobasedir=froodzos %s\nGETTY_%s_END\nGRAPHICS_%s_END\n"
            "PERSIST_%s_END\nHOMEMNT_%s_END\nSOUNDSKIP_%s_END\n" % (options, getty, graphics, persist, home, sound))


SOUND_FAILED = "===UNITS===\nenabled\n● fz-sound-setup.service loaded failed failed FroodzOS: stage the audio firmware\n"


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
    def passed(self, block, units="===UNITS===\nenabled\n", disk=True):
        m = MOD.evaluate_entry_markers(block, units, disk, booted(block))
        return {k: m[k] for k in MOD.ENTRY_MARKER_KEYS}

    def test_keep_files_entry(self):
        block = entry_block("fz_sound=1 fz_persist=1", persist="active", home="ext4", sound="1")
        m = MOD.evaluate_entry_markers(block, SOUND_FAILED, True, booted(block))
        self.assertTrue(all(m.values()), m)

    def test_keep_files_entry_without_the_mount_or_the_disk_fails(self):
        self.assertFalse(self.passed(entry_block("fz_persist=1", persist="active"))["entry_persistence_ok"])
        self.assertFalse(self.passed(entry_block("fz_persist=1", persist="active"), disk=False)["entry_persistence_ok"])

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

    def test_recovery_entry_keeps_nothing(self):
        good = entry_block("kestrel_graphics=0", getty="active", graphics="inactive")
        self.assertTrue(all(self.passed(good).values()))
        self.assertFalse(self.passed(entry_block("kestrel_graphics=0"))["entry_console_ok"])
        self.assertFalse(self.passed(entry_block("kestrel_graphics=0", "active", "inactive", "active", "ext4"))["entry_persistence_ok"])

    def test_only_the_sound_refusal_is_an_expected_failure(self):
        for options, units, sound in (("fz_sound=1", SOUND_FAILED, "0"), ("quiet", SOUND_FAILED, "1"),
                                      ("fz_sound=1", SOUND_FAILED + "● other.service loaded failed failed x\n", "1")):
            with self.subTest(options=options, sound=sound):
                block = entry_block(options, sound=sound)
                m = MOD.evaluate_entry_markers(block, units, False, booted(block))
                self.assertFalse(m["entry_failed_units_ok"])
                self.assertFalse(m["entry_only_expected_failure"])

    def test_echoed_command_line_is_not_output(self):
        echoed = MOD.ENTRY_CMD.decode()
        self.assertFalse(any(self.passed(echoed).values()))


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
