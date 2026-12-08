"""Tests for fz-persist: dry runs only, no mounting, no root, no partition."""
# SPDX-License-Identifier: GPL-2.0-or-later
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERSIST = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-persist"
SH = shutil.which("sh")


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host (CI Windows runners have a sh that behaves differently)")
class PersistDryRun(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-persist-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.cmdline = self.tmp / "cmdline"
        self.write(self.cmdline, "BOOT_IMAGE=/vmlinuz quiet fz_persist=1\n")
        self.dev = self.tmp / "FROODZ_PERSIST"
        self.write(self.dev, "")
        self.mnt = self.tmp / "persist"
        self.home = self.tmp / "home"
        (self.home / "Desktop").mkdir(parents=True)
        self.write(self.home / "Desktop/keep.txt", "x\n")
        self.env = dict(os.environ)
        self.env.update({
            "PATH": "/usr/bin:/bin:/usr/local/bin:/usr/local/sbin",
            "FZ_CMDLINE": self.posix(self.cmdline),
            "FZ_PERSIST_DEV": self.posix(self.dev),
            "FZ_PERSIST_MNT": self.posix(self.mnt),
            "FZ_PERSIST_DRY": "1",
            "FZ_PERSIST_USER": "liveuser",
            "FZ_PERSIST_HOME": self.posix(self.home),
        })

    @staticmethod
    def write(path, text):
        with open(path, "w", newline="\n") as f:
            f.write(text)

    @staticmethod
    def posix(p):
        return Path(p).resolve().as_posix()

    def run_persist(self, env=None):
        return subprocess.run([SH, str(PERSIST)], capture_output=True, text=True,
                              env=env or self.env, timeout=120)

    def test_dry_run_keeps_the_old_binds_and_adds_the_new_ones(self):
        r = self.run_persist()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        m = self.posix(self.mnt)
        d = self.posix(self.dev)
        h = self.posix(self.home)
        self.assertIn("DRY mount -o noatime,commit=30,errors=remount-ro %s %s" % (d, m), out)
        self.assertIn("DRY mkdir -p %s/home/liveuser" % m, out)
        self.assertIn("DRY mount --bind %s/home/liveuser %s" % (m, h), out)
        self.assertIn("home of liveuser is persistent (%s/home/liveuser)" % m, out)
        self.assertIn("DRY mount --bind %s/backlight /var/lib/systemd/backlight" % m, out)
        self.assertIn("screen brightness is persistent", out)
        self.assertIn("DRY mount --bind %s/nm-connections /etc/NetworkManager/system-connections" % m, out)
        self.assertIn("saved Wi-Fi profiles are persistent", out)
        self.assertIn("DRY mount --bind %s/waydroid /var/lib/waydroid" % m, out)
        self.assertIn("Waydroid data is persistent", out)
        self.assertIn("DRY mount --bind %s/flatpak /var/lib/flatpak" % m, out)
        self.assertIn("Flatpak apps are persistent", out)
        self.assertIn("DRY mount --bind %s/pacman-pkg /var/cache/pacman/pkg" % m, out)
        self.assertIn("downloaded pacman packages are persistent", out)
        self.assertIn("DRY mount --bind %s/nix /nix" % m, out)
        self.assertIn("the Nix store is persistent", out)
        self.assertIn("DRY mkdir -p %s/apps %s/stratum" % (m, m), out)
        self.assertEqual(out.count("DRY mount --bind"), 7)

    def test_dry_run_does_not_copy_or_mount_anything(self):
        r = self.run_persist()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.mnt / "home").exists())
        self.assertEqual((self.home / "Desktop/keep.txt").read_text(encoding="utf-8"), "x\n")

    def test_without_the_flag_it_exits_zero_silently(self):
        self.write(self.cmdline, "BOOT_IMAGE=/vmlinuz quiet splash\n")
        r = self.run_persist()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_without_a_readable_cmdline_it_exits_zero(self):
        env = dict(self.env)
        env.pop("FZ_CMDLINE")
        r = self.run_persist(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
