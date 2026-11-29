"""Tests for fz-wine-run and the Microsoft web-app launcher; they need neither Wine nor bubblewrap."""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

OVERLAY = Path(__file__).resolve().parents[1] / "builder/public-image/rootfs-overlay"
RUN = OVERLAY / "usr/local/bin/fz-wine-run"
WEB = OVERLAY / "usr/local/bin/fz-webapp"
DESK = OVERLAY / "usr/share/applications/fz-open-windows.desktop"


def load():
    loader = importlib.machinery.SourceFileLoader("fz_wine_run", str(RUN))
    spec = importlib.util.spec_from_loader("fz_wine_run", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def make_fake_wine(d):
    d = Path(d)
    for n in ("wine", "wineboot", "wineserver"):
        p = d / n
        p.write_text('#!/bin/sh\necho "$0 $*" >> "$FZ_FAKE_LOG"\nexit ${FZ_FAKE_EXIT:-0}\n')
        p.chmod(0o755)
    return str(d / "wine")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        (self.home / "apps").mkdir(parents=True)
        self.wine = make_fake_wine(self.tmp.name)
        self.fakelog = Path(self.tmp.name) / "fake.log"
        self.env = dict(os.environ, HOME=str(self.home), FZ_FAKE_LOG=str(self.fakelog), PATH="/usr/bin:/bin")
        self.env.pop("WAYLAND_DISPLAY", None)
        self.env.pop("DISPLAY", None)
        self.exe = self.home / "apps/Tool.EXE"
        self.exe.write_bytes(b"MZ")

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, *args, env=None):
        return subprocess.run([sys.executable, str(RUN), "--wine", self.wine, *args], env=env or self.env,
                              capture_output=True, text=True, input="")

    def dry(self, *args, path=None):
        r = self.run_it("--dry-run", "--sandbox", "none", *args, str(path or self.exe))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


