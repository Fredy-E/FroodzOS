#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure tests for the install - power off - boot - restore QEMU cycle harness (marker table and command contract)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qemu_cycle", ROOT / "builder" / "public-image" / "qemu-cycle.py")
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["qemu_cycle"] = MOD
SPEC.loader.exec_module(MOD)

B1 = """
echo ===B1===
===B1===
PERSISTED=1
BEFORERC=1
DEFROUTES=1
INSTALLRC=0
fz-app: recorded; the next boot with fz_persist=1 reinstalls whatever is missing
htop 3.5.3-1
htop 3.5.3-1-arch
USERLIST:
pacman:htop
:USERLISTEND
MODE=644
PKGCACHED=1
ACCEPT1RC=0
ACCEPT_STAGE=1 VERDICT=FAIL
[PASS] Install an Arch package with fz-app (pacman:htop): done
[PASS] The record is readable without sudo: pacman:htop
[PASS] Install a test AppImage with fz-app (as the normal user): installed fz-accept-test.AppImage
[PASS] The test AppImage copy is executable: /home/live/Applications/fz-accept-test.AppImage
[PASS] The test AppImage menu entry exists: /home/live/.local/share/applications/fz-accept-test.desktop
5
===B1END===
"""
B2 = """
===B2===
RESTORESTATE=inactive
PERSISTED=1
DEFROUTES=0
NICS=0
RESTORELOG:
2026-11-29T20:00:00Z pacman: cached packages installed offline
2026-11-29T20:00:01Z pacman:htop present
:RESTORELOGEND
htop 3.5.3-1
htop 3.5.3-1-arch
AFTERRC=0
USERLIST:
pacman:htop
:USERLISTEND
ACCEPT2RC=1
ACCEPT_STAGE=2 VERDICT=FAIL
[PASS] Home folder survived the reboot (marker file): marker from the first boot found
[PASS] Arch package htop is back after the reboot: htop 3.5.3-1
[PASS] fz-app list works for the normal user: pacman:htop
[PASS] fz-app-restore.service finished without error: success inactive
[PASS] The test AppImage and its menu entry survived the reboot: copy and menu entry present
[PASS] The test AppImage still runs (exit 0) after the reboot: exit 0
[PASS] Removed the test AppImage copy and its menu entry: removed both files
===B2END===
"""


