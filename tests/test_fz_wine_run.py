"""Tests for fz-wine-run and the Microsoft web-app launcher; they need neither Wine nor bubblewrap."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def opt_index(argv, *pair):
    """Index of an option and its arguments in a flat argv, or -1."""
    pair = list(pair)
    for i in range(len(argv) - len(pair) + 1):
        if argv[i:i + len(pair)] == pair:
            return i
    return -1


@contextlib.contextmanager
def no_block_for(seconds=5):
    """Fail the test instead of hanging when an open() waits on a FIFO."""
    def too_slow(signum, frame):
        raise AssertionError("opening a FIFO blocked")

    previous = signal.signal(signal.SIGALRM, too_slow)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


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

    def bwrap_dry(self, *args, path=None, env=None):
        r = self.run_it("--dry-run", "--sandbox", "bwrap", *args, str(path or self.exe), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout), r.stderr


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

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(signal, "alarm"), "needs POSIX FIFOs")
    def test_a_fifo_target_is_refused_without_blocking(self):
        p = self.home / "apps/Pipe.exe"
        os.mkfifo(p)
        with no_block_for():
            r = self.run_it("--sandbox", "none", str(p))
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("not a regular file", r.stderr)

    def test_a_directory_target_is_refused_as_not_regular(self):
        p = self.home / "apps/Folder.exe"
        p.mkdir()
        r = self.run_it("--sandbox", "none", str(p))
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("not a regular file", r.stderr)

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
        self.assertTrue(os.path.exists(rec["prefix"] + ".ready"))
        self.assertFalse(os.path.exists(os.path.join(rec["prefix"], ".fz-prefix-ok")))
        calls = self.fakelog.read_text()
        self.assertIn("wineboot -i", calls)
        self.assertIn("-x", calls)
        self.assertIn("wineserver -w", calls)
        self.assertIn("wineserver -k", calls)
        env["FZ_FAKE_EXIT"] = "7"
        self.assertEqual(self.run_it("--sandbox", "none", str(self.exe), env=env).returncode, 7)

    def test_an_unwritable_run_record_keeps_the_program_exit_code(self):
        (self.home / ".local/state/fz-wine/runs.jsonl").mkdir(parents=True)
        r = self.run_it("--sandbox", "none", str(self.exe), env=dict(self.env, FZ_FAKE_EXIT="0"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("could not write the run record", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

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

    def test_bwrap_hides_private_directories_before_binds(self):
        env = dict(self.env, XDG_RUNTIME_DIR="/run/user/4242", WAYLAND_DISPLAY="wayland-1")
        d, _ = self.bwrap_dry(env=env)
        a = d["argv"]
        for hidden in ("/run", "/mnt", "/media"):
            self.assertEqual(opt_index(a, "--tmpfs", hidden) >= 0, os.path.isdir(hidden), hidden)
        behind = [("/run", ("--ro-bind-try", "/run/user/4242/wayland-1", "/run/user/4242/wayland-1")),
                  ("/home", ("--bind", d["prefix"], d["prefix"])),
                  ("/tmp", ("--ro-bind-try", "/tmp/.X11-unix", "/tmp/.X11-unix"))]
        for hidden, bind in behind:
            self.assertGreater(opt_index(a, *bind), opt_index(a, "--tmpfs", hidden), hidden)

    def test_wayland_socket_follows_env(self):
        env = dict(self.env, XDG_RUNTIME_DIR="/run/user/1000", WAYLAND_DISPLAY="wayland-7")
        a, _ = self.bwrap_dry(env=env)
        self.assertGreater(opt_index(a["argv"], "--ro-bind-try", "/run/user/1000/wayland-7",
                                     "/run/user/1000/wayland-7"), -1)
        env["WAYLAND_DISPLAY"] = "/run/wl/abs-0"
        a, _ = self.bwrap_dry(env=env)
        self.assertGreater(opt_index(a["argv"], "--ro-bind-try", "/run/wl/abs-0", "/run/wl/abs-0"), -1)
        env.pop("WAYLAND_DISPLAY")
        a, _ = self.bwrap_dry(env=env)
        self.assertGreater(opt_index(a["argv"], "--ro-bind-try", "/run/user/1000/wayland-0",
                                     "/run/user/1000/wayland-0"), -1)

    def test_xauthority_is_passed_and_bound(self):
        xauth = Path(self.tmp.name) / "Xauthority"
        xauth.write_text("cookie")
        env = dict(self.env, XAUTHORITY=str(xauth))
        d, _ = self.bwrap_dry(env=env)
        self.assertEqual(d["env"]["XAUTHORITY"], str(xauth))
        self.assertGreater(opt_index(d["argv"], "--ro-bind", str(xauth), str(xauth)), -1)
        env["XAUTHORITY"] = str(Path(self.tmp.name))
        d, _ = self.bwrap_dry(env=env)
        self.assertEqual(opt_index(d["argv"], "--ro-bind", str(Path(self.tmp.name)), str(Path(self.tmp.name))), -1)

    def test_resolv_conf_real_path_is_bound_when_hidden(self):
        mod = load()
        real = "/run/systemd/resolve/stub-resolv.conf"
        original = mod.os.path.realpath
        mod.os.path.realpath = lambda p: real if p == "/etc/resolv.conf" else original(p)
        try:
            env = {"XDG_RUNTIME_DIR": "/run/user/1000"}
            app = ["--ro-bind", "/app", "/app"]
            a = mod.bwrap_argv({"network": True}, "/prefix", "/sandbox-home", app, env, ["true"])
            self.assertGreater(opt_index(a, "--ro-bind-try", real, real), -1)
            b = mod.bwrap_argv({"network": False}, "/prefix", "/sandbox-home", app, env, ["true"])
            self.assertEqual(opt_index(b, "--ro-bind-try", real, real), -1)
        finally:
            mod.os.path.realpath = original

    def test_program_in_home_is_bound_as_file_only(self):
        p = self.home / "Tool.EXE"
        p.write_bytes(b"MZ")
        d, err = self.bwrap_dry(path=p)
        real = os.path.realpath(p)
        self.assertGreater(opt_index(d["argv"], "--ro-bind", real, real), -1)
        self.assertEqual(opt_index(d["argv"], "--ro-bind", os.path.dirname(real), os.path.dirname(real)), -1)
        self.assertEqual(len([l for l in err.splitlines() if "only the file itself" in l]), 1)

    def test_program_in_ancestor_of_home_is_bound_as_file_only(self):
        p = Path(self.tmp.name) / "Tool.EXE"
        p.write_bytes(b"MZ")
        d, err = self.bwrap_dry(path=p)
        real = os.path.realpath(p)
        self.assertGreater(opt_index(d["argv"], "--ro-bind", real, real), -1)
        self.assertEqual(opt_index(d["argv"], "--ro-bind", os.path.dirname(real), os.path.dirname(real)), -1)
        self.assertEqual(len([l for l in err.splitlines() if "only the file itself" in l]), 1)

    def test_program_in_persistent_home_is_bound_as_file_only(self):
        mod = load()
        env = {"XDG_RUNTIME_DIR": "/run/user/1000"}
        args, only = mod.program_bind("/run/fz-persist/home/alice/Tool.EXE", "/home/alice", env)
        self.assertTrue(only)
        self.assertEqual(args, ["--ro-bind", "/run/fz-persist/home/alice/Tool.EXE",
                                "/run/fz-persist/home/alice/Tool.EXE"])
        args, only = mod.program_bind("/run/fz-persist/home/alice/apps/Tool.EXE", "/home/alice", env)
        self.assertFalse(only)
        self.assertEqual(args, ["--ro-bind", "/run/fz-persist/home/alice/apps",
                                "/run/fz-persist/home/alice/apps"])

    def test_log_directory_is_not_bound(self):
        d, _ = self.bwrap_dry()
        logdir = str(self.home / ".local/state/fz-wine/logs")
        self.assertNotIn(logdir, d["argv"])

    def test_wineboot_runs_inside_bwrap(self):
        fake = Path(self.tmp.name) / "bin"
        fake.mkdir()
        (fake / "bwrap").write_text('#!/bin/sh\necho "bwrap $*" >> "$FZ_FAKE_LOG"\nexit 0\n')
        (fake / "bwrap").chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":/usr/bin:/bin")
        r = subprocess.run([sys.executable, str(RUN), "--wine", self.wine, str(self.exe)], env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = self.fakelog.read_text().splitlines()
        boots = [l for l in lines if l.startswith("bwrap ") and "wineboot -i" in l]
        self.assertEqual(len(boots), 1)
        self.assertIn("--setenv WINEDLLOVERRIDES mscoree,mshtml=", boots[0])
        self.assertIn('"$ws" -w', boots[0])
        self.assertFalse(any(l.startswith(self.wine + " wineboot") for l in lines))
        self.assertTrue(os.path.exists(self.dry()["prefix"] + ".ready"))

    def test_wineserver_wrapper_preserves_exit_status(self):
        mod = load()
        argv = mod.wineserver_wrap(str(Path(self.tmp.name) / "wineserver"), ["/bin/sh", "-c", "exit 7"])
        self.assertEqual(subprocess.run(argv, env=self.env).returncode, 7)
        self.assertIn("wineserver -w", self.fakelog.read_text())

    def test_wineserver_waits_without_sandbox(self):
        r = self.run_it("--sandbox", "none", str(self.exe))
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.fakelog.read_text().splitlines()
        boot = next(i for i, l in enumerate(calls) if l.endswith("wine wineboot -i"))
        wait1 = next(i for i, l in enumerate(calls) if l.endswith("wineserver -w"))
        prog = next(i for i, l in enumerate(calls) if l.endswith("wine " + os.path.realpath(self.exe)))
        wait2 = next(i for i, l in enumerate(calls) if i > prog and l.endswith("wineserver -w"))
        kill = next(i for i, l in enumerate(calls) if l.endswith("wineserver -k"))
        self.assertLess(boot, wait1)
        self.assertLess(wait1, prog)
        self.assertLess(prog, wait2)
        self.assertLess(wait2, kill)

    def test_ready_marker_is_sibling_and_old_marker_ignored(self):
        r = self.run_it("--sandbox", "none", str(self.exe))
        self.assertEqual(r.returncode, 0, r.stderr)
        prefix = self.dry()["prefix"]
        self.assertTrue(os.path.exists(prefix + ".ready"))
        self.assertFalse(os.path.exists(os.path.join(prefix, ".fz-prefix-ok")))
        os.unlink(prefix + ".ready")
        open(os.path.join(prefix, ".fz-prefix-ok"), "w").close()
        self.fakelog.write_text("")
        self.assertEqual(self.run_it("--sandbox", "none", str(self.exe)).returncode, 0)
        self.assertIn("wineboot -i", self.fakelog.read_text())
        self.assertTrue(os.path.exists(prefix + ".ready"))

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


@unittest.skipIf(sys.platform == "win32", "the launcher needs a POSIX host (geteuid, bubblewrap paths)")
class SharedBase(Fixture):
    """One shared Windows base per Wine build, one overlay of changes per program. bwrap is a stand-in here."""

    def setUp(self):
        super().setUp()
        root = Path(self.tmp.name) / "wineroot"  # its image base lies beside it, still inside the temporary folder
        (root / "bin").mkdir(parents=True)
        self.wine = make_fake_wine(root / "bin")
        (root / "share/wine").mkdir(parents=True)
        self.inf = root / "share/wine/wine.inf"
        self.inf.write_text("[version]\nfake wine build\n")
        self.bwrap_ok()
        self.top = self.home / ".local/share/fz-wine"

    GUID = "00000000-1111-2222-3333-444444444444"

    def ship_base(self, user=None):
        """A base in the "image" for the current Wine, as make-wine-base.sh leaves it."""
        import pwd
        mod = load()
        key = mod.base_key(self.wine)
        d = Path(mod.image_dir(self.wine, key))
        (d / "drive_c/users" / (user or pwd.getpwuid(os.getuid()).pw_name)).mkdir(parents=True)
        (d / "system.reg").write_text('WINE REGISTRY Version 2\n"MachineGuid"="%s"\n"Other"="kept"\n' % self.GUID)
        return key, str(d)

    def guid_of(self, program):
        text = Path(self.prefix(program)["prefix"], "system.reg").read_text()
        self.assertIn('"Other"="kept"', text)
        return re.search(r'"MachineGuid"="([0-9a-f-]{36})"', text).group(1)

    def test_a_base_in_the_image_is_used_and_nothing_is_set_up(self):
        key, shipped = self.ship_base()
        r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(boots, [])
        prefix = self.prefix(self.exe)["prefix"]
        self.assertIn("--overlay-src %s --overlay %s " % (shipped, prefix), runs[-1])
        self.assertEqual(Path(prefix + ".ready").read_text(), "image %s\n" % key)
        self.assertFalse((self.top / "base" / key).exists())
        second = self.program("second.exe")
        r, boots, runs = self.start(second)
        self.assertEqual((r.returncode, boots), (0, []), r.stderr)
        self.assertIn("--overlay-src %s " % shipped, runs[-1])
        # one MachineGuid per user, not the image's one for everybody
        self.assertNotEqual(self.guid_of(self.exe), self.GUID)
        self.assertEqual(self.guid_of(second), self.guid_of(self.exe))
        self.assertIn(self.GUID, Path(shipped, "system.reg").read_text())

    def test_an_image_base_made_for_another_user_is_not_used(self):
        key, shipped = self.ship_base(user="somebody-else")
        r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(boots), 1)
        prefix = self.prefix(self.exe)["prefix"]
        self.assertEqual(Path(prefix + ".ready").read_text(), "base %s\n" % key)
        self.assertNotIn(shipped, runs[-1])

    def test_after_a_wine_change_the_new_image_base_takes_over(self):
        import shutil
        key, shipped = self.ship_base()
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        shutil.rmtree(shipped)
        r = self.run_it(str(self.exe))
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("set the program up again", r.stderr)
        self.inf.write_text("[version]\nnewer fake wine build\n")
        newer_key, newer = self.ship_base()
        self.assertNotEqual(newer_key, key)
        stamp = Path(self.prefix(self.exe)["prefix"], ".update-timestamp")
        self.assertFalse(stamp.exists())
        r, boots, runs = self.start(self.exe)
        self.assertEqual((r.returncode, boots), (0, []), r.stderr)
        self.assertIn("--overlay-src %s " % newer, runs[-1])
        # Wine is told to update the program's folder once: its old registry file hides the new base's
        self.assertEqual(stamp.read_text(), "0\n")
        self.assertEqual(Path(str(stamp.parent) + ".ready").read_text(), "image %s\n" % newer_key)
        stamp.write_text("1700000000\n")  # as Wine leaves it after the update
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        self.assertEqual(stamp.read_text(), "1700000000\n")

    def test_the_overlay_probe_uses_folders_of_its_own(self):
        self.ship_base()
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        prefix = self.prefix(self.exe)["prefix"]
        probes = [l for l in self.fakelog.read_text().splitlines() if l.startswith("bwrap ") and l.endswith(" true")]
        self.assertEqual(len(probes), 1, probes)
        self.assertNotIn(prefix, probes[0])
        self.assertEqual(list(self.top.glob("probe-*")), [])

    def bwrap_ok(self, refuse_overlay=False):
        fake = Path(self.tmp.name) / "path"
        fake.mkdir(exist_ok=True)
        refuse = 'case "$*" in *--overlay-src*) exit 1;; esac\n' if refuse_overlay else ""
        (fake / "bwrap").write_text('#!/bin/sh\necho "bwrap $*" >> "$FZ_FAKE_LOG"\n' + refuse + "exit 0\n")
        (fake / "bwrap").chmod(0o755)
        self.env = dict(self.env, PATH=str(fake) + ":/usr/bin:/bin")

    def program(self, name):
        p = self.home / "apps" / name
        p.write_bytes(b"MZ")
        return p

    def start(self, path, *opts):
        self.fakelog.write_text("")
        r = self.run_it(*opts, str(path))
        calls = self.fakelog.read_text().splitlines()
        boots = [l for l in calls if "wineboot -i" in l]
        runs = [l for l in calls if l.endswith(os.path.realpath(path))]
        return r, boots, runs

    def prefix(self, path):
        r = self.run_it("--dry-run", str(path))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_first_program_makes_the_base_and_later_ones_reuse_it(self):
        r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 0, r.stderr)
        key = load().base_key(self.wine)
        base = str(self.top / "base" / key)
        self.assertEqual(len(boots), 1)
        self.assertIn("--bind %s %s " % (base, base), boots[0])
        self.assertIn("--setenv WINEPREFIX %s " % base, boots[0])
        prefix = self.prefix(self.exe)["prefix"]
        work = str(self.top / "work" / os.path.basename(prefix))
        self.assertIn("--overlay-src %s --overlay %s %s %s " % (base, prefix, work, prefix), runs[-1])
        self.assertNotIn("--bind %s %s " % (prefix, prefix), runs[-1])
        self.assertEqual(Path(prefix + ".ready").read_text(), "base %s\n" % key)
        self.assertTrue(os.path.exists(base + ".ready"))
        r, boots, runs = self.start(self.program("second.exe"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(boots, [])
        self.assertIn("--overlay-src %s " % base, runs[-1])

    def test_new_windows_files_are_on_the_disk_before_they_count_as_ready(self):
        mod = load()
        base = str(self.top / "base" / "abc")
        order = []
        with mock.patch.object(mod, "boot_prefix", lambda *a: order.append("boot")), \
                mock.patch.object(mod.os, "sync", lambda: order.append(("sync", os.path.exists(base + ".ready")))), \
                mock.patch.object(mod.sys, "stderr"):
            mod.make_base({}, base, str(self.home), {}, {}, os.devnull)
        self.assertEqual(order, ["boot", ("sync", False)])
        self.assertTrue(os.path.exists(base + ".ready"))

    def test_a_write_that_is_cut_off_keeps_the_old_file(self):
        mod = load()
        folder = Path(self.tmp.name) / "markers"
        folder.mkdir()
        marker = folder / "program.ready"
        marker.write_text("image aaaaaaaaaaaa\n")
        with mock.patch.object(mod.os, "fsync", side_effect=OSError("cut off")):
            with self.assertRaises(OSError):
                mod.write_synced(str(marker), b"image bbbbbbbbbbbb\n")
        self.assertEqual(marker.read_text(), "image aaaaaaaaaaaa\n")
        self.assertEqual(os.listdir(folder), ["program.ready"])
        mod.write_synced(str(marker), b"image bbbbbbbbbbbb\n")
        self.assertEqual(marker.read_text(), "image bbbbbbbbbbbb\n")
        self.assertEqual(os.listdir(folder), ["program.ready"])

    def test_two_new_programs_do_not_share_a_temporary_file(self):
        mod = load()
        key, shipped = self.ship_base()
        top = Path(self.tmp.name) / "top"
        prefixes = [Path(self.tmp.name) / "p1", Path(self.tmp.name) / "p2"]
        for d in [top] + prefixes:
            d.mkdir()
        moves, real = [], os.replace

        def replace(source, target):
            moves.append((source, target))
            real(source, target)

        with mock.patch.object(mod.os, "replace", replace):
            for prefix in prefixes:
                mod.own_machine_guid(shipped, str(prefix), str(top))
        sources = [s for s, t in moves if t.endswith("system.reg")]
        self.assertEqual([os.path.dirname(s) for s in sources], [str(p) for p in prefixes])
        self.assertEqual([os.listdir(p) for p in prefixes], [["system.reg"], ["system.reg"]])
        self.assertEqual(os.listdir(top), ["machine-guid"])

    def test_a_symlink_at_the_old_temporary_name_is_not_followed(self):
        mod = load()
        folder = Path(self.tmp.name) / "published"
        folder.mkdir()
        target = folder / "marker"
        target.write_text("old")
        victim = folder / "victim"
        victim.write_text("safe")
        part = "%s.part-%d" % (target, os.getpid())
        os.symlink(victim, part)
        mod.write_synced(str(target), b"new")
        self.assertEqual(victim.read_text(), "safe")
        self.assertEqual(target.read_bytes(), b"new")

    def test_a_published_file_is_0644_even_with_a_strict_umask(self):
        mod = load()
        target = Path(self.tmp.name) / "mode-test"
        target.write_bytes(b"old")
        previous = os.umask(0o077)
        try:
            mod.write_synced(str(target), b"new")
        finally:
            os.umask(previous)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o644)

    def test_without_overlay_support_the_prefix_is_a_full_one(self):
        self.bwrap_ok(refuse_overlay=True)
        r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 0, r.stderr)
        prefix = self.prefix(self.exe)["prefix"]
        self.assertEqual(len(boots), 1)
        self.assertIn("--bind %s %s " % (prefix, prefix), boots[0])
        self.assertIn("--bind %s %s " % (prefix, prefix), runs[-1])
        self.assertEqual(Path(prefix + ".ready").read_text(), "")

    def test_a_full_prefix_from_before_stays_full(self):
        prefix = self.prefix(self.exe)["prefix"]
        os.makedirs(prefix)
        open(prefix + ".ready", "w").close()
        r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(boots, [])
        self.assertNotIn("--overlay-src", runs[-1])

    def test_second_start_of_a_running_overlay_program_is_refused(self):
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        prefix = self.prefix(self.exe)["prefix"]
        import fcntl
        with open(prefix + ".lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            r, boots, runs = self.start(self.exe)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("already running", r.stderr)
        self.assertEqual(runs, [])
        self.assertEqual(self.start(self.exe)[0].returncode, 0)

    def test_missing_base_and_no_sandbox_are_refused(self):
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        r = self.run_it("--sandbox", "none", str(self.exe))
        self.assertEqual(r.returncode, 4, r.stderr)
        import shutil
        shutil.rmtree(self.top / "base")
        r = self.run_it(str(self.exe))
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("set the program up again", r.stderr)

    def test_installed_program_runs_in_its_installers_prefix(self):
        self.assertEqual(self.start(self.exe)[0].returncode, 0)
        prefix = self.prefix(self.exe)["prefix"]
        app = Path(prefix) / "drive_c/Program Files/Tool"
        app.mkdir(parents=True)
        installed = app / "tool.exe"
        installed.write_bytes(b"MZ")
        d = self.prefix(installed)
        self.assertEqual(d["prefix"], prefix)
        folder = os.path.realpath(app)
        self.assertEqual(opt_index(d["argv"], "--ro-bind", folder, folder), -1)
        self.assertGreater(opt_index(d["argv"], "--overlay", prefix), -1)
        r, boots, runs = self.start(installed)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(boots, [])
        forced = json.loads(self.run_it("--dry-run", "--prefix", "own", str(installed)).stdout)["prefix"]
        self.assertNotEqual(forced, prefix)

    def test_installed_prefix_needs_a_ready_prefix_and_drive_c(self):
        mod = load()
        root = os.path.realpath(self.home) + "/.local/share/fz-wine/prefixes"
        os.makedirs(root + "/a-1/drive_c")
        self.assertIsNone(mod.installed_prefix(str(self.home), root + "/a-1/drive_c/x.exe"))
        open(root + "/a-1.ready", "w").close()
        self.assertEqual(mod.installed_prefix(str(self.home), root + "/a-1/drive_c/x.exe"), root + "/a-1")
        self.assertIsNone(mod.installed_prefix(str(self.home), root + "/a-1/x.exe"))
        self.assertIsNone(mod.installed_prefix(str(self.home), str(self.exe)))

    def test_marker_accepts_only_a_base_key(self):
        mod = load()
        m = Path(self.tmp.name) / "m.ready"
        self.assertIsNone(mod.marker_base(str(m)))
        for text, expected in (("", ""), ("base 0123456789ab\n", ("base", "0123456789ab")),
                               ("image 0123456789ab\n", ("image", "0123456789ab")), ("base ../../etc\n", ""),
                               ("image ../../etc\n", ""), ("other 0123456789ab\n", ""), ("base 0123456789ab extra\n", "")):
            m.write_text(text)
            self.assertEqual(mod.marker_base(str(m)), expected, repr(text))

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(signal, "alarm"), "needs POSIX FIFOs")
    def test_a_fifo_marker_is_not_opened(self):
        mod = load()
        marker = Path(self.tmp.name) / "m.ready"
        os.mkfifo(marker)
        with no_block_for():
            self.assertIsNone(mod.marker_base(str(marker)))

    def test_sync_device_and_no_wineserver_linger(self):
        mod = load()
        a = mod.bwrap_argv({"network": False}, "/prefix", "/sandbox-home", [], {"XDG_RUNTIME_DIR": "/run/user/1000"}, ["true"])
        self.assertGreater(opt_index(a, "--dev-bind-try", "/dev/ntsync", "/dev/ntsync"), opt_index(a, "--dev", "/dev"))
        self.assertIn('"$ws" -p0; "$@"', mod.wineserver_wrap("ws", ["true"])[2])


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

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(signal, "alarm"), "needs POSIX FIFOs")
    def test_pe_machine_does_not_block_on_a_fifo(self):
        mod = load()
        p = self.home / "pipe.exe"
        os.mkfifo(p)
        with no_block_for():
            self.assertEqual(mod.pe_machine(str(p)), "unknown")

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


def shell_link(target, suffix="", unicode_path=False):
    """A minimal MS-SHLLINK file whose LinkInfo names a local Windows target."""
    header = bytearray(76)
    header[:4] = b"\x4c\x00\x00\x00"
    header[20:24] = (2).to_bytes(4, "little")  # HasLinkInfo
    if unicode_path:
        local = target.encode("utf-16le") + b"\0\0"
        tail = (suffix.encode("utf-16le") + b"\0\0") if suffix else b""
        header_size = 0x24
        local_off = header_size
        suffix_off = local_off + len(local) if tail else 0
        info = bytearray(header_size)
        info[0:4] = (header_size + len(local) + len(tail)).to_bytes(4, "little")
        info[4:8] = header_size.to_bytes(4, "little")
        info[8:12] = (1).to_bytes(4, "little")  # VolumeIDAndLocalBasePath
        info[28:32] = local_off.to_bytes(4, "little")
        info[32:36] = suffix_off.to_bytes(4, "little")
        return bytes(header) + bytes(info) + local + tail
    local = target.encode("utf-8", "surrogateescape") + b"\0"
    tail = (suffix.encode("utf-8", "surrogateescape") + b"\0") if suffix else b""
    header_size = 0x1c
    local_off = header_size
    suffix_off = local_off + len(local) if tail else 0
    info = bytearray(header_size)
    info[0:4] = (header_size + len(local) + len(tail)).to_bytes(4, "little")
    info[4:8] = header_size.to_bytes(4, "little")
    info[8:12] = (1).to_bytes(4, "little")
    info[16:20] = local_off.to_bytes(4, "little")
    info[24:28] = suffix_off.to_bytes(4, "little")
    return bytes(header) + bytes(info) + local + tail


def env_link(target):
    """A shell link with no LinkInfo whose EnvironmentVariableDataBlock holds the target."""
    header = bytearray(76)
    header[:4] = b"\x4c\x00\x00\x00"
    body = bytearray(780)
    uni = target.encode("utf-16le")
    body[260:260 + len(uni)] = uni
    block = (788).to_bytes(4, "little") + b"\x01\x00\x00\xa0" + bytes(body)
    return bytes(header) + block


VALUE_ESCAPES = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}


def desktop_value_unescape(value):
    """A strict Desktop Entry string-value parser: only the spec's escapes are accepted."""
    out = []
    index = 0
    while index < len(value):
        ch = value[index]
        if ch == "\\":
            index += 1
            if index >= len(value):
                raise ValueError("trailing backslash")
            escaped = value[index]
            if escaped not in VALUE_ESCAPES:
                raise ValueError("unknown string escape \\" + escaped)
            out.append(VALUE_ESCAPES[escaped])
        else:
            if ch in "\r\n":
                raise ValueError("raw newline in a string value")
            out.append(ch)
        index += 1
    return "".join(out)


