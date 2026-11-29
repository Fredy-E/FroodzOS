"""Tests for fz-addon (optional extras): dry runs only, no package manager, no root, no network."""
import subprocess
import sys
import unittest
from pathlib import Path

ADDON = Path(__file__).resolve().parents[1] / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-addon"


def run(*args, stdin=""):
    return subprocess.run(["sh", str(ADDON), *args], capture_output=True, text=True, input=stdin)


@unittest.skipIf(sys.platform == "win32", "needs a POSIX sh and id")
class Addon(unittest.TestCase):
    def test_list_names_every_addon(self):
        r = run("list")
        self.assertEqual(r.returncode, 0)
        for n in ("cosmic", "debian", "nix", "distrobox"):
            self.assertIn(n, r.stdout)

    def test_usage_and_unknown(self):
        self.assertEqual(run().returncode, 2)
        self.assertEqual(run("bogus").returncode, 2)
        self.assertEqual(run("info", "nope").returncode, 3)
        self.assertEqual(run("install", "nope", "--dry-run", "--yes").returncode, 3)

    def test_cosmic_dry_run_assumes_the_vulkan_virtual(self):
        r = run("install", "cosmic", "--dry-run", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY pacman -S --needed --noconfirm --assume-installed vulkan-driver", r.stdout)
        self.assertNotIn("greeter", r.stdout)

    def test_debian_dry_run_uses_debootstrap_arm64(self):
        r = run("install", "debian", "--dry-run", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("debootstrap --arch=arm64 --variant=minbase trixie", r.stdout)

    def test_needs_confirmation(self):
        r = run("install", "nix", "--dry-run", stdin="")
        self.assertEqual(r.returncode, 4)
        r = run("install", "nix", "--dry-run", stdin="y\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY pacman -S --needed --noconfirm nix", r.stdout)

    def test_enter_without_container_fails_cleanly(self):
        self.assertEqual(run("enter", "debian").returncode, 5)
        self.assertEqual(run("enter", "nix").returncode, 2)


if __name__ == "__main__":
    unittest.main()
