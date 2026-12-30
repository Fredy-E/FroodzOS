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


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host")
class PersistDiskSelection(unittest.TestCase):
    UUID = "7f3c2a10-4b5d-4e6f-8a9b-0c1d2e3f4a5b"
    OTHER_UUID = "11111111-2222-3333-4444-555555555555"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-persist-sel-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.cmdline = self.tmp / "cmdline"
        self.write(self.cmdline, "BOOT_IMAGE=/vmlinuz quiet fz_persist=1\n")
        self.mounts = self.tmp / "mounts"
        self.write(self.mounts, "/dev/sdb1 /run/archiso/bootmnt vfat ro,relatime 0 0\n")
        self.lsblk_out = self.tmp / "lsblk.out"
        self.lsblk_called = self.tmp / "lsblk.called"
        self.lsblk = self.tmp / "lsblk"
        self.write(self.lsblk, '#!/bin/sh\ntouch "%s"\ncat "%s"\n' % (self.lsblk_called, self.lsblk_out))
        os.chmod(self.lsblk, 0o755)
        self.mnt = self.tmp / "persist"
        self.home = self.tmp / "home"
        (self.home / "Desktop").mkdir(parents=True)
        self.write(self.home / "Desktop/keep.txt", "x\n")
        self.env = dict(os.environ)
        self.env.pop("FZ_PERSIST_DEV", None)
        self.env.update({
            "PATH": "/usr/bin:/bin:/usr/local/bin:/usr/local/sbin",
            "FZ_CMDLINE": self.posix(self.cmdline),
            "FZ_PERSIST_MNT": self.posix(self.mnt),
            "FZ_PERSIST_DRY": "1",
            "FZ_PERSIST_USER": "liveuser",
            "FZ_PERSIST_HOME": self.posix(self.home),
            "FZ_PERSIST_MOUNTS": self.posix(self.mounts),
            "FZ_PERSIST_LSBLK": self.posix(self.lsblk),
            "FZ_PERSIST_WAIT": "0",
        })

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="\n") as f:
            f.write(text)

    @staticmethod
    def posix(p):
        return Path(p).resolve().as_posix()

    @staticmethod
    def line(name, pkname="", label="", uuid=""):
        return 'NAME="%s" PKNAME="%s" LABEL="%s" UUID="%s"' % (name, pkname, label, uuid)

    def set_lsblk(self, *lines):
        self.write(self.lsblk_out, "\n".join(lines) + "\n")

    def run_persist(self, cmdline=None, extra=None):
        if cmdline is not None:
            self.write(self.cmdline, cmdline)
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([SH, str(PERSIST)], capture_output=True, text=True, env=env, timeout=120)

    def run_check(self, dev, cmdline=None, extra=None):
        if cmdline is not None:
            self.write(self.cmdline, cmdline)
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([SH, str(PERSIST), "--check-device", dev], capture_output=True, text=True,
                              env=env, timeout=120)

    def assert_mounted(self, r, dev):
        self.assertEqual(r.returncode, 0, r.stderr)
        line = "DRY mount -o noatime,commit=30,errors=remount-ro %s %s" % (dev, self.posix(self.mnt))
        self.assertIn(line, r.stdout)

    def assert_refused(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("RAM-only", r.stdout)
        self.assertNotIn("DRY mount", r.stdout)

    def test_r1_boot_disk_partition_wins_whether_other_disk_is_first_or_last(self):
        boot = self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID)
        other = self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.UUID)
        disks = (self.line("/dev/sdb", "", "", ""), self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""))
        for order in ((other, boot), (boot, other)):
            with self.subTest(order=order):
                self.set_lsblk(*(disks + order))
                r = self.run_persist()
                self.assert_mounted(r, "/dev/sdb2")
                self.assertNotIn("/dev/sdc1", r.stdout)

    def test_r2_partition_only_on_another_disk_is_ignored(self):
        self.set_lsblk(
            self.line("/dev/sdb", "", "", ""),
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdc", "", "", ""),
            self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_persist()
        self.assert_refused(r)
        self.assertIn("another disk", r.stdout)
        self.assertIn("/dev/sdc1", r.stdout)
        self.assertIn("not on the boot disk sdb", r.stdout)

    def test_r3_uuid_option_accepts_exactly_one_match_on_another_disk(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.UUID),
            self.line("/dev/sdd1", "sdd", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_persist(cmdline="BOOT_IMAGE=/vmlinuz fz_persist=1 fz_persist_uuid=%s\n" % self.UUID)
        self.assert_mounted(r, "/dev/sdc1")
        self.assertNotIn("/dev/sdd1", r.stdout)

    def test_r3_uuid_option_refuses_zero_matches(self):
        for lines in (
            (self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),),
            (self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
             self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.OTHER_UUID)),
        ):
            with self.subTest(lines=lines):
                self.set_lsblk(*lines)
                r = self.run_persist(cmdline="BOOT_IMAGE=/vmlinuz fz_persist=1 fz_persist_uuid=%s\n" % self.UUID)
                self.assert_refused(r)
                self.assertIn("no partition labelled FROODZ_PERSIST", r.stdout)
                self.assertIn("fz_persist_uuid", r.stdout)

    def test_r3_uuid_option_refuses_two_matches(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.UUID),
            self.line("/dev/sdd1", "sdd", "FROODZ_PERSIST", self.UUID),
        )
        r = self.run_persist(cmdline="BOOT_IMAGE=/vmlinuz fz_persist=1 fz_persist_uuid=%s\n" % self.UUID)
        self.assert_refused(r)
        self.assertIn("matches 2 partitions", r.stdout)

    def test_r3_malformed_uuid_is_rejected_without_running_a_command(self):
        marker = self.tmp / "injected"
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.UUID),
        )
        bad_values = ("", "xyz", "not-a-uuid", "1234;touch", "abc_def", "-----", "-abc", "abc-",
                      "$(touch${IFS}%s)" % self.posix(marker), "a" * 65)
        for value in bad_values:
            with self.subTest(value=value):
                self.lsblk_called.unlink(missing_ok=True)
                r = self.run_persist(cmdline="BOOT_IMAGE=/vmlinuz fz_persist=1 fz_persist_uuid=%s\n" % value)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("malformed fz_persist_uuid", r.stdout)
                self.assertIn("RAM-only", r.stdout)
                self.assertNotIn("DRY mount", r.stdout)
                self.assertFalse(self.lsblk_called.exists(), "lsblk ran for a malformed UUID")
                self.assertFalse(marker.exists())

    def test_r4_missing_bootmnt_fails_closed(self):
        self.write(self.mounts, "/dev/sdb2 / ext4 rw 0 0\n")
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_persist()
        self.assert_refused(r)
        self.assertIn("boot medium is not mounted", r.stdout)

    def test_r4_bootmnt_source_that_is_not_a_block_device_fails_closed(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        for src in ("tmpfs", "/dev/null", "/dev/not-a-block"):
            with self.subTest(src=src):
                self.write(self.mounts, "%s /run/archiso/bootmnt vfat ro 0 0\n" % src)
                r = self.run_persist()
                self.assert_refused(r)
                self.assertIn("not a block device", r.stdout)

    def test_r5_nvme_parent_disk_uses_pkname_not_name_cutting(self):
        self.write(self.mounts, "/dev/nvme0n1p1 /run/archiso/bootmnt vfat ro 0 0\n")
        self.set_lsblk(
            self.line("/dev/sda1", "sda", "FROODZ_PERSIST", self.OTHER_UUID),
            self.line("/dev/nvme0n1p1", "nvme0n1", "KESTREL_A64", ""),
            self.line("/dev/nvme1n1p1", "nvme1n1", "FROODZ_PERSIST", self.UUID),
            self.line("/dev/nvme0n1p2", "nvme0n1", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_persist()
        self.assert_mounted(r, "/dev/nvme0n1p2")
        self.assertNotIn("/dev/nvme1n1p1", r.stdout)
        self.assertNotIn("/dev/sda1", r.stdout)

    def test_r5_pkname_decides_not_device_name_cutting(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "diskA", "KESTREL_A64", ""),
            self.line("/dev/diskA9", "diskA", "FROODZ_PERSIST", self.UUID),
            self.line("/dev/sdb2", "diskB", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_persist()
        self.assert_mounted(r, "/dev/diskA9")
        self.assertNotIn("/dev/sdb2", r.stdout)

    def test_r5_unpartitioned_disk_is_its_own_parent_and_is_not_matched_by_empty_pkname(self):
        self.set_lsblk(
            self.line("/dev/sdb", "", "", ""),
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdc", "", "FROODZ_PERSIST", self.OTHER_UUID),
            self.line("/dev/sdd", "", "", ""),
        )
        r = self.run_persist()
        self.assert_refused(r)
        self.assertIn("another disk", r.stdout)
        self.assertIn("device /dev/sdc labelled FROODZ_PERSIST is on disk sdc, not on the boot disk sdb", r.stdout)

    def test_r5_unpartitioned_boot_disk_uses_its_own_name_as_parent(self):
        self.write(self.mounts, "/dev/sdb /run/archiso/bootmnt vfat ro 0 0\n")
        self.set_lsblk(
            self.line("/dev/sdb", "", "KESTREL_A64", ""),
            self.line("/dev/sdb1", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
            self.line("/dev/sdc", "", "FROODZ_PERSIST", self.UUID),
        )
        r = self.run_persist()
        self.assert_mounted(r, "/dev/sdb1")
        self.assertNotIn("/dev/sdc", r.stdout)

    def test_check_device_refuses_a_labelled_partition_on_another_disk_without_mounting(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
            self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.UUID),
        )
        r = self.run_check("/dev/sdc1")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("found FROODZ_PERSIST on another disk", r.stdout)
        self.assertIn("device /dev/sdc1 labelled FROODZ_PERSIST is on disk sdc, not on the boot disk sdb", r.stdout)
        self.assertIn("refusing, session stays RAM-only", r.stdout)
        self.assertNotIn("DRY mount", r.stdout)
        self.assertNotIn("/dev/sdb2", r.stdout)

    def test_check_device_accepts_the_partition_on_the_boot_disk_without_mounting(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
            self.line("/dev/sdc1", "sdc", "FROODZ_PERSIST", self.UUID),
            self.line("/dev/sdb", "", "", ""),
        )
        r = self.run_check("/dev/sdb2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("device /dev/sdb2 would be accepted", r.stdout)
        self.assertIn("on the boot disk sdb", r.stdout)
        self.assertNotIn("DRY mount", r.stdout)
        self.assertNotIn("refusing", r.stdout)
        self.assertNotIn("/dev/sdc1", r.stdout)

    def test_check_device_ignores_the_dev_override_and_refuses_an_unlabelled_device(self):
        self.set_lsblk(
            self.line("/dev/sdb1", "sdb", "KESTREL_A64", ""),
            self.line("/dev/sdb2", "sdb", "FROODZ_PERSIST", self.OTHER_UUID),
        )
        r = self.run_check("/dev/sdb2", extra={"FZ_PERSIST_DEV": "/dev/sdc9"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("would be accepted", r.stdout)
        r = self.run_check("/dev/sdc9")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("no partition labelled FROODZ_PERSIST", r.stdout)
        self.assertNotIn("DRY mount", r.stdout)

    def test_check_device_needs_the_flag_and_a_device_path(self):
        r = self.run_check("/dev/sdb2", cmdline="BOOT_IMAGE=/vmlinuz quiet\n")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("fz_persist=1 is not on the kernel command line", r.stdout)
        r = subprocess.run([SH, str(PERSIST), "--check-device"], capture_output=True, text=True,
                           env=self.env, timeout=120)
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage: fz-persist", r.stderr)


if __name__ == "__main__":
    unittest.main()