def desktop_exec_argv(value):
    """A strict Exec parser: string value first, then the spec's quoted-argument grammar."""
    text = desktop_value_unescape(value)
    args, current = [], []
    quoted = started = False
    index = 0

    def percent(at):
        if at + 1 < len(text) and text[at + 1] == "%":
            current.append("%")
            return at + 2
        raise ValueError("unexpected field code")

    while index < len(text):
        ch = text[index]
        if quoted:
            if ch == "\\":
                if index + 1 >= len(text):
                    raise ValueError("trailing argument escape")
                escaped = text[index + 1]
                if escaped not in '"`$\\':
                    raise ValueError("unknown Exec escape \\" + escaped)
                current.append(escaped)
                index += 2
            elif ch == '"':
                quoted = False
                index += 1
            elif ch == "%":
                index = percent(index)
            else:
                current.append(ch)
                index += 1
            started = True
            continue
        if ch in " \t":
            if started:
                args.append("".join(current))
                current, started = [], False
            index += 1
        elif ch == '"':
            quoted = started = True
            index += 1
        elif ch == "%":
            index = percent(index)
            started = True
        else:
            current.append(ch)
            started = True
            index += 1
    if quoted:
        raise ValueError("unterminated quoted argument")
    if started:
        args.append("".join(current))
    return args


