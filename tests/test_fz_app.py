"""Tests for fz-app (persistent software): fake package managers only, no root, no network, nothing is installed."""
# SPDX-License-Identifier: GPL-2.0-or-later
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
APP = OVERLAY / "usr/local/sbin/fz-app"
SERVICE = OVERLAY / "etc/systemd/system/fz-app-restore.service"
SH = shutil.which("sh")

PACMAN = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_DIR/pacman.log"
case "$1" in
  -Q) [ -f "$FAKE_DIR/installed/$2" ] && exit 0; exit 1 ;;
  -U) for a in "$@"; do case "$a" in -*) ;; *) b=${a##*/}; n=${b%%-[0-9]*}; : > "$FAKE_DIR/installed/$n" ;; esac; done
      exit 0 ;;
  -S) for a in "$@"; do
        case "$a" in -*) ;; *) [ -f "$FAKE_DIR/fail/$a" ] && exit 1 ;; esac
      done
      exit 0 ;;
esac
exit 0
"""

FLATPAK = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_DIR/flatpak.log"
case "$1" in
  info) [ -f "$FAKE_DIR/finstalled/$2" ] && exit 0; exit 1 ;;
  install) for a in "$@"; do
             case "$a" in -*) ;; flathub) ;; *) [ -f "$FAKE_DIR/ffail/$a" ] && exit 1 ;; esac
           done
           exit 0 ;;
esac
exit 0
"""

