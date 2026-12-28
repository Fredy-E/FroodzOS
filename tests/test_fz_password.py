#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-password, the password service, sudoers, getty drop-ins, test window and sudo -n callers."""
import importlib.machinery
import importlib.util
import io
import os
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
TOOL = OVL / "usr/local/sbin/fz-password"
GETTY = OVL / "usr/local/sbin/fz-getty-autologin"
SUDOERS = OVL / "etc/sudoers.d/froodzos-live"
UNIT = OVL / "etc/systemd/system/fz-password.service"
APPLY_UNIT = OVL / "etc/systemd/system/fz-password-apply.service"
DROP1 = OVL / "etc/systemd/system/getty@tty1.service.d/95-fz-no-root-autologin.conf"
DROP2 = OVL / "etc/systemd/system/getty@tty2.service.d/95-fz-no-root-autologin.conf"
ACCEPT = OVL / "usr/local/bin/fz-accept"
ALL_PATH = OVL / "usr/local/bin/fz-04-all"
DOC = ROOT / "docs/PASSWORD.md"
POSIX = sys.platform != "win32"
if POSIX:
    import pty
else:
    pty = None


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


ACCEPT_MOD = load("fz_accept_password_test", ACCEPT)
ALL_MOD = load("fz_all_password_test", ALL_PATH)
FZP = load("fz_password_test_mod", TOOL) if POSIX else None


def is_root():
    return getattr(os, "geteuid", lambda: 0)() == 0