@unittest.skipIf(sys.platform == "win32", "the launcher needs a POSIX host (geteuid, bubblewrap paths)")
class WineRun(Fixture):
    def test_extension_dispatch(self):
        for name, tail in (("a.exe", ["{f}"]), ("a.msi", ["msiexec", "/i", "{f}"]), ("a.lnk", ["start", "/unix", "{f}"]),
                           ("a.bat", ["cmd", "/c", "{f}"]), ("a.CMD", ["cmd", "/c", "{f}"])):
            p = self.home / "apps" / name
            p.write_bytes(b"x")
            argv = self.dry(path=p)["argv"]
            self.assertEqual(argv[1:], [t.replace("{f}", os.path.realpath(p)) for t in tail], name)

    def test_unsupported_and_missing(self):
        t = self.home / "apps/a.txt"
        t.write_text("x")
        self.assertEqual(self.run_it("--sandbox", "none", str(t)).returncode, 3)
        self.assertEqual(self.run_it("--sandbox", "none", str(self.home / "nope.exe")).returncode, 3)

    def test_usage(self):
        self.assertEqual(self.run_it().returncode, 2)
        self.assertEqual(self.run_it("--bogus", "x.exe").returncode, 2)
        self.assertEqual(self.run_it("--sandbox", "firejail", str(self.exe)).returncode, 2)

    def test_prefix_is_stable_and_private(self):
        a = self.dry()["prefix"]
        self.assertEqual(a, self.dry()["prefix"])
        self.assertRegex(os.path.basename(a), r"^tool-[0-9a-f]{12}$")
        self.assertTrue(a.startswith(str(self.home / ".local/share/fz-wine/prefixes")))
        other = self.home / "apps2"
        other.mkdir()
        (other / "Tool.EXE").write_bytes(b"MZ")
        self.assertNotEqual(a, self.dry(path=other / "Tool.EXE")["prefix"])
        self.assertTrue(os.path.basename(self.dry("--prefix", "My App!")["prefix"]).startswith("my-app-"))

    def test_dry_run_creates_nothing(self):
        self.dry()
        self.assertFalse((self.home / ".local").exists())

    def test_downloads_refused_without_confirm(self):
        d = self.home / "Downloads"
        d.mkdir()
        p = d / "setup.exe"
        p.write_bytes(b"MZ")
        self.assertEqual(self.run_it("--sandbox", "none", str(p)).returncode, 4)
        self.assertEqual(self.run_it("--sandbox", "none", "--confirm", "--no-gui", str(p)).returncode, 4)  # stdin empty = no
        self.assertEqual(self.run_it("--sandbox", "none", "--confirm", "--yes", str(p)).returncode, 0)

    def test_real_run_logs_and_passes_exit(self):
        env = dict(self.env, FZ_FAKE_EXIT="0")
        r = self.run_it("--sandbox", "none", str(self.exe), "-x", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        runs = (self.home / ".local/state/fz-wine/runs.jsonl").read_text().splitlines()
        rec = json.loads(runs[-1])
        self.assertEqual(rec["exit"], 0)
        self.assertTrue(os.path.isfile(rec["log"]))
        self.assertEqual(stat.S_IMODE(os.stat(rec["prefix"]).st_mode), 0o700)
        self.assertTrue(os.path.exists(os.path.join(rec["prefix"], ".fz-prefix-ok")))
        calls = self.fakelog.read_text()
        self.assertIn("wineboot -i", calls)
        self.assertIn("-x", calls)
        self.assertIn("wineserver -k", calls)
        env["FZ_FAKE_EXIT"] = "7"
        self.assertEqual(self.run_it("--sandbox", "none", str(self.exe), env=env).returncode, 7)

    def test_prefix_failure_is_exit_5(self):
        env = dict(self.env, FZ_FAKE_EXIT="1")
        self.assertEqual(self.run_it("--sandbox", "none", str(self.exe), env=env).returncode, 5)

    def test_addons_and_debug_env(self):
        e = self.dry()["env"]
        self.assertEqual(e["WINEDLLOVERRIDES"], "mscoree,mshtml=;winemenubuilder.exe=d")
        self.assertEqual(e["WINEDEBUG"], "fixme-all,err+all")
        e = self.dry("--install-addons", "--debug")["env"]
        self.assertEqual(e["WINEDLLOVERRIDES"], "winemenubuilder.exe=d")
        self.assertIn("+seh,+loaddll", e["WINEDEBUG"])

    def test_bwrap_command_line(self):
        fake = Path(self.tmp.name) / "bin"
        fake.mkdir()
        (fake / "bwrap").write_text("#!/bin/sh\nexit 0\n")
        (fake / "bwrap").chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":/usr/bin:/bin")
        r = subprocess.run([sys.executable, str(RUN), "--wine", self.wine, "--dry-run", str(self.exe)], env=env,
                           capture_output=True, text=True)
        a = json.loads(r.stdout)["argv"]
        self.assertEqual(a[0], "bwrap")
        for opt in ("--unshare-all", "--share-net", "--die-with-parent", "--clearenv", "--new-session"):
            self.assertIn(opt, a)
        self.assertEqual(a[-1], os.path.realpath(self.exe))
        r = subprocess.run([sys.executable, str(RUN), "--wine", self.wine, "--dry-run", "--no-network", str(self.exe)],
                           env=env, capture_output=True, text=True)
        self.assertNotIn("--share-net", json.loads(r.stdout)["argv"])
        r = subprocess.run([sys.executable, str(RUN), "--wine", self.wine, "--dry-run", str(self.exe)],
                           env=dict(self.env, PATH="/nonexistent"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 6)

    def test_root_refused(self):
        mod = load()
        mod.os.geteuid = lambda: 0
        with self.assertRaises(SystemExit) as cm:
            mod.main(["--sandbox", "none", str(self.exe)])
        self.assertEqual(cm.exception.code, 4)

    def test_explain_runs_nothing(self):
        r = self.run_it("--explain", "--sandbox", "none", str(self.exe))
        self.assertEqual(r.returncode, 0)
        self.assertIn("Sandbox:", r.stdout)
        self.assertFalse(self.fakelog.exists() and "Tool" in self.fakelog.read_text())


def fake_pe(path, machine):
    """Smallest file whose PE header names the given machine type."""
    head = bytearray(64)
    head[:2] = b"MZ"
    head[60:64] = (64).to_bytes(4, "little")
    Path(path).write_bytes(bytes(head) + b"PE\0\0" + machine.to_bytes(2, "little"))


@unittest.skipIf(sys.platform == "win32", "the launcher needs a POSIX host (geteuid, bubblewrap paths)")
class Routing(Fixture):
    """Hybrid routing: the CPU type in the PE header and the program's name pick the layer."""

    def test_pe_machine_detection(self):
        mod = load()
        for name, mach in (("arm64", 0xAA64), ("x64", 0x8664), ("x86", 0x14C)):
            p = self.home / ("t-%s.exe" % name)
            fake_pe(p, mach)
            self.assertEqual(mod.pe_machine(str(p)), name)
        self.assertEqual(mod.pe_machine(str(self.exe)), "unknown")

    def test_native_arm64_is_allowed(self):
        p = self.home / "apps/native.exe"
        fake_pe(p, 0xAA64)
        self.assertIn("Wine (native ARM64)", self.run_it("--explain", "--sandbox", "none", str(p)).stdout)
        self.assertEqual(self.run_it("--dry-run", "--sandbox", "none", str(p)).returncode, 0)

    def test_x64_needs_the_emulator(self):
        p = self.home / "apps/game64.exe"
        fake_pe(p, 0x8664)
        r = self.run_it("--dry-run", "--sandbox", "none", str(p))
        self.assertEqual(r.returncode, 8)
        self.assertIn("libarm64ecfex.dll", r.stderr)
        dll = Path(self.tmp.name) / "lib/wine/aarch64-windows"
        dll.mkdir(parents=True)
        (dll / "libarm64ecfex.dll").write_bytes(b"x")
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        wine = make_fake_wine(bindir)
        r = subprocess.run([sys.executable, str(RUN), "--wine", wine, "--dry-run", "--sandbox", "none", str(p)],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        x86 = self.home / "apps/old32.exe"
        fake_pe(x86, 0x14C)
        r = subprocess.run([sys.executable, str(RUN), "--wine", wine, "--dry-run", "--sandbox", "none", str(x86)],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 8)
        self.assertIn("libwow64fex.dll", r.stderr)

    def test_fex_dll_sets_hodll_for_32bit_support(self):
        dll = Path(self.tmp.name) / "lib/wine/aarch64-windows"
        dll.mkdir(parents=True)
        (dll / "libwow64fex.dll").write_bytes(b"x")
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        wine = make_fake_wine(bindir)
        r = subprocess.run([sys.executable, str(RUN), "--wine", wine, "--dry-run", "--sandbox", "none", str(self.exe)],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["env"]["HODLL"], "libwow64fex.dll")
        self.assertNotIn("HODLL", self.dry()["env"])

    def test_office_and_teams_installers_point_to_web_apps(self):
        for name in ("OfficeSetup.exe", "MSTeams-x64.exe", "setup-outlook.exe"):
            p = self.home / "apps" / name
            p.write_bytes(b"MZ")
            r = self.run_it("--dry-run", "--sandbox", "none", str(p))
            self.assertEqual(r.returncode, 8, name)
            self.assertIn("fz-webapp", r.stderr)
            self.assertEqual(self.run_it("--dry-run", "--sandbox", "none", "--force", str(p)).returncode, 0)

    def test_apk_goes_to_waydroid(self):
        p = self.home / "apps/app.apk"
        p.write_bytes(b"PK")
        fake = Path(self.tmp.name) / "wbin"
        fake.mkdir()
        (fake / "waydroid").write_text("#!/bin/sh\nexit 0\n")
        (fake / "waydroid").chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":/usr/bin:/bin")
        r = subprocess.run([sys.executable, str(RUN), "--wine", self.wine, "--dry-run", str(p)], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["argv"], ["waydroid", "app", "install", os.path.realpath(p)])
        r = self.run_it("--dry-run", str(p))
        self.assertEqual(r.returncode, 8)


class Files(unittest.TestCase):
    def test_desktop_keys(self):
        t = DESK.read_text()
        for key in ("Type=Application", "NoDisplay=true", "Exec=/usr/local/bin/fz-wine-run --confirm %f"):
            self.assertIn(key, t)
        mime = re.search(r"MimeType=(.*)", t).group(1)
        self.assertIn("application/vnd.microsoft.portable-executable;", mime)
        self.assertNotIn("\r", t)

    def test_webapp_urls(self):
        for name, host in (("word", "microsoft365.com"), ("excel", "microsoft365.com"), ("outlook", "outlook.office.com"),
                           ("teams", "teams.microsoft.com"), ("m365", "microsoft365.com")):
            r = subprocess.run(["sh", str(WEB), "--url", name], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            self.assertIn(host, r.stdout)
            self.assertTrue(r.stdout.startswith("https://"))
        self.assertEqual(subprocess.run(["sh", str(WEB), "nope"], capture_output=True).returncode, 2)

    def test_webapp_desktop_files_point_at_known_apps(self):
        known = subprocess.run(["sh", str(WEB), "--list"], capture_output=True, text=True).stdout.split()
        files = sorted((OVERLAY / "usr/share/applications").glob("fz-web-*.desktop"))
        self.assertGreaterEqual(len(files), 7)
        for f in files:
            m = re.search(r"Exec=/usr/local/bin/fz-webapp (\w+)", f.read_text())
            self.assertTrue(m and m.group(1) in known, f.name)


if __name__ == "__main__":
    unittest.main()