SUDO = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_DIR/sudo.log"
exec "$@"
"""


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host (CI Windows runners have a sh that behaves differently)")
class App(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-app-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.persist = self.tmp / "persist"
        (self.persist / "apps").mkdir(parents=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.fake = self.tmp / "fake"
        for d in ("installed", "fail", "finstalled", "ffail"):
            (self.fake / d).mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.script(self.bin / "pacman", PACMAN)
        self.script(self.bin / "flatpak", FLATPAK)
        self.script(self.bin / "sudo", SUDO)
        self.env = dict(os.environ)
        self.env.update({
            "PATH": self.shpath(self.bin) + ":/usr/bin:/bin:/usr/local/bin:/usr/local/sbin",
            "HOME": self.posix(self.home),
            "TMPDIR": self.posix(self.tmp),
            "FZ_PERSIST_MNT": self.posix(self.persist),
            "FZ_APP_HOME": self.posix(self.home),
            "FZ_APP_PACMAN": self.posix(self.bin / "pacman"),
            "FZ_APP_FLATPAK": self.posix(self.bin / "flatpak"),
            "FAKE_DIR": self.posix(self.fake),
        })
        self.env.pop("FZ_APP_DRY", None)
        self.env.pop("FZ_APP_FORCE_PERSISTENT", None)
        self.env.pop("FZ_APP_PACMAN_ARGS", None)

    @staticmethod
    def posix(p):
        return Path(p).resolve().as_posix()

    @staticmethod
    def shpath(p):
        s = Path(p).resolve().as_posix()
        if os.name == "nt" and len(s) > 1 and s[1] == ":":
            return "/" + s[0].lower() + s[2:]
        return s

    @staticmethod
    def script(path, text):
        with open(path, "w", newline="\n") as f:
            f.write(text)
        os.chmod(path, 0o755)

    @staticmethod
    def write(path, text):
        with open(path, "w", newline="\n") as f:
            f.write(text)

    def run_app(self, *args, extra=None):
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([SH, str(APP), *args], capture_output=True, text=True, env=env, timeout=120)

    def records(self, kind):
        f = self.persist / "apps" / (kind + ".list")
        return f.read_text(encoding="utf-8").split() if f.exists() else []

    def log(self, name):
        f = self.fake / (name + ".log")
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def test_install_records_and_is_sorted_unique(self):
        r = self.run_app("install", "pacman:zsh", "pacman:htop", "flatpak:org.mozilla.firefox",
                         extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.records("pacman"), ["htop", "zsh"])
        self.assertEqual(self.records("flatpak"), ["org.mozilla.firefox"])
        self.assertIn("-S --needed --noconfirm --assume-installed vulkan-driver zsh htop", self.log("pacman"))
        self.assertIn("install --noninteractive flathub org.mozilla.firefox", self.log("flatpak"))
        r = self.run_app("install", "pacman:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.records("pacman"), ["htop", "zsh"])

    def test_records_are_world_readable_even_under_a_strict_umask(self):
        # Seen on the laptop (dev.13): under sudo the umask was 077, "fz-app list" as the normal user got "Permission denied".
        env = dict(self.env)
        env["FZ_APP_FORCE_PERSISTENT"] = "1"
        r = subprocess.run([SH, "-c", 'umask 077; app=$1; shift; exec sh "$app" "$@"', "x", str(APP),
                            "install", "pacman:htop", "flatpak:org.gnome.Calculator"],
                           capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        for kind in ("pacman", "flatpak"):
            mode = (self.persist / "apps" / (kind + ".list")).stat().st_mode & 0o777
            self.assertEqual(mode & 0o044, 0o044, "%s.list mode %o" % (kind, mode))
        self.assertIn("also downloads its runtime", r.stdout)
        r = subprocess.run([SH, "-c", 'umask 077; app=$1; shift; exec sh "$app" "$@"', "x", str(APP),
                            "remove", "pacman:htop"],
                           capture_output=True, text=True, env=env, timeout=120)
        mode = (self.persist / "apps" / "pacman.list").stat().st_mode & 0o777
        self.assertEqual(mode & 0o044, 0o044, "after remove: mode %o" % mode)

    def test_flatpak_repo_fsync_is_turned_off_once(self):
        # A USB stick does about 40 synced small files per second; ostree fsyncs every object (35 minutes for one runtime).
        repo = self.tmp / "flatpakrepo"
        repo.mkdir()
        cfg = repo / "config"
        cfg.write_text('[core]\nrepo_version=1\nmode=bare-user-only\n[remote "flathub"]\nurl=https://dl.flathub.org/repo/\n',
                       encoding="utf-8", newline="\n")
        extra = {"FZ_APP_FORCE_PERSISTENT": "1", "FZ_APP_FLATPAK_REPO": self.posix(repo)}
        for _ in range(2):
            r = self.run_app("install", "flatpak:org.gnome.Calculator", extra=extra)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        text = cfg.read_text(encoding="utf-8")
        self.assertEqual(text.count("fsync=false"), 1, text)
        self.assertIn("[core]\nfsync=false\n", text)
        self.assertIn("remotes", self.log("flatpak"))
        # dry run does not touch the config
        cfg.write_text("[core]\nrepo_version=1\n", encoding="utf-8", newline="\n")
        r = self.run_app("install", "flatpak:org.gnome.Calculator", extra=dict(extra, FZ_APP_DRY="1"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("fsync", cfg.read_text(encoding="utf-8"))

    def test_install_uses_sudo_only_when_not_root(self):
        if hasattr(os, "getuid") and os.getuid() == 0:
            self.skipTest("running as root")
        r = self.run_app("install", "pacman:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("pacman -S --needed --noconfirm --assume-installed vulkan-driver htop", self.log("sudo"))

    def test_install_refused_when_not_persistent(self):
        r = self.run_app("install", "pacman:htop")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("not persistent", r.stderr)
        self.assertEqual(self.records("pacman"), [])
        self.assertEqual(self.log("pacman"), "")

    def test_install_ram_is_session_only(self):
        r = self.run_app("install", "--ram", "pacman:htop")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("lost at power-off", r.stdout)
        self.assertEqual(self.records("pacman"), [])
        self.assertIn("-S --needed --noconfirm --assume-installed vulkan-driver htop", self.log("pacman"))

    def test_install_failure_is_exit_5_and_not_recorded(self):
        self.write(self.fake / "fail/htop", "")
        r = self.run_app("install", "pacman:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertEqual(self.records("pacman"), [])

    def test_dry_run_prints_commands_without_installing(self):
        r = self.run_app("install", "pacman:htop",
                         extra={"FZ_APP_FORCE_PERSISTENT": "1", "FZ_APP_DRY": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY ", r.stdout)
        self.assertIn("-S --needed --noconfirm --assume-installed vulkan-driver htop", r.stdout)
        self.assertIn("dry run", r.stdout)
        self.assertEqual(self.records("pacman"), [])
        self.assertEqual(self.log("pacman"), "")

    def test_usage_and_bad_specs(self):
        self.assertEqual(self.run_app().returncode, 2)
        self.assertEqual(self.run_app("bogus").returncode, 2)
        self.assertEqual(self.run_app("install", "htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"}).returncode, 2)
        self.assertEqual(self.run_app("install", "pacman:", extra={"FZ_APP_FORCE_PERSISTENT": "1"}).returncode, 2)
        self.assertEqual(self.run_app("remove", "dnf:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"}).returncode, 2)

    def test_status_and_list(self):
        self.write(self.persist / "apps/pacman.list", "htop\nzsh\n")
        self.write(self.persist / "apps/flatpak.list", "org.mozilla.firefox\n")
        r = self.run_app("status", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("persistent: yes", r.stdout)
        self.assertIn("bound:", r.stdout)
        self.assertIn("apps: 3 recorded (pacman 2, flatpak 1)", r.stdout)
        r = self.run_app("status")
        self.assertIn("persistent: no", r.stdout)
        r = self.run_app("list")
        self.assertEqual(r.returncode, 0)
        self.assertIn("pacman:htop", r.stdout)
        self.assertIn("pacman:zsh", r.stdout)
        self.assertIn("flatpak:org.mozilla.firefox", r.stdout)

    def test_remove_uninstalls_and_unrecords(self):
        self.write(self.persist / "apps/pacman.list", "htop\nzsh\n")
        r = self.run_app("remove", "pacman:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.records("pacman"), ["zsh"])
        self.assertIn("-R --noconfirm htop", self.log("pacman"))
        r = self.run_app("remove", "pacman:htop", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 3)

    def test_restore_only_missing_and_continues_after_a_failure(self):
        self.write(self.persist / "apps/pacman.list", "alpha\nbeta\ngamma\n")
        self.write(self.persist / "apps/flatpak.list", "org.example.App\n")
        self.write(self.fake / "installed/alpha", "")
        self.write(self.fake / "fail/beta", "")
        cache = self.persist / "pacman-pkg"
        cache.mkdir()
        for n in ("gamma-0.9-1-aarch64.pkg.tar.zst", "gamma-1.0-1-aarch64.pkg.tar.zst", "gamma-1.0-1-aarch64.pkg.tar.zst.sig"):
            self.write(cache / n, "x")
        r = self.run_app("restore", extra={"FZ_APP_FORCE_PERSISTENT": "1", "FZ_APP_NET": "up"})
        self.assertEqual(r.returncode, 6, r.stderr + r.stdout)
        pac = self.log("pacman")
        self.assertIn("-Q alpha", pac)
        self.assertIn("-U --needed --noconfirm --noprogressbar --assume-installed vulkan-driver", pac)
        self.assertIn("gamma-1.0-1-aarch64.pkg.tar.zst", pac)
        self.assertNotIn("gamma-0.9-1", pac)
        self.assertNotIn(".sig", pac)
        self.assertIn("-Sy --noconfirm", pac)
        self.assertIn("--cachedir " + self.posix(self.persist / "pacman-pkg") + " --assume-installed vulkan-driver beta", pac)
        self.assertNotIn("vulkan-driver alpha", pac)
        self.assertNotIn("vulkan-driver gamma", pac)
        self.assertIn("install --noninteractive flathub org.example.App", self.log("flatpak"))
        self.assertIn("restored 3 of 4 recorded apps", r.stdout)
        lines = (self.persist / "apps/restore.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(any("cached packages installed offline" in l for l in lines))
        self.assertTrue(any("pacman:alpha present" in l for l in lines))
        self.assertTrue(any("pacman:beta FAILED" in l for l in lines))
        self.assertTrue(any("pacman:gamma present" in l for l in lines))
        self.assertTrue(any("flatpak:org.example.App restored" in l for l in lines))

    def test_restore_offline_without_network_or_cache_fails_only_that_app(self):
        self.write(self.persist / "apps/pacman.list", "delta\n")
        r = self.run_app("restore", "--quiet", extra={"FZ_APP_FORCE_PERSISTENT": "1", "FZ_APP_NET": "down"})
        self.assertEqual(r.returncode, 6, r.stderr + r.stdout)
        self.assertNotIn("-Sy", self.log("pacman"))
        lines = (self.persist / "apps/restore.log").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("pacman:delta FAILED" in l for l in lines))

    def test_restore_quiet_is_silent_and_not_persistent_does_nothing(self):
        self.write(self.persist / "apps/pacman.list", "alpha\n")
        self.write(self.fake / "installed/alpha", "")
        r = self.run_app("restore")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log("pacman"), "")
        r = self.run_app("restore", "--quiet", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_restore_log_is_trimmed_to_200_lines(self):
        log = self.persist / "apps/restore.log"
        self.write(log, "".join("old line %d\n" % i for i in range(250)))
        self.write(self.persist / "apps/pacman.list", "alpha\n")
        self.write(self.fake / "installed/alpha", "")
        r = self.run_app("restore", "--quiet", extra={"FZ_APP_FORCE_PERSISTENT": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 200)
        self.assertTrue(lines[-1].endswith("pacman:alpha present"))
        self.assertEqual(lines[0], "old line 51")

    def test_appimage_rejects_a_non_elf_file(self):
        src = self.tmp / "NotAnApp.AppImage"
        self.write(src, "just a shell script\n")
        r = self.run_app("appimage", self.posix(src))
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("not an ELF", r.stderr)
        self.assertFalse((self.home / "Applications/NotAnApp.AppImage").exists())

    def test_appimage_installs_elf_without_running_it(self):
        marker = self.tmp / "EXECUTED"
        src = self.tmp / "Tool.AppImage"
        payload = b"\x7fELF\x02\x01\x01\x00" + b"#!/bin/sh\ntouch " + self.posix(marker).encode() + b"\n"
        src.write_bytes(payload)
        r = self.run_app("appimage", self.posix(src))
        self.assertEqual(r.returncode, 0, r.stderr)
        dest = self.home / "Applications/Tool.AppImage"
        self.assertEqual(dest.read_bytes(), payload)
        desk = self.home / ".local/share/applications/Tool.desktop"
        text = desk.read_text(encoding="utf-8")
        self.assertIn("[Desktop Entry]", text)
        self.assertIn("Name=Tool", text)
        self.assertIn("Exec=" + self.posix(dest), text)
        if os.name != "nt":
            self.assertTrue(os.stat(dest).st_mode & 0o111)
        self.assertFalse(marker.exists())
        self.assertFalse((self.home / "Applications/EXECUTED").exists())


class UnitFile(unittest.TestCase):
    def test_restore_unit_keys(self):
        text = SERVICE.read_text(encoding="utf-8")
        for line in ("Type=oneshot", "After=fz-persist.service network-online.target",
                     "Wants=network-online.target", "ConditionKernelCommandLine=fz_persist=1",
                     "ExecStart=/usr/local/sbin/fz-app restore --quiet", "TimeoutStartSec=900",
                     "Nice=10", "WantedBy=multi-user.target"):
            self.assertIn(line, text)
        self.assertNotIn("Before=display-manager", text)


if __name__ == "__main__":
    unittest.main()