def have_sudo():
    if is_root():
        return True
    if not shutil.which("sudo"):
        return False
    try:
        return subprocess.run(["sudo", "-n", "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


HAS_ROOT = POSIX and have_sudo()


def root_run(args, input_text=None, timeout=60, env=None):
    cmd = list(args) if is_root() else ["sudo", "-n"] + list(args)
    return subprocess.run(cmd, input=input_text, capture_output=True, text=True, timeout=timeout, env=env)


def non_root_cmd(argv, env):
    """A command that runs fz-password without root: directly when already unprivileged, else via setpriv nobody."""
    if not is_root():
        return argv, env
    setpriv = shutil.which("setpriv")
    if not setpriv:
        return None, env
    return [setpriv, "--reuid=65534", "--regid=65534", "--clear-groups"] + argv, env


FAKE_CHPASSWD = '''#!/usr/bin/env python3
import os, sys
data = sys.stdin.read().strip()
log = os.environ.get("FZ_TEST_CHPASSWD_LOG")
if log:
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(data + "\\n")
argv_log = os.environ.get("FZ_TEST_CHPASSWD_ARGV")
if argv_log:
    with open(argv_log, "w", encoding="utf-8") as fh:
        fh.write(repr(sys.argv))
path = os.environ.get("FZ_PASSWORD_SHADOW")
if not data or not path:
    sys.exit(0)
name, sep, value = data.partition(":")
if not sep:
    sys.exit(1)
with open(path, encoding="utf-8") as fh:
    lines = fh.readlines()
out = []
for line in lines:
    fields = line.rstrip("\\n").split(":")
    if fields and fields[0] == name and len(fields) > 1:
        fields[1] = value
        line = ":".join(fields) + "\\n"
    out.append(line)
with open(path, "w", encoding="utf-8") as fh:
    fh.writelines(out)
sys.exit(0)
'''


class Fixture:
    """Temporary shadow, persistent partition, xdg folder, fake chpasswd and test hooks."""
    HOOKS = ("FZ_PASSWORD_SHADOW", "FZ_PASSWORD_PERSIST", "FZ_PASSWORD_XDG_DIR", "FZ_PASSWORD_SUDOERS_TEST",
             "FZ_PASSWORD_CMDLINE", "FZ_PASSWORD_REQUEST", "FZ_TEST_CHPASSWD_LOG", "FZ_TEST_CHPASSWD_ARGV",
             "FZ_PASSWORD_TTY", "FZ_PASSWORD_TIMEOUT", "FZ_PASSWORD_USER")

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.shadow = self.tmp / "shadow"
        self.shadow.write_text("root:*:19000:0:99999:7:::\nlive:!:19000:0:99999:7:::\n")
        os.chmod(self.shadow, 0o600)
        self.persist = self.tmp / "persist"
        self.persist.mkdir()
        self.xdg = self.tmp / "xdg"
        self.xdg.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.sudoers = self.tmp / "sudoers.d" / "zz-fz-test"
        self.cmdline = self.tmp / "cmdline"
        self.cmdline.write_text("quiet\n")
        self.request = self.tmp / "request.json"
        self.chpasswd_log = self.tmp / "chpasswd.log"
        self.chpasswd_log.write_text("")
        os.chmod(self.chpasswd_log, 0o600)
        self.chpasswd_argv = self.tmp / "chpasswd.argv"
        self.chpasswd_argv.write_text("")
        os.chmod(self.chpasswd_argv, 0o600)
        fake = self.bin / "chpasswd"
        fake.write_text(FAKE_CHPASSWD)
        fake.chmod(0o755)

    def env(self, **extra):
        base = dict(os.environ)
        base.update({
            "FZ_PASSWORD_SHADOW": str(self.shadow),
            "FZ_PASSWORD_PERSIST": str(self.persist),
            "FZ_PASSWORD_XDG_DIR": str(self.xdg),
            "FZ_PASSWORD_SUDOERS_TEST": str(self.sudoers),
            "FZ_PASSWORD_CMDLINE": str(self.cmdline),
            "FZ_PASSWORD_REQUEST": str(self.request),
            "FZ_TEST_CHPASSWD_LOG": str(self.chpasswd_log),
            "FZ_TEST_CHPASSWD_ARGV": str(self.chpasswd_argv),
            "PATH": str(self.bin) + os.pathsep + (os.environ.get("PATH") or "/usr/bin:/bin"),
        })
        base.update({k: str(v) for k, v in extra.items() if v is not None})
        return base

    def command(self, argv, **extra):
        env = self.env(**extra)
        base = [sys.executable, "-B", str(TOOL)] + list(argv)
        if is_root():
            return base, env
        hook_env = ["%s=%s" % (k, env[k]) for k in self.HOOKS if k in env]
        return ["sudo", "-n", "env"] + hook_env + ["PATH=" + env["PATH"]] + base, None

    def run(self, argv, timeout=60, **extra):
        cmd, env = self.command(argv, **extra)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as exc:
            return 124, (exc.stdout or "") + (exc.stderr or ""), ""
        return proc.returncode, proc.stdout or "", proc.stderr or ""

    def shadow_field(self, user="live"):
        for line in self.shadow.read_text().splitlines():
            parts = line.split(":")
            if parts and parts[0] == user and len(parts) > 1:
                return parts[1]
        return None

    def chpasswd_lines(self):
        return [ln for ln in self.chpasswd_log.read_text().splitlines() if ln.strip()]

    def set_shadow_field(self, value, user="live"):
        lines = []
        for line in self.shadow.read_text().splitlines(True):
            parts = line.rstrip("\n").split(":")
            if parts and parts[0] == user and len(parts) > 1:
                parts[1] = value
                line = ":".join(parts) + "\n"
            lines.append(line)
        self.shadow.write_text("".join(lines))


def cleanup_tmp(path):
    if is_root():
        shutil.rmtree(str(path), ignore_errors=True)
    elif shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], stdout=subprocess.DEVNULL,
                                                 stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(["sudo", "-n", "rm", "-rf", str(path)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    else:
        shutil.rmtree(str(path), ignore_errors=True)


class PtyProc:
    def __init__(self, master, slave, proc):
        self.master = master
        self.slave = slave
        self.proc = proc
        self.master_closed = False

    def read_until(self, needles, timeout=10.0):
        """Read in a loop until one of needles arrives; never one read only."""
        needles = [n.encode() if isinstance(n, str) else n for n in needles]
        data = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(n in data for n in needles):
                return data
            ready, _, _ = select.select([self.master], [], [], 0.05)
            if ready:
                try:
                    chunk = os.read(self.master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                data += chunk
                continue
            if self.proc.poll() is not None:
                ready, _, _ = select.select([self.master], [], [], 0.05)
                if ready:
                    try:
                        chunk = os.read(self.master, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    data += chunk
                    continue
                break
        return data

    def send(self, text):
        os.write(self.master, text.encode("utf-8"))

    def close_master(self):
        if not self.master_closed:
            self.master_closed = True
            for fd in (self.master, self.slave):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def finish(self, timeout=20.0):
        try:
            out, err = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, err = self.proc.communicate(timeout=5)
        self.close_master()
        return self.proc.returncode, (out or b"").decode("utf-8", "replace"), \
            (err or b"").decode("utf-8", "replace")


def spawn_tty(fixture, argv, **extra):
    if not POSIX:
        raise unittest.SkipTest("needs a POSIX pseudo-terminal")
    master, slave = pty.openpty()
    path = os.ttyname(slave)
    values = dict(extra)
    values["FZ_PASSWORD_TTY"] = path
    cmd, env = fixture.command(argv, **values)
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    return PtyProc(master, slave, proc)


def root_install_file(fixture, dest, content, mode=0o600):
    src = fixture.tmp / ("src-%s" % os.urandom(4).hex())
    src.write_text(content)
    os.chmod(src, 0o600)
    r = root_run(["cp", str(src), str(dest)])
    if r.returncode != 0:
        raise RuntimeError("cp failed: %s %s" % (r.stdout, r.stderr))
    src.unlink()
    r = root_run(["chown", "root:root", str(dest)])
    if r.returncode != 0:
        raise RuntimeError("chown failed: %s" % r.stderr)
    r = root_run(["chmod", format(mode, "o"), str(dest)])
    if r.returncode != 0:
        raise RuntimeError("chmod failed: %s" % r.stderr)


def root_make_auth(fixture):
    auth = fixture.persist / "auth"
    for cmd in (["mkdir", "-p", str(auth)], ["chown", "root:root", str(auth)], ["chmod", "700", str(auth)]):
        r = root_run(cmd)
        if r.returncode != 0:
            raise RuntimeError("%s failed: %s" % (cmd[0], r.stderr))
    return auth


def visudo_path():
    found = shutil.which("visudo")
    if found:
        return found
    for p in ("/usr/sbin/visudo", "/usr/bin/visudo", "/sbin/visudo"):
        if os.path.isfile(p):
            return p
    return ""


@unittest.skipUnless(POSIX, "overlay scripts and tests need a POSIX host")
class SudoersAndPolicy(unittest.TestCase):
    def test_sudoers_is_valid_and_grants_nothing_beyond_the_two_exact_commands(self):
        text = SUDOERS.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", text)
        self.assertIn("Defaults:live env_reset", text)
        self.assertIn("Defaults:live !setenv", text)
        self.assertNotIn("SETENV", text)
        self.assertIn("live ALL=(ALL) ALL", text)
        nopasswd = [line.strip() for line in text.splitlines()
                    if "NOPASSWD" in line and not line.lstrip().startswith("#")]
        self.assertEqual(len(nopasswd), 2, nopasswd)
        self.assertEqual(set(nopasswd), {
            "live ALL=(ALL) NOPASSWD: /usr/local/sbin/fz-sound-setup \"\"",
            "live ALL=(ALL) NOPASSWD: /usr/bin/systemctl kill -s USR1 fz-smartlog",
        })
        for line in nopasswd:
            self.assertNotIn("NOPASSWD: ALL", line)
            self.assertNotIn(",", line.split("NOPASSWD:", 1)[1])
        visudo = visudo_path()
        if visudo:
            check = subprocess.run([visudo, "-cf", str(SUDOERS)], capture_output=True, text=True, timeout=30)
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_sound_setup_cannot_be_steered_by_caller_environment_under_nopasswd(self):
        script = (OVL / "usr/local/sbin/fz-sound-setup").read_text(encoding="utf-8")
        self.assertIn("FZ_SOUND_TEST", script)
        self.assertIn("FZ_SOUND_LOG", script)
        # Both variables are read from the environment; sudoers forces env_reset and forbids setenv.
        sudoers = SUDOERS.read_text(encoding="utf-8")
        self.assertIn("Defaults:live env_reset", sudoers)
        self.assertIn("Defaults:live !setenv", sudoers)
        self.assertIn("NOPASSWD: /usr/local/sbin/fz-sound-setup \"\"", sudoers)
        self.assertNotIn("NOPASSWD: /usr/local/sbin/fz-sound-setup *", sudoers)
        self.assertNotIn("NOPASSWD: /usr/local/sbin/fz-sound-setup ALL", sudoers)

    def test_polkit_rules_only_open_the_read_only_mount_action(self):
        rules = sorted((OVL / "etc/polkit-1/rules.d").glob("*"))
        self.assertEqual([p.name for p in rules], ["90-froodzos-mount-internal.rules"])
        text = rules[0].read_text(encoding="utf-8")
        code = [line for line in text.splitlines() if not line.strip().startswith("//")]
        self.assertIn("org.freedesktop.udisks2.filesystem-mount-system", "".join(code))
        for other in ("modify-device", "format", "unmount", "eject", "org.freedesktop.login1"):
            self.assertNotIn(other, "\n".join(code))


@unittest.skipUnless(POSIX, "reads unit files and scripts")
class UnitsAndDropins(unittest.TestCase):
    def test_password_first_boot_service_is_oneshot_on_console_before_desktop(self):
        text = UNIT.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        self.assertIn("Type=oneshot", text)
        self.assertIn("ExecStart=/usr/local/sbin/fz-password first-boot", text)
        self.assertIn("After=local-fs.target fz-persist.service", text)
        for before in ("kestrel-graphics.service", "kestrel-graphics-sddm.service", "sddm.service",
                       "display-manager.service", "getty.target", "getty@tty1.service", "getty@tty2.service"):
            self.assertRegex(text, r"(?m)^Before=.*\b%s" % re.escape(before))
        self.assertIn("TTYPath=/dev/console", text)
        self.assertNotIn("TTYVTDisconnect", text)   # not a systemd setting
        self.assertRegex(text, r"(?m)^StandardInput=tty-force$")
        self.assertRegex(text, r"(?m)^StandardOutput=tty$")
        self.assertIn("ConditionKernelCommandLine=kestrel_graphics=1", text)
        self.assertIn("WantedBy=multi-user.target", text)

    def test_apply_service_runs_before_the_question_and_the_desktop(self):
        text = APPLY_UNIT.read_text(encoding="utf-8")
        self.assertIn("ExecStart=-/usr/local/sbin/fz-password apply", text)
        self.assertIn("After=local-fs.target fz-persist.service", text)
        self.assertIn("Before=fz-password.service", text)
        self.assertIn("kestrel-graphics.service", text)
        self.assertIn("WantedBy=multi-user.target", text)

    def test_dropins_replace_root_autologin_after_90_and_keep_recovery_console(self):
        """systemd merges drop-ins with the same filename only from the highest-priority directory
        (/etc over /run over /usr/lib), then sorts all different filenames lexically.  The hooks
        write 90-kestrel-live.conf into /etc/systemd/system/getty@ttyN.service.d at boot; our 95
        file in the same directory sorts after it and replaces ExecStart.  On tty2 the whole unit
        only exists in desktop sessions (kestrel_graphics=1).  On tty1 a false Unit condition would
        skip the unit entirely, so the helper script branches on the kernel line instead: desktop
        gets normal agetty, recovery (kestrel_graphics=0) keeps the root kestrel-text-login."""
        t1 = DROP1.read_text(encoding="utf-8")
        t2 = DROP2.read_text(encoding="utf-8")
        for text in (t1, t2):
            self.assertNotIn("--autologin", text)
            self.assertIn("ExecStart=\n", text)
            self.assertIn("ExecStart=-/usr/local/sbin/fz-getty-autologin %I ${TERM}", text)
        self.assertNotIn("ConditionKernelCommandLine", t1)
        self.assertIn("ConditionKernelCommandLine=kestrel_graphics=1", t2)
        helper = GETTY.read_text(encoding="utf-8")
        self.assertIn("SPDX-License-Identifier: GPL-2.0-or-later", helper)
        self.assertIn('*" kestrel_graphics=1 "*)', helper)
        self.assertIn('[ "$tty" = tty1 ] && [ "$graphics" = 0 ]', helper)
        self.assertIn("--autologin root", helper)
        self.assertIn("--login-program /usr/local/sbin/kestrel-text-login", helper)
        self.assertIn("exec /usr/bin/agetty --noclear -", helper)
        graphics_hook = (ROOT / "builder/initcpio/hooks/kestrel_graphics").read_text(encoding="utf-8")
        text_hook = (ROOT / "builder/initcpio/hooks/kestrel_text").read_text(encoding="utf-8")
        self.assertIn("getty@tty2.service.d/90-kestrel-live.conf", graphics_hook)
        self.assertIn("90-kestrel-live.conf", text_hook)
        self.assertIn("--autologin root", (ROOT / "builder/diagnostics/kestrel-graphics-tty2.conf").read_text())
        self.assertIn("--autologin root", (ROOT / "builder/diagnostics/kestrel-text-getty.conf").read_text())
        self.assertLess("90-kestrel-live.conf", DROP1.name)
        self.assertLess("90-kestrel-live.conf", DROP2.name)


class RootCase(unittest.TestCase):
    def setUp(self):
        if not HAS_ROOT:
            self.skipTest("needs root or passwordless sudo for the fz-password root commands")
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-pw-"))
        self.addCleanup(cleanup_tmp, self.tmp)
        self.f = Fixture(self.tmp)


@unittest.skipUnless(POSIX, "needs a POSIX host")
class HashFileRefusals(RootCase):
    def valid_hash(self):
        return FZP.hash_password("Fz-Fake-Hash-Valid-1")

    def assert_apply_refused(self, why_part):
        rc, out, err = self.f.run(["apply"])
        self.assertNotEqual(rc, 0)
        self.assertIn(why_part, err)
        self.assertEqual(self.f.chpasswd_lines(), [])
        self.assertEqual(self.f.shadow_field(), "!")
        return out, err

    def test_valid_hash_is_applied_from_stdin_and_never_printed(self):
        auth = root_make_auth(self.f)
        value = self.valid_hash()
        root_install_file(self.f, auth / "live.hash", value + "\n", 0o600)
        rc, out, err = self.f.run(["apply"])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.f.chpasswd_lines(), ["live:" + value])
        self.assertEqual(self.f.shadow_field(), value)
        self.assertNotIn(value, out + err)
        stat_out = root_run(["stat", "-c", "%a %u %g", str(auth / "live.hash")]).stdout.strip()
        self.assertEqual(stat_out, "600 0 0")
        auth_stat = root_run(["stat", "-c", "%a %u %g", str(auth)]).stdout.strip()
        self.assertEqual(auth_stat, "700 0 0")
        self.assertNotIn(value, self.f.chpasswd_argv.read_text())

    def test_refuses_a_symlink_hash_file(self):
        auth = root_make_auth(self.f)
        real = self.f.persist / "real.hash"
        root_install_file(self.f, real, self.valid_hash() + "\n", 0o600)
        r = root_run(["ln", "-s", str(real), str(auth / "live.hash")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assert_apply_refused("symlink")

    def test_refuses_a_hash_file_not_owned_by_root(self):
        auth = root_make_auth(self.f)
        src = self.f.tmp / "user-owned.hash"
        src.write_text(self.valid_hash() + "\n")
        os.chmod(src, 0o600)
        r = root_run(["mv", str(src), str(auth / "live.hash")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assert_apply_refused("not owned by root")

    def test_refuses_a_hash_file_writable_by_others(self):
        auth = root_make_auth(self.f)
        root_install_file(self.f, auth / "live.hash", self.valid_hash() + "\n", 0o666)
        self.assert_apply_refused("writable by others")

    def test_refuses_a_hash_file_that_is_not_a_well_formed_crypt_string(self):
        auth = root_make_auth(self.f)
        for bad in ("not-a-hash\n", "$6$salt$hash\n", "$y$broken\n", "\n"):
            with self.subTest(value=bad.strip()):
                root_install_file(self.f, auth / "live.hash", bad, 0o600)
                self.assert_apply_refused("not a well-formed crypt string")

    def test_missing_hash_leaves_password_unset_and_turns_screen_lock_off(self):
        root_make_auth(self.f)
        rc, out, err = self.f.run(["apply"])
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.f.chpasswd_lines(), [])
        self.assertEqual(self.f.shadow_field(), "!")
        ks = (self.f.xdg / "kscreenlockerrc").read_text(encoding="utf-8")
        kg = (self.f.xdg / "kdeglobals").read_text(encoding="utf-8")
        self.assertIn("[Daemon][$i]", ks)
        self.assertIn("Autolock=false", ks)
        self.assertIn("LockOnResume=false", ks)
        self.assertIn("[KDE Action Restrictions][$i]", kg)
        self.assertIn("action/lock_screen=false", kg)

    def test_applying_a_password_removes_only_our_lock_block_and_keeps_other_config(self):
        root_make_auth(self.f)
        kg = self.f.xdg / "kdeglobals"
        kg.write_text("[KDE]\nfoo=1\n")
        rc, out, err = self.f.run(["apply"])
        self.assertEqual(rc, 0, out + err)
        self.assertIn("action/lock_screen=false", kg.read_text(encoding="utf-8"))
        root_install_file(self.f, root_make_auth(self.f) / "live.hash", self.valid_hash() + "\n", 0o600)
        rc, out, err = self.f.run(["apply"])
        self.assertEqual(rc, 0, out + err)
        self.assertFalse((self.f.xdg / "kscreenlockerrc").exists())
        remaining = kg.read_text(encoding="utf-8")
        self.assertIn("foo=1", remaining)
        self.assertNotIn("FROODZOS-NO-PASSWORD", remaining)
        self.assertNotIn("action/lock_screen=false", remaining)

    def test_status_never_prints_the_hash_or_password(self):
        auth = root_make_auth(self.f)
        value = self.valid_hash()
        root_install_file(self.f, auth / "live.hash", value + "\n", 0o600)
        self.f.set_shadow_field(value)
        rc, out, err = self.f.run(["status"])
        self.assertEqual(rc, 0, out + err)
        self.assertIn("password set", out)
        self.assertIn("stored hash: valid", out)
        self.assertNotIn(value, out + err)
        rc, out, err = self.f.run(["status"], FZ_PASSWORD_PERSIST=str(self.f.tmp / "absent"))
        self.assertEqual(rc, 0)
        self.assertIn("stored hash: not mounted", out)
        self.assertNotIn(value, out + err)


class PtyRootCase(RootCase):
    def spawn(self, argv, **extra):
        return spawn_tty(self.f, argv, **extra)

    def finish_ok(self, pty_proc, chunks, expect):
        rc, stdout, stderr = pty_proc.finish()
        text = b"".join(chunks).decode("utf-8", "replace")
        self.assertEqual(rc, 0, text + stdout + stderr)
        self.assertIn(expect, text + stdout + stderr)
        return text, stdout, stderr


@unittest.skipUnless(POSIX, "needs a POSIX pseudo-terminal")
class FirstBootPty(PtyRootCase):
    def test_matching_entry_sets_password_and_saves_hash_with_persistence(self):
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        self.assertIn("Choose a password for FroodzOS", c1.decode())
        p.send("Fz-Fake-Pass-123\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Pass-123\n")
        c3 = p.read_until(["Password saved"], timeout=15)
        text, _, _ = self.finish_ok(p, [c1, c2, c3], "Password saved")
        self.assertNotIn("Fz-Fake-Pass-123", text)
        field = self.f.shadow_field()
        self.assertTrue(field.startswith("$y$"), field)
        self.assertEqual(FZP.validate_hash_text(field)[1], "")
        self.assertEqual(self.f.chpasswd_lines(), ["live:" + field])
        hash_file = self.f.persist / "auth" / "live.hash"
        self.assertEqual(root_run(["test", "-f", str(hash_file)]).returncode, 0)
        self.assertEqual(root_run(["stat", "-c", "%a %u %g", str(hash_file)]).stdout.strip(), "600 0 0")
        self.assertEqual(root_run(["cat", str(hash_file)]).stdout.strip(), field)
        self.assertFalse((self.f.xdg / "kscreenlockerrc").exists())
        self.assertFalse((self.f.xdg / "kdeglobals").exists())

    def test_messages_are_off_only_while_the_question_is_there(self):
        import io
        from unittest import mock
        printk = self.f.tmp / "printk"
        cases = (("quiet systemd.show_status=1", [21, 20]), ("systemd.show_status=0", [21]), ("quiet", [21]), ("x", [21, 20]))
        for cmdline, expected in cases:
            printk.write_text("4\t4\t1\t7\n")
            self.f.cmdline.write_text(cmdline + "\n")
            sent, screen, during = [], io.StringIO(), []
            env = {k: v for k, v in os.environ.items() if k != "FZ_PASSWORD_TTY"}
            env["FZ_PASSWORD_CMDLINE"] = str(self.f.cmdline)
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(FZP.QuietScreen, "PRINTK", str(printk)), \
                    mock.patch.object(FZP.os, "kill", lambda pid, sig: sent.append((pid, sig - FZP.signal.SIGRTMIN))), \
                    mock.patch.object(FZP.signal, "signal"):
                with self.assertRaises(SystemExit):
                    with FZP.QuietScreen(screen):
                        during.append(printk.read_text())
                        raise SystemExit(1)
            self.assertEqual(during, ["1"])
            self.assertEqual(printk.read_text(), "4")
            self.assertEqual(sent, [(1, n) for n in expected], cmdline)
            self.assertEqual(screen.getvalue(), "\033[2J\033[H")

    def test_the_replaced_console_of_the_tests_leaves_systemd_alone(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"FZ_PASSWORD_TTY": "/dev/null"}), mock.patch.object(FZP.os, "kill") as kill:
            with FZP.QuietScreen(None):
                pass
        kill.assert_not_called()

    def test_matching_entry_without_persistence_is_session_only(self):
        absent = self.f.tmp / "no-persist"
        p = self.spawn(["first-boot"], FZ_PASSWORD_PERSIST=str(absent))
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Pass-456\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Pass-456\n")
        c3 = p.read_until(["Password set for this session"], timeout=15)
        text, _, _ = self.finish_ok(p, [c1, c2, c3], "Password set for this session")
        self.assertNotIn("Fz-Fake-Pass-456", text)
        self.assertTrue(self.f.shadow_field().startswith("$y$"))
        self.assertFalse((absent / "auth").exists())

    def test_hash_goes_to_chpasswd_on_stdin_only(self):
        text = TOOL.read_text(encoding="utf-8")
        self.assertIn('["chpasswd", "-e"]', text)
        self.assertIn("input=data", text)
        self.assertNotIn("usermod", text)
        self.assertNotIn("pass" + "word=" + "pass" + "word", text)
        self.assertNotIn("print(encrypted", text)
        self.assertNotIn("print(hash", text)

    def test_mismatch_then_retry_succeeds(self):
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Mismatch-1\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Mismatch-2\n")
        c3 = p.read_until(["did not match"])
        c4 = p.read_until(["Password: "])
        p.send("Fz-Fake-Retry-789\n")
        c5 = p.read_until(["again: "])
        p.send("Fz-Fake-Retry-789\n")
        c6 = p.read_until(["Password saved"], timeout=15)
        self.finish_ok(p, [c1, c2, c3, c4, c5, c6], "Password saved")
        self.assertEqual(self.f.chpasswd_lines(), ["live:" + self.f.shadow_field()])
        self.assertNotIn("Fz-Fake-Mismatch", self.f.chpasswd_log.read_text())

    def test_too_short_password_is_refused_and_asked_again(self):
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        p.send("abc\n")
        c2 = p.read_until(["too short"])
        c3 = p.read_until(["Password: "])
        p.send("Fz-Fake-Long-123\n")
        c4 = p.read_until(["again: "])
        p.send("Fz-Fake-Long-123\n")
        c5 = p.read_until(["Password saved"], timeout=15)
        self.finish_ok(p, [c1, c2, c3, c4, c5], "Password saved")
        self.assertNotIn("abc", "".join(x.decode() for x in [c2]))

    def test_empty_input_skips_and_leaves_administrator_rights_off(self):
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        p.send("\n")
        c2 = p.read_until(["No password set: administrator rights are off"], timeout=10)
        self.finish_ok(p, [c1, c2], "No password set: administrator rights are off")
        self.assertEqual(self.f.shadow_field(), "!")
        self.assertEqual(self.f.chpasswd_lines(), [])
        self.assertTrue((self.f.xdg / "kscreenlockerrc").exists())
        self.assertTrue((self.f.xdg / "kdeglobals").exists())

    def test_timeout_without_a_key_skips(self):
        p = self.spawn(["first-boot"], FZ_PASSWORD_TIMEOUT="0.4")
        c1 = p.read_until(["Password: "])
        started = time.monotonic()
        c2 = p.read_until(["No password set: administrator rights are off"], timeout=6)
        self.assertGreaterEqual(time.monotonic() - started, 0.25)
        self.finish_ok(p, [c1, c2], "No password set: administrator rights are off")
        self.assertEqual(self.f.shadow_field(), "!")
        self.assertEqual(self.f.chpasswd_lines(), [])

    def test_end_of_file_skips(self):
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        p.close_master()
        stdout, stderr = p.proc.communicate(timeout=15)
        rc = p.proc.returncode
        out = (stdout or b"").decode("utf-8", "replace") + (stderr or b"").decode("utf-8", "replace")
        self.assertEqual(rc, 0, out)
        self.assertIn("No password set: administrator rights are off", out)
        self.assertEqual(self.f.shadow_field(), "!")
        self.assertEqual(self.f.chpasswd_lines(), [])

    def test_pending_test_request_skips_the_question(self):
        self.f.request.write_text('{"version": 1}\n')
        self.f.cmdline.write_text("quiet kestrel_graphics=1 fz_test_autorun=1\n")
        rc, out, err = self.f.run(["first-boot"])
        self.assertEqual(rc, 0, out + err)
        self.assertIn("automatic test requested", err)
        self.assertNotIn("Choose a password for FroodzOS", out + err)
        self.assertEqual(self.f.shadow_field(), "!")
        self.assertEqual(self.f.chpasswd_lines(), [])

    def test_second_half_of_the_hands_off_test_skips_the_question(self):
        self.write_test_state('{"version": 1, "stage": "boot1-done", "created_epoch": %d}' % (time.time() - 300))
        rc, out, err = self.f.run(["first-boot"])
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("Choose a password for FroodzOS", out + err)
        self.assertEqual(self.f.shadow_field(), "!")

    def write_test_state(self, text):
        accept = str(self.f.persist / "accept")
        self.assertEqual(root_run(["mkdir", "-p", accept]).returncode, 0)
        local = Path(self.f.cmdline).parent / "state-to-copy.json"
        local.write_text(text)
        self.assertEqual(root_run(["cp", str(local), accept + "/fz-04-all.json"]).returncode, 0)

    def test_a_left_over_test_state_does_not_suppress_the_question(self):
        # laptop, 2026-12-28: the state of the 0.4 test that had ended in the recovery entry was still there
        now = time.time()
        for text in ('{"version": 1, "stage": "recovery-pending", "created_epoch": %d}' % now,
                     '{"version": 1, "stage": "boot2-running", "created_epoch": %d}' % now,
                     '{"version": 1, "stage": "boot1-done", "created_epoch": %d}' % (now - 7 * 3600),
                     '{"version": 1, "stage": "boot1-done"}', '[]', ''):
            with self.subTest(state=text):
                self.write_test_state(text)
                p = self.spawn(["first-boot"])
                c1 = p.read_until(["Password: "])
                p.send("\n")
                c2 = p.read_until(["No password set: administrator rights are off"], timeout=10)
                self.finish_ok(p, [c1, c2], "No password set: administrator rights are off")

    def test_the_test_state_rules_match_fz_04_all(self):
        base = ROOT / "builder/public-image/rootfs-overlay/usr/local"
        runner = (base / "bin/fz-04-all").read_text(encoding="utf-8")
        self.assertRegex(runner, r"(?m)^STATE_VERSION = 1$")
        self.assertRegex(runner, r"(?m)^MAX_STATE_AGE_S = 6 \* 3600\b")
        self.assertIn('state.get("stage") != "boot1-done"', runner)
        self.assertRegex((base / "sbin/fz-password").read_text(encoding="utf-8"), r"(?m)^TEST_STATE_MAX_AGE_S = 6 \* 3600\b")

    def test_the_question_comes_before_the_test_services_use_up_the_request(self):
        unit = (ROOT / "builder/public-image/rootfs-overlay/etc/systemd/system/fz-password.service").read_text(encoding="utf-8")
        for name in ("fz-04-autorun.service", "fz-04-all-resume.service", "fz-04-recovery-autorun.service"):
            self.assertRegex(unit, r"(?m)^Before=.*\b" + name.replace(".", r"\."))

    def test_the_image_recipe_removes_the_shared_password_and_the_open_rule(self):
        text = (ROOT / "builder/public-image/build-root.sh").read_text(encoding="utf-8")
        for part in ('rm -f "$BASE/merged/etc/sudoers.d/live"', "s/^live:[^:]*:/live:!:/",
                     "still has a password", "password-free sudo rule is still",
                     "etc/sudoers.d/froodzos-live) mode=440"):
            self.assertIn(part, text)

    def test_the_own_password_is_parked_unless_the_build_asks_for_it(self):
        text = (ROOT / "builder/public-image/build-root.sh").read_text(encoding="utf-8")
        start = text.index('if [ "${FZ_OWN_PASSWORD:-0}" = 1 ]; then')
        own, parked = text[start:text.index("\nfi\n", start)].split("\nelse\n")
        self.assertIn("multi-user.target.wants/$u.service", own)
        self.assertNotIn("ln -sf", parked)   # neither service is enabled
        self.assertIn('rm -f "$BASE/merged/etc/sudoers.d/froodzos-live"', parked)
        self.assertIn("an account other than live has a password", parked)
        self.assertEqual(text.count("fz-password-apply fz-password; do sudo ln"), 1)

    def test_no_password_or_hash_in_output_journal_arguments_or_world_readable_files(self):
        secret = "Fz-Fake-Scan-789"
        p = self.spawn(["first-boot"])
        c1 = p.read_until(["Password: "])
        proc_args = []
        try:
            proc_args.append(Path("/proc/%d/cmdline" % p.proc.pid).read_bytes().decode("utf-8", "replace"))
        except OSError:
            pass
        p.send(secret + "\n")
        c2 = p.read_until(["again: "])
        p.send(secret + "\n")
        c3 = p.read_until(["Password saved"], timeout=15)
        text, stdout, stderr = self.finish_ok(p, [c1, c2, c3], "Password saved")
        hash_value = self.f.chpasswd_lines()[0].split(":", 1)[1]
        self.assertTrue(hash_value.startswith("$y$"))
        self.assertNotIn(hash_value, self.f.chpasswd_argv.read_text())
        self.assertNotIn(secret, self.f.chpasswd_argv.read_text())
        for argv in proc_args:
            self.assertNotIn(secret, argv)
            self.assertNotIn(hash_value, argv)
        journal = stderr + stdout
        for blob in (text, journal):
            self.assertNotIn(secret, blob)
            self.assertNotIn(hash_value, blob)
        for dirpath, _dirs, files in os.walk(self.f.tmp):
            for name in files:
                path = os.path.join(dirpath, name)
                try:
                    mode = os.stat(path).st_mode
                except OSError:
                    continue
                if not (mode & 0o004):
                    continue
                try:
                    data = Path(path).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                self.assertNotIn(secret, data, path)
                self.assertNotIn(hash_value, data, path)
        lock = (self.f.xdg / "kscreenlockerrc")
        self.assertFalse(lock.exists())


@unittest.skipUnless(POSIX, "needs a POSIX pseudo-terminal")
class SetResetPty(PtyRootCase):
    def test_set_saves_new_hash_with_persistence_and_removes_lock_restriction(self):
        p = self.spawn(["set"])
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Set-123\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Set-123\n")
        c3 = p.read_until(["Password saved"], timeout=15)
        text, _, _ = self.finish_ok(p, [c1, c2, c3], "Password saved")
        self.assertNotIn("Fz-Fake-Set-123", text)
        field = self.f.shadow_field()
        self.assertTrue(field.startswith("$y$"))
        self.assertEqual(root_run(["cat", str(self.f.persist / "auth" / "live.hash")]).stdout.strip(), field)
        self.assertFalse((self.f.xdg / "kscreenlockerrc").exists())

    def test_set_without_persistence_changes_only_this_session(self):
        absent = self.f.tmp / "no-persist"
        p = self.spawn(["set"], FZ_PASSWORD_PERSIST=str(absent))
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Session-123\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Session-123\n")
        c3 = p.read_until(["Password set for this session"], timeout=15)
        self.finish_ok(p, [c1, c2, c3], "Password set for this session")
        self.assertTrue(self.f.shadow_field().startswith("$y$"))
        self.assertFalse((absent / "auth").exists())

    def test_reset_sets_password_and_saves_it_when_persistent(self):
        p = self.spawn(["reset"])
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Reset-123\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Reset-123\n")
        c3 = p.read_until(["Password saved"], timeout=15)
        self.finish_ok(p, [c1, c2, c3], "Password saved")
        field = self.f.shadow_field()
        self.assertEqual(root_run(["cat", str(self.f.persist / "auth" / "live.hash")]).stdout.strip(), field)

    def test_reset_without_persistence_warns_to_mount_it(self):
        absent = self.f.tmp / "no-persist"
        p = self.spawn(["reset"], FZ_PASSWORD_PERSIST=str(absent))
        c1 = p.read_until(["Password: "])
        p.send("Fz-Fake-Reset-456\n")
        c2 = p.read_until(["again: "])
        p.send("Fz-Fake-Reset-456\n")
        c3 = p.read_until(["No persistent partition is mounted"], timeout=15)
        self.finish_ok(p, [c1, c2, c3], "Password set for this session")
        self.assertFalse((absent / "auth").exists())

    def test_privileged_commands_refuse_non_root(self):
        env = self.f.env()
        for argv in (["first-boot"], ["apply"], ["set"], ["reset"], ["test-window", "open"]):
            with self.subTest(argv=argv):
                cmd, env2 = non_root_cmd([sys.executable, "-B", str(TOOL)] + argv, env)
                if cmd is None:
                    self.skipTest("setpriv is not available to drop root")
                proc = subprocess.run(cmd, capture_output=True, text=True, env=env2, timeout=30)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("needs root", proc.stderr)
        self.assertFalse(self.f.sudoers.exists())


@unittest.skipUnless(POSIX, "needs a POSIX host")
class TestWindow(RootCase):
    def test_open_writes_valid_0440_sudoers_and_close_removes_it(self):
        rc, out, err = self.f.run(["test-window", "open"])
        self.assertEqual(rc, 0, out + err)
        path = self.f.sudoers
        self.assertTrue(path.is_file())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o440)
        self.assertEqual(path.stat().st_uid, 0)
        self.assertEqual(path.stat().st_gid, 0)
        text = root_run(["cat", str(path)]).stdout
        self.assertIn("live ALL=(ALL) NOPASSWD: ALL", text)
        visudo = visudo_path()
        if visudo:
            check = root_run([visudo, "-cf", str(path)])
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertEqual(self.f.run(["test-window", "open"])[0], 0)
        self.assertEqual(self.f.run(["test-window", "close"])[0], 0)
        self.assertFalse(path.exists())
        self.assertEqual(self.f.run(["test-window", "close"])[0], 0)

    def test_test_window_refuses_non_root(self):
        env = self.f.env()
        cmd, env2 = non_root_cmd([sys.executable, "-B", str(TOOL), "test-window", "open"], env)
        if cmd is None:
            self.skipTest("setpriv is not available to drop root")
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env2, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("needs root", proc.stderr)
        self.assertFalse(self.f.sudoers.exists())

    def test_no_zz_fz_test_file_is_shipped_in_the_overlay(self):
        found = list(OVL.rglob("zz-fz-test*"))
        self.assertEqual(found, [])
        text = ALL_PATH.read_text(encoding="utf-8")
        self.assertIn("test-window", text)
        self.assertIn("close_test_window()", text)


FAKE_WINDOW_TOOL = '''#!/usr/bin/env python3
import os, sys
action = sys.argv[2] if len(sys.argv) > 2 else ""
with open(os.environ["FZ_TEST_WINDOW_LOG"], "a", encoding="utf-8") as fh:
    fh.write(action + "\\n")
marker = os.environ["FZ_TEST_WINDOW_MARKER"]
if action == "open":
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write("open\\n")
elif action == "close":
    try:
        os.unlink(marker)
    except FileNotFoundError:
        pass
sys.exit(0)
'''


class AllWindowCase(unittest.TestCase):
    def setUp(self):
        if not POSIX:
            self.skipTest("needs a POSIX host")
        self._tmp = tempfile.TemporaryDirectory(prefix="fz-all-window-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.persist = self.tmp / "persist"
        (self.persist / "accept").mkdir(parents=True)
        self.bootmnt = self.tmp / "bootmnt"
        self.bootmnt.mkdir()
        self.out = self.tmp / "logs"
        self.out.mkdir()
        self.tool = self.tmp / "fake-fz-password"
        self.tool.write_text(FAKE_WINDOW_TOOL)
        self.tool.chmod(0o755)
        self.log = self.tmp / "window.log"
        self.marker = self.tmp / "window.marker"
        self.env = dict(os.environ, FZ_PASSWORD_TOOL=str(self.tool),
                        FZ_TEST_WINDOW_LOG=str(self.log), FZ_TEST_WINDOW_MARKER=str(self.marker))
        self.real_ismount = os.path.ismount

    def patches(self):
        real_ismount = self.real_ismount
        persist = str(self.persist)

        def ismount(path):
            return str(path) == persist or real_ismount(path)

        return [
            mock.patch.dict(os.environ, self.env),
            mock.patch.object(ALL_MOD, "LOCK_PATH", str(self.tmp / "all.lock")),
            mock.patch.object(ALL_MOD, "is_root", lambda: True),
            mock.patch.object(ALL_MOD, "make_stick_writable", lambda: True),
            mock.patch.object(ALL_MOD, "notify", lambda *a, **k: True),
            mock.patch.object(ALL_MOD, "desktop_user_uid", lambda: None),
            mock.patch.object(ALL_MOD.fz_diag, "PERSIST", str(self.persist)),
            mock.patch.object(ALL_MOD.fz_diag, "BOOTMNT", str(self.bootmnt)),
            mock.patch.object(ALL_MOD.os.path, "ismount", ismount),
        ]

    def args(self, **kw):
        base = dict(load=False, minutes=10.0, abort_c=100.0, cold=False, no_reboot=True, no_poweroff=False,
                    delay=0, status=False, cancel=False, resume=False, then="poweroff", auto=False,
                    rearm_bootnext=False, recovery=False, gate05=False, android=False)
        base.update(kw)
        return type("Args", (), base)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_normal_end_opens_and_closes_the_window(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.object(
                ALL_MOD, "run_tool",
                lambda tool, args, timeout: (0, "B1 verdict: INCOMPLETE (pass 1, fail 0)\nReport: /x\n")))
            rc = ALL_MOD.start(self.args(), sleep=lambda s: None)
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["open", "close"])
        self.assertFalse(self.marker.exists())

    def test_exception_still_closes_the_window(self):
        from contextlib import ExitStack, redirect_stderr, redirect_stdout
        def boom(tool, args, timeout):
            raise RuntimeError("boom")
        with ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.object(ALL_MOD, "run_tool", boom))
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(redirect_stderr(io.StringIO()))
            with self.assertRaises(RuntimeError):
                ALL_MOD.start(self.args(), sleep=lambda s: None)
        self.assertEqual(self.calls(), ["open", "close"])
        self.assertFalse(self.marker.exists())

    def test_resume_service_window_covers_the_second_half(self):
        from contextlib import ExitStack, redirect_stderr, redirect_stdout
        with ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.object(ALL_MOD.fz_diag, "boot_id", lambda: "boot-one"))
            stack.enter_context(mock.patch.object(
                ALL_MOD, "run_tool",
                lambda tool, args, timeout: (0, "B1 verdict: INCOMPLETE (pass 1, fail 0)\nReport: /x\n")))
            stack.enter_context(redirect_stdout(io.StringIO()))
            rc = ALL_MOD.start(self.args(no_reboot=True, no_poweroff=True), sleep=lambda s: None)
        self.assertEqual(rc, 0)
        self.log.unlink()
        with ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.object(ALL_MOD.fz_diag, "boot_id", lambda: "boot-two"))
            stack.enter_context(mock.patch.object(ALL_MOD, "settle", lambda *a, **k: True))
            stack.enter_context(mock.patch.object(
                ALL_MOD, "run_tool",
                lambda tool, args, timeout: (0, "B2 verdict: INCOMPLETE (pass 1, fail 0)\nReport: /x\n")))
            stack.enter_context(mock.patch.object(ALL_MOD.fz_diag, "write_reports",
                                                  lambda *a, **k: [str(self.out / "report")]))
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(redirect_stderr(io.StringIO()))
            rc = ALL_MOD.resume(self.args(resume=True), sleep=lambda s: None)
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["open", "close"])
        self.assertFalse(self.marker.exists())

    def test_cancel_closes_a_leftover_window(self):
        from contextlib import ExitStack
        self.marker.write_text("stale\n")
        with ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            rc = ALL_MOD.main(["--cancel"])
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls(), ["close"])
        self.assertFalse(self.marker.exists())

    def test_sigterm_still_closes_the_window(self):
        wrapper = self.tmp / "sigterm-wrapper.py"
        wrapper.write_text(
            "import importlib.machinery, importlib.util, os, sys, time\n"
            "from pathlib import Path\n"
            "root = Path(sys.argv[1]); tmp = Path(sys.argv[2])\n"
            "path = root / 'builder/public-image/rootfs-overlay/usr/local/bin/fz-04-all'\n"
            "loader = importlib.machinery.SourceFileLoader('fz_all_sig', str(path))\n"
            "spec = importlib.util.spec_from_loader(loader.name, loader)\n"
            "mod = importlib.util.module_from_spec(spec); sys.modules[loader.name] = mod; loader.exec_module(mod)\n"
            "persist = str(tmp / 'persist'); mod.LOCK_PATH = str(tmp / 'all.lock')\n"
            "mod.is_root = lambda: True\nmod.make_stick_writable = lambda: True\n"
            "mod.notify = lambda *a, **k: True\nmod.desktop_user_uid = lambda: None\n"
            "mod.fz_diag.PERSIST = persist; mod.fz_diag.BOOTMNT = str(tmp / 'bootmnt')\n"
            "real_ismount = mod.os.path.ismount\n"
            "mod.os.path.ismount = lambda p: str(p) == persist or real_ismount(p)\n"
            "def block(tool, args, timeout):\n    time.sleep(60)\n    return 0, 'B1 verdict: INCOMPLETE (pass 1, fail 0)\\nReport: /x\\n'\n"
            "mod.run_tool = block\n"
            "mod.fz_diag.catch_stop_signals()\n"
            "args = type('Args', (), dict(load=False, minutes=10.0, abort_c=100.0, cold=False, no_reboot=True,\n"
            "    no_poweroff=False, delay=0, status=False, cancel=False, resume=False, then='poweroff', auto=False,\n"
            "    rearm_bootnext=False, recovery=False, gate05=False, android=False))\n"
            "try:\n    mod.start(args, sleep=lambda s: None)\nexcept BaseException:\n    pass\n"
            "sys.exit(0)\n", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, "-B", str(wrapper), str(ROOT), str(self.tmp)],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not self.marker.exists() and proc.poll() is None:
            time.sleep(0.05)
        if not self.marker.exists():
            if proc.poll() is None:
                proc.kill()
            out, err = proc.communicate(timeout=5)
            self.fail("window did not open: %s %s" % (out.decode("utf-8", "replace"),
                                                     err.decode("utf-8", "replace")))
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=15)
        self.assertFalse(self.marker.exists(), (out + err).decode("utf-8", "replace"))
        self.assertEqual(self.calls(), ["open", "close"])


