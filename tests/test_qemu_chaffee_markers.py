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