class CycleMarkers(unittest.TestCase):
    def test_good_transcript_passes_every_marker(self):
        m = MOD.evaluate_cycle_markers(B1, B2, "htop")
        self.assertEqual(set(m), set(MOD.CYCLE_MARKER_KEYS))
        self.assertTrue(all(m.values()), [k for k, v in m.items() if not v])

    def test_each_marker_can_fail(self):
        base = (B1, B2)
        broken = {
            "cycle_b1_user_can_list": (B1.replace("pacman:htop", "fz-app: line 84: Permission denied"), B2),
            "cycle_b1_record_world_readable": (B1.replace("MODE=644", "MODE=600"), B2),
            "cycle_b1_install_ok": (B1.replace("INSTALLRC=0", "INSTALLRC=5"), B2),
            "cycle_b1_app_absent_before": (B1.replace("BEFORERC=1", "BEFORERC=0"), B2),
            "cycle_b1_package_cached": (B1.replace("PKGCACHED=1", "PKGCACHED=0"), B2),
            "cycle_b2_offline": (B1, B2.replace("DEFROUTES=0", "DEFROUTES=1")),
            "cycle_b2_restore_offline_from_cache": (B1, B2.replace("cached packages installed offline", "restored from the network")),
            "cycle_b2_app_runs_after_reboot": (B1, B2.replace("AFTERRC=0", "AFTERRC=127")),
            "cycle_b2_restore_finished": (B1, B2.replace("RESTORESTATE=inactive", "RESTORESTATE=failed")),
            "cycle_accept_appimage_installed": (B1.replace("[PASS] The test AppImage menu entry", "[FAIL] The test AppImage menu entry"), B2),
            "cycle_accept_appimage_survived": (B1, B2.replace("[PASS] The test AppImage still runs", "[FAIL] The test AppImage still runs")),
        }
        for key, (a, b) in broken.items():
            with self.subTest(key=key):
                self.assertFalse(MOD.evaluate_cycle_markers(a, b, "htop")[key])
        self.assertTrue(all(MOD.evaluate_cycle_markers(*base, "htop").values()))

    def test_empty_output_fails_everything(self):
        self.assertFalse(any(MOD.evaluate_cycle_markers("", "", "htop").values()))

    def test_windows_markers_need_both_boots(self):
        w1 = ("===B1===\n[PASS] Install the pinned 7-Zip arm64 with fz-wine-run: 600 s; installer exit 0; "
              "shared Windows files: in the image; installed program /x\n"
              "[PASS] The installed 7-Zip arm64 starts with fz-wine-run: 9 s\n===B1END===\n")
        w2 = ("===B2===\n[PASS] The installed 7-Zip arm64 still starts after the reboot: 9 s\n"
              "[PASS] Removed the test Windows prefixes and their download cache: removed 1\n===B2END===\n")
        self.assertTrue(all(MOD.evaluate_windows_markers(w1, w2).values()))
        self.assertFalse(any(MOD.evaluate_windows_markers(B1, B2).values()))
        broken = w1.replace("[PASS] The installed", "[FAIL] The installed")
        self.assertFalse(MOD.evaluate_windows_markers(broken, w2)["cycle_windows_installed"])
        broken = w1.replace("in the image", "made on this computer")
        self.assertFalse(MOD.evaluate_windows_markers(broken, w2)["cycle_windows_image_base"])
        broken = w2.replace("[PASS] The installed", "[FAIL] The installed")
        self.assertFalse(MOD.evaluate_windows_markers(w1, broken)["cycle_windows_survived"])

    def test_optional_sumatra_markers_are_required_only_when_requested(self):
        w1 = ("===B1===\n[PASS] Install the pinned 7-Zip arm64 with fz-wine-run: 600 s; installer exit 0; "
              "shared Windows files: in the image; installed program /x\n"
              "[PASS] The installed 7-Zip arm64 starts with fz-wine-run: 9 s\n"
              "[PASS] Install the pinned SumatraPDF arm64 with fz-wine-run: 20 s; installer exit 0; "
              "shared Windows files: in the image; installed program /y\n"
              "[PASS] The installed SumatraPDF arm64 starts with fz-wine-run: 3 s\n===B1END===\n")
        w2 = ("===B2===\n[PASS] The installed 7-Zip arm64 still starts after the reboot: 9 s\n"
              "[PASS] The installed SumatraPDF arm64 still starts after the reboot: 3 s\n"
              "[PASS] Removed the test Windows prefixes and their download cache: removed 2\n===B2END===\n")
        self.assertNotIn("cycle_windows_sumatra_installed", MOD.evaluate_windows_markers(w1, w2))
        self.assertTrue(all(MOD.evaluate_windows_markers(w1, w2, require_sumatra=True).values()))
        broken = w1.replace("[PASS] The installed SumatraPDF", "[FAIL] The installed SumatraPDF")
        marks = MOD.evaluate_windows_markers(broken, w2, require_sumatra=True)
        self.assertFalse(marks["cycle_windows_sumatra_installed"])
        broken = w2.replace("[PASS] The installed SumatraPDF", "[FAIL] The installed SumatraPDF")
        marks = MOD.evaluate_windows_markers(w1, broken, require_sumatra=True)
        self.assertFalse(marks["cycle_windows_sumatra_survived"])

    def test_sumatra_detection_uses_the_installer_file_name(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(MOD.has_sumatra_installer(d))
            Path(d, "7z2606-arm64.exe").write_bytes(b"")
            self.assertFalse(MOD.has_sumatra_installer(d))
            Path(d, "SumatraPDF-3.6.1-arm64-install.exe").write_bytes(b"")
            self.assertTrue(MOD.has_sumatra_installer(d))

    def test_boot_commands_wait_for_the_restore_unit_and_use_no_network_in_boot_two(self):
        joined2 = "\n".join(MOD.BOOT2)
        self.assertIn("fz-app-restore.service", joined2)
        self.assertIn("is-active", joined2)
        self.assertIn("'-nic', 'none'", Path(MOD.__file__).read_text(encoding="utf-8"))
        self.assertIn("fz-app install pacman:", "\n".join(MOD.BOOT1))


if __name__ == "__main__":
    unittest.main()