@unittest.skipUnless(POSIX, "needs a POSIX host")
class SudoCallers(unittest.TestCase):
    def setUp(self):
        ACCEPT_MOD.RESULTS.clear()
        self.addCleanup(ACCEPT_MOD.RESULTS.clear)

    def test_every_sudo_n_caller_in_the_overlay_is_known_and_listed(self):
        hits = set()
        for path in OVL.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "sudo -n" in text:
                hits.add(path.relative_to(OVL).as_posix())
        self.assertEqual(hits, {
            "usr/local/bin/fz-accept",
            "usr/local/sbin/fz-term-record",
            "usr/share/applications/fz-sound-setup.desktop",
            "usr/share/applications/fz-smartlog-now.desktop",
        })

    def test_sudo_refusal_is_recognised_and_never_an_empty_kernel_log(self):
        self.assertTrue(ACCEPT_MOD.sudo_refused("sudo: a password is required"))
        self.assertTrue(ACCEPT_MOD.sudo_refused("sudo: no tty present and no askpass program specified"))
        self.assertFalse(ACCEPT_MOD.sudo_refused("real error"))
        with mock.patch.object(ACCEPT_MOD, "sh", lambda *a, **k: (1, "sudo: a password is required")):
            ok, why = ACCEPT_MOD.dmesg_read(20)
        self.assertFalse(ok)
        self.assertIn("administrator password", why)
        with mock.patch.object(ACCEPT_MOD, "sh", lambda *a, **k: (1, "sudo: a password is required")):
            ok, why = ACCEPT_MOD.root_tail("/nonexistent/restore.log", 6, 10)
        self.assertFalse(ok)
        self.assertIn("administrator password", why)

    def test_fz_accept_skips_installs_and_system_checks_when_sudo_refuses(self):
        with mock.patch.object(ACCEPT_MOD, "sh", lambda *a, **k: (1, "sudo: a password is required")):
            flat = ACCEPT_MOD.stage1_apps("htop", "org.gnome.Calculator")
        self.assertEqual(flat, {"denied": True})
        rows = {r["id"]: r for r in ACCEPT_MOD.RESULTS}
        self.assertEqual(rows["app-install"]["status"], "skip")
        self.assertEqual(rows["app-record"]["status"], "skip")
        self.assertEqual(ACCEPT_MOD.finish_flatpak(flat), None)
        rows = {r["id"]: r for r in ACCEPT_MOD.RESULTS}
        self.assertEqual(rows["flatpak"]["status"], "skip")
        self.assertIn("password", rows["flatpak"]["detail"])

        def fake_sh(cmd, timeout=60):
            if "is-system-running" in cmd:
                return 0, "running"
            if "systemctl --failed" in cmd:
                return 0, ""
            if "dmesg" in cmd:
                return 1, "sudo: a password is required"
            if "blockdev" in cmd:
                return 0, "/dev/nvme0n1 ?"
            if "systemctl is-active fz-smartlog" in cmd:
                return 0, "active"
            if "tail" in cmd:
                return 1, "sudo: a password is required"
            return 0, ""

        ACCEPT_MOD.RESULTS.clear()
        with mock.patch.object(ACCEPT_MOD, "sh", fake_sh):
            ACCEPT_MOD.check_system()
        rows = {r["id"]: r for r in ACCEPT_MOD.RESULTS}
        for cid in ("kernel", "internal-ro", "prev-shutdown"):
            self.assertEqual(rows[cid]["status"], "skip", rows[cid])
            self.assertNotIn("clean", rows[cid]["detail"].lower()) if cid == "kernel" else None
        self.assertIn("password", rows["kernel"]["detail"])
        self.assertIn("password", rows["internal-ro"]["detail"])
        self.assertIn("password", rows["prev-shutdown"]["detail"])

    def test_desktop_commands_show_a_clear_message_and_keep_exact_nopasswd_commands(self):
        sound = (OVL / "usr/share/applications/fz-sound-setup.desktop").read_text(encoding="utf-8")
        self.assertIn("sudo -n /usr/local/sbin/fz-sound-setup", sound)
        self.assertIn("administrator password", sound)
        smart = (OVL / "usr/share/applications/fz-smartlog-now.desktop").read_text(encoding="utf-8")
        self.assertIn("sudo -n systemctl kill -s USR1 fz-smartlog", smart)
        self.assertIn("administrator password", smart)
        term = (OVL / "usr/local/sbin/fz-term-record").read_text(encoding="utf-8")
        self.assertIn("sudo -n true", term)
        self.assertIn('SUDO="sudo -n"', term)
        self.assertIn("fall back to rendering as the user", term)


@unittest.skipUnless(POSIX, "reads the docs file")
class DocsAndFormat(unittest.TestCase):
    def test_password_doc_covers_first_start_change_recovery_and_limits(self):
        self.assertTrue(DOC.is_file(), "docs/PASSWORD.md is missing")
        text = DOC.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        low = text.lower()
        for phrase in ("first start", "choose a password for froodzos", "sudo fz-password set",
                       "fz-password reset", "recovery", "unencrypted", "replace the hash",
                       "not yet tested on the laptop"):
            self.assertIn(phrase, low)
        self.assertIn("mount -o rw /dev/disk/by-label/FROODZ_PERSIST /run/fz-persist", text)
        self.assertIn("fz_password", low.replace("fz-password", "fz_password"))

    def test_new_files_use_lf_and_short_lines(self):
        files = [TOOL, GETTY, SUDOERS, UNIT, APPLY_UNIT, DROP1, DROP2, Path(__file__), DOC]
        for path in files:
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("\r", text)
                long = [i + 1 for i, line in enumerate(text.splitlines()) if len(line) > 140]
                self.assertEqual(long, [], "%s has lines longer than 140: %s" % (path, long))