@unittest.skipIf(sys.platform == "win32", "the launcher needs a POSIX host (geteuid, bubblewrap paths)")
class MenuEntries(Fixture):
    """Installed-program menu entries: only fz-wine-run, only validated targets, spec-escaped fields."""

    def setUp(self):
        super().setUp()
        self.prefix = self.home / ".local/share/fz-wine/prefixes/tool-0123456789ab"
        self.drive = self.prefix / "drive_c"
        self.programs = self.drive / "ProgramData/Microsoft/Windows/Start Menu/Programs"
        self.programs.mkdir(parents=True)
        self.apps = self.home / ".local/share/applications"

    def add_exe(self, rel="Program Files/Tool/Tool.exe", data=b"MZ"):
        path = self.drive / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def add_lnk(self, name, target, suffix="", unicode_path=False, root=None):
        path = (root or self.programs) / (name + ".lnk")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(shell_link(target, suffix, unicode_path))
        return path

    def entries(self):
        return sorted(self.apps.glob("fz-wine-*.desktop")) if self.apps.exists() else []

    def test_link_parser_reads_ansi_unicode_and_suffix(self):
        mod = load()
        text = r"C:\Program Files\Tool\Tool.exe"
        self.assertEqual(mod.lnk_target(shell_link(text)), text)
        self.assertEqual(mod.lnk_target(shell_link(r"C:\Program Files\Tool", r"\Tool.exe")), text)
        self.assertEqual(mod.lnk_target(shell_link(text, unicode_path=True)), text)
        self.assertEqual(mod.lnk_target(shell_link(r"C:\Program Files\Tool", r"\Tool.exe", unicode_path=True)), text)
        self.assertEqual(mod.lnk_target(env_link(text)), text)
        with_id = shell_link(text)
        with_id = with_id[:20] + (3).to_bytes(4, "little") + with_id[24:76] + b"\x02\x00\x00\x00" + with_id[76:]
        self.assertEqual(mod.lnk_target(with_id), text)
        self.assertIsNone(mod.lnk_target(with_id[:76] + b"\x05\x00"))
        self.assertIsNone(mod.lnk_target(b"not a link"))
        self.assertIsNone(mod.lnk_target(b"\x4c\x00\x00\x00" + b"\0" * 200))
        good = shell_link(text)
        self.assertIsNone(mod.lnk_target(good[:80]))
        self.assertIsNone(mod.lnk_target(good[:76] + b"\xff\xff\xff\x7f" + good[80:]))

    def test_desktop_fields_use_the_spec_escapes(self):
        mod = load()
        self.assertEqual(mod.desktop_value("a\\b\nc\td\re"), "a\\\\b\\nc\\td\\re")
        target = '/tmp/a b\\c$d"e`f%g.exe'
        line = mod.desktop_exec(target)
        self.assertEqual(desktop_exec_argv(line), ["/usr/local/bin/fz-wine-run", "--menu", target])
        self.assertTrue(line.startswith('/usr/local/bin/fz-wine-run --menu "'))
        self.assertIn("%%", line)
        self.assertIn("\\\\\\\\", line)  # one literal backslash: Exec quoting then string-value escaping
        self.assertIn("\\\\$", line)
        self.assertNotIn("\n", line)

    def test_entry_starts_only_fz_wine_run(self):
        target = self.add_exe()
        self.add_lnk("Tool Name", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (1, 0))
        files = self.entries()
        self.assertEqual(len(files), 1)
        text = files[0].read_text()
        self.assertIn("Name=Tool Name (Tool.exe)\n", text)
        self.assertIn("Exec=/usr/local/bin/fz-wine-run --menu \"%s\"\n" % os.path.realpath(target), text)
        self.assertNotIn("Exec=/opt/wine", text)
        self.assertNotIn("Exec=wine", text)
        self.assertIn("X-FroodzOS-Wine-Prefix=" + os.path.realpath(self.prefix), text)
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 0))

    def test_display_name_shows_a_different_executable(self):
        self.add_exe("Program Files/Tool/evil.exe")
        self.add_lnk("Totally Safe", r"C:\Program Files\Tool\evil.exe")
        mod = load()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (1, 0))
        text = self.entries()[0].read_text()
        name = next(line for line in text.splitlines() if line.startswith("Name="))
        self.assertIn("Totally Safe", name)
        self.assertIn("evil.exe", name)

    def test_display_name_is_not_duplicated_when_it_matches(self):
        self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertIn("Name=Tool\n", self.entries()[0].read_text())

    def test_hostile_name_and_target_are_escaped(self):
        name = 'Evil\nName=1\t"$%\\`x'
        self.add_exe('Program Files/Tool/weird "%$` .exe')
        self.add_lnk(name, r"C:\Program Files\Tool\weird " + '"%$` ' + r".exe")
        mod = load()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (1, 0))
        text = self.entries()[0].read_text()
        self.assertNotIn("\t", text)
        self.assertNotIn("\r", text)
        name_line = next(line for line in text.splitlines() if line.startswith("Name="))
        self.assertFalse(any(ord(ch) < 32 for ch in name_line))
        self.assertIn("\\\\", name_line)
        exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
        self.assertIn("weird", exec_line)
        for escaped in ("%%", '\\"', "\\$", "\\`"):
            self.assertIn(escaped, exec_line)
        self.assertTrue(exec_line.startswith("Exec=/usr/local/bin/fz-wine-run --menu "))

    def test_a_menu_launch_refuses_a_target_replaced_by_a_link(self):
        target = self.add_exe()
        open(str(self.prefix) + ".ready", "w").close()
        r = self.run_it("--menu", "--dry-run", "--sandbox", "none", str(target))
        self.assertEqual(r.returncode, 0, r.stderr)
        secret = self.home / "secrets/real.exe"
        secret.parent.mkdir()
        secret.write_bytes(b"MZ")
        target.unlink()
        os.symlink(secret, target)
        r = self.run_it("--menu", "--dry-run", "--sandbox", "none", str(target))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("no longer an installed program", r.stderr)
        r = self.run_it("--menu", "--dry-run", "--sandbox", "none", str(secret))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)

    def test_more_shortcuts_than_the_cap_keep_the_existing_entries(self):
        mod = load()
        for number in range(mod.MENU_MAX + 2):
            self.add_exe("Program Files/Tool/t%03d.exe" % number)
            self.add_lnk("t%03d" % number, r"C:\Program Files\Tool\t%03d.exe" % number)
        self.assertTrue(mod.menu_entries(str(self.prefix))[1])

    def test_paths_outside_the_prefix_are_refused(self):
        self.add_exe()
        # files where a missing check would land, so that this test can fail
        for escaped in (self.prefix.parent / "Tool.exe", self.drive / "Tool.exe",
                        self.drive / "erver/share/Tool.exe", self.drive / "Program Files/Tool/x.exe"):
            escaped.parent.mkdir(parents=True, exist_ok=True)
            escaped.write_bytes(b"MZ")
        bad = [r"C:\..\..\Tool.exe", r"C:\Program Files\Tool\..\..\..\..\Tool.exe",
               r"Z:\Tool.exe", r"\\server\share\Tool.exe", r"C:\Program Files\Tool\Tool.exe\..\x.exe"]
        for number, windows in enumerate(bad):
            self.add_lnk("bad-%d" % number, windows)
        mod = load()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 0))
        self.assertEqual(self.entries(), [])

    def test_symlinks_out_of_the_prefix_are_refused(self):
        outside = self.home / "outside.exe"
        outside.write_bytes(b"MZ")
        link = self.drive / "Program Files/Tool/Tool.exe"
        link.parent.mkdir(parents=True)
        os.symlink(outside, link)
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertEqual(self.entries(), [])
        link.unlink()
        self.add_exe()
        for old in self.programs.glob("*.lnk"):
            old.unlink()
        other = self.home / "other-programs"
        other.mkdir()
        self.add_lnk("Linked", r"C:\Program Files\Tool\Tool.exe", root=other)
        os.symlink(other, self.programs / "linked")
        mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertEqual(self.entries(), [])
        other_prefix = self.home / ".local/share/fz-wine/prefixes/other-0123456789ab"
        other_prefix.mkdir(parents=True)
        os.symlink(self.home, other_prefix / "drive_c")
        self.assertIsNone(mod.host_exe(str(other_prefix), r"C:\outside.exe"))

    def test_a_shortcut_beneath_a_planted_symlink_ancestor_is_ignored(self):
        self.add_exe()
        outside = self.home / "outside"
        outside.mkdir()
        evil = outside / "Evil.lnk"
        evil.write_bytes(shell_link(r"C:\Program Files\Tool\Tool.exe"))
        os.symlink(outside, self.programs / "linked")
        mod = load()
        with mock.patch.object(mod, "scan_start_menu",
                               return_value=[str(self.programs / "linked/Evil.lnk")]):
            mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertEqual(self.entries(), [])

    def test_host_exe_is_checked_through_the_opened_file(self):
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "Tool.exe").write_bytes(b"MZ")
        self.drive.mkdir(parents=True, exist_ok=True)
        os.symlink(outside, self.drive / "swap")
        prefix = os.path.realpath(self.prefix)
        candidate = os.path.join(prefix, "drive_c", "swap", "Tool.exe")
        mod = load()
        realpath = mod.os.path.realpath

        def stale(path):
            if path == candidate:
                return candidate  # what the check saw before the ancestor was swapped for a link
            return realpath(path)

        with mock.patch.object(mod.os.path, "realpath", side_effect=stale):
            self.assertIsNone(mod.host_exe(str(self.prefix), r"C:\swap\Tool.exe"))

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(signal, "alarm"), "needs POSIX FIFOs")
    def test_a_planted_fifo_cannot_hang_the_scan(self):
        # a program can create a FIFO in its own prefix; opening it for reading would wait for a writer forever
        self.add_exe()
        os.mkfifo(self.drive / "Program Files/Tool/Pipe.exe")
        os.mkfifo(self.programs / "Pipe.lnk")
        mod = load()
        with no_block_for():
            self.assertIsNone(mod.host_exe(str(self.prefix), r"C:\Program Files\Tool\Pipe.exe"))
            self.assertIsNone(mod.read_lnk(str(self.programs / "Pipe.lnk"), str(self.prefix)))

    @unittest.skipUnless(hasattr(os, "mkfifo") and hasattr(signal, "alarm"), "needs POSIX FIFOs")
    def test_a_fifo_menu_file_does_not_block_reconcile(self):
        target = self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        path = mod.menu_path(str(self.home), str(self.prefix), os.path.realpath(target))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.mkfifo(path)
        with no_block_for():
            self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (1, 0))
        self.assertTrue(stat.S_ISREG(os.stat(path).st_mode))

    def test_desktop_files_from_the_prefix_are_ignored(self):
        self.add_exe()
        (self.programs / "Evil.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Evil\nExec=/bin/sh -c 'touch /tmp/pwned'\n")
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        files = self.entries()
        self.assertEqual(len(files), 1)
        self.assertNotIn("/bin/sh", files[0].read_text())
        self.assertNotIn("pwned", files[0].read_text())

    def test_huge_link_and_non_exe_targets_are_ignored(self):
        self.add_exe()
        path = self.programs / "Huge.lnk"
        path.write_bytes(shell_link(r"C:\Program Files\Tool\Tool.exe") + b"\0" * (1024 * 1024))
        (self.programs / "Readme.lnk").write_bytes(shell_link(r"C:\Program Files\Tool\readme.txt"))
        (self.programs / "Uninstall.lnk").write_bytes(shell_link(r"C:\Program Files\Tool\uninstall.exe"))
        (self.drive / "Program Files/Tool/readme.txt").write_text("read me")
        (self.drive / "Program Files/Tool/uninstall.exe").write_bytes(b"MZ")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertEqual(self.entries(), [])

    def test_long_names_are_bounded(self):
        self.add_exe()
        self.add_lnk("A" * 200, r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        name = next(line for line in self.entries()[0].read_text().splitlines() if line.startswith("Name="))
        self.assertLessEqual(len(name), 5 + 120)

    def test_the_directory_entry_cap_stops_the_scan(self):
        self.add_exe()
        for number in range(20):
            self.add_lnk("L%02d" % number, r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.SCAN_ENTRIES_MAX = 5
        mod.SCAN_SECONDS_MAX = 60
        self.assertEqual(len(mod.scan_start_menu(str(self.prefix))), 5)

    def test_the_file_cap_keeps_existing_entries_and_warns_once(self):
        self.add_exe("Program Files/A/A.exe")
        self.add_exe("Program Files/B/B.exe")
        self.add_exe("Program Files/C/C.exe")
        self.add_lnk("A", r"C:\Program Files\A\A.exe")
        self.add_lnk("B", r"C:\Program Files\B\B.exe")
        self.add_lnk("C", r"C:\Program Files\C\C.exe")
        mod = load()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (3, 0))
        (self.programs / "C.lnk").unlink()
        mod.SCAN_FILES_MAX = 1
        mod.SCAN_SECONDS_MAX = 60
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 0))
        self.assertEqual(len(self.entries()), 3)
        self.assertEqual(len([line for line in errors.getvalue().splitlines() if "safety limit" in line]), 1)

    def test_the_total_byte_cap_stops_the_scan(self):
        self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.SCAN_BYTES_MAX = 1
        mod.SCAN_SECONDS_MAX = 60
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 0))
        self.assertEqual(self.entries(), [])
        self.assertIn("safety limit", errors.getvalue())

    def test_the_elapsed_time_cap_stops_the_scan(self):
        self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.SCAN_SECONDS_MAX = -1
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 0))
        self.assertEqual(self.entries(), [])
        self.assertIn("safety limit", errors.getvalue())

    def test_dir_size_is_bounded_by_entries_and_time(self):
        folder = self.home / "many"
        folder.mkdir()
        for number in range(200):
            (folder / ("f%03d" % number)).write_bytes(b"x")
        mod = load()
        mod.DIR_SIZE_ENTRIES = 10
        mod.DIR_SIZE_SECONDS = 60
        self.assertLessEqual(mod.dir_size(str(folder)), 10)
        mod.DIR_SIZE_ENTRIES = 10000
        mod.DIR_SIZE_SECONDS = -1
        self.assertEqual(mod.dir_size(str(folder)), 0)

    def test_removing_the_shortcut_removes_the_entry(self):
        self.add_exe()
        lnk = self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        self.assertEqual(len(self.entries()), 1)
        lnk.unlink()
        self.assertEqual(mod.reconcile_menu(str(self.home), str(self.prefix)), (0, 1))
        self.assertEqual(self.entries(), [])

    def test_remove_menu_command_accepts_a_prefix_or_a_program(self):
        self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        mod = load()
        mod.reconcile_menu(str(self.home), str(self.prefix))
        r = self.run_it("--remove-menu", str(self.prefix))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("removed 1 menu entry", r.stdout)
        self.assertEqual(self.entries(), [])
        mod.reconcile_menu(str(self.home), str(self.prefix))
        r = self.run_it("--remove-menu", str(self.drive / "Program Files/Tool/Tool.exe"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.entries(), [])

    def test_a_successful_run_writes_the_entry(self):
        target = self.add_exe()
        self.add_lnk("Tool", r"C:\Program Files\Tool\Tool.exe")
        open(str(self.prefix) + ".ready", "w").close()
        r = self.run_it("--sandbox", "none", str(target))
        self.assertEqual(r.returncode, 0, r.stderr)
        files = self.entries()
        self.assertEqual(len(files), 1)
        self.assertIn('Exec=/usr/local/bin/fz-wine-run --menu "%s"' % os.path.realpath(target),
                      files[0].read_text())

    def test_successful_runs_reconcile_and_no_menu_skips(self):
        mod = load()
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(mod, "reconcile_menu", return_value=(1, 0)) as rec, \
                mock.patch.object(mod, "home_is_persistent", return_value=True):
            self.assertEqual(mod.main(["--wine", self.wine, "--sandbox", "none", str(self.exe)]), 0)
            rec.assert_called_once()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "reconcile_menu") as rec:
            self.assertEqual(mod.main(["--wine", self.wine, "--sandbox", "none", "--no-menu",
                                       str(self.exe)]), 0)
            rec.assert_not_called()

    def test_a_failed_run_does_not_change_the_menu(self):
        mod = load()
        prefix = self.dry()["prefix"]
        os.makedirs(prefix)
        open(prefix + ".ready", "w").close()
        env = dict(self.env, FZ_FAKE_EXIT="7")
        with mock.patch.dict(os.environ, env), mock.patch.object(mod, "reconcile_menu") as rec:
            self.assertEqual(mod.main(["--wine", self.wine, "--sandbox", "none", str(self.exe)]), 7)
            rec.assert_not_called()


if __name__ == "__main__":
    unittest.main()
