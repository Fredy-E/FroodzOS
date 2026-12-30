#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-private: fake runner only, no real mapping, mount or disk."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import stat
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-private"
DOC = ROOT / "docs/PRIVATE-FILES-0.9.md"
MIB = 1024 * 1024


def load_tool():
    loader = importlib.machinery.SourceFileLoader("fz_private_tool", str(SCRIPT))
    spec = importlib.util.spec_from_loader("fz_private_tool", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class SimpleResult:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeRunner:
    """Every external command goes here; simulates mapping creation and removal."""
    def __init__(self, tool=None, fail_match=None, on_call=None):
        self.tool = tool
        self.fail_match = fail_match
        self.on_call = on_call
        self.calls = []

    def __call__(self, argv, interactive=False, timeout=300):
        self.calls.append((list(argv), interactive))
        index = len(self.calls)
        if self.on_call:
            self.on_call(argv, index, interactive)
        if self.fail_match and self.fail_match(argv, index):
            return SimpleResult(1, "", "simulated failure")
        if argv[:2] == ["cryptsetup", "open"] and self.tool:
            Path(self.tool.mapper_path()).parent.mkdir(parents=True, exist_ok=True)
            Path(self.tool.mapper_path()).write_text("mapped", encoding="ascii")
        if argv[:2] == ["cryptsetup", "close"] and self.tool:
            try:
                os.unlink(self.tool.mapper_path())
            except OSError:
                pass
        return SimpleResult(0, "", "")


class Fixture:
    def __init__(self, root):
        self.root = Path(root)
        self.persist = self.root / "persist"
        self.persist.mkdir(parents=True, exist_ok=True)
        self.mount_point = self.root / "private"
        self.mounts = self.root / "mounts"
        self.mapper = self.root / "mapper"
        self.mapper.mkdir(parents=True, exist_ok=True)
        self.sys_dm = self.root / "sys_dm_crypt"
        self.sys_dm.mkdir()
        self.dm_control = self.root / "dm_control"
        self.dm_control.write_text("", encoding="ascii")
        self.loop_control = self.root / "loop_control"
        self.loop_control.write_text("", encoding="ascii")
        self.proc_modules = self.root / "modules"
        self.proc_modules.write_text("", encoding="ascii")
        self.modules_root = self.root / "modules_root"
        self.modules_root.mkdir()
        self.mounted = True
        self.write_mounts()
        self.tool = load_tool()
        t = self.tool
        t.PERSIST_DIR = str(self.persist)
        t.CONTAINER_NAME = "private.luks"
        t.MOUNT_POINT = str(self.mount_point)
        t.MAPPING_NAME = "fz-private"
        t.OWNER = "live"
        t.MOUNTS = str(self.mounts)
        t.MAPPER_DIR = str(self.mapper)
        t.DM_CONTROL = str(self.dm_control)
        t.LOOP_CONTROL = str(self.loop_control)
        t.PROC_MODULES = str(self.proc_modules)
        t.SYS_MODULE_DM_CRYPT = str(self.sys_dm)
        t.MODULES_DIRS = (str(self.modules_root),)
        self.free = 4096 * MIB
        t.free_bytes = lambda path: self.free
        self.terminal = True
        t.has_terminal = lambda: self.terminal
        self.root_user = True
        t.am_root = lambda: self.root_user
        self.programs = {"cryptsetup": "/usr/bin/cryptsetup",
                         "fallocate": "/usr/bin/fallocate",
                         "mkfs.ext4": "/usr/sbin/mkfs.ext4"}
        t.find_program = lambda name: self.programs.get(name)
        self.runner = FakeRunner(t)
        t.run_command = self.runner

    def write_mounts(self, extra=(), persist=True, persist_line=None):
        lines = []
        if persist:
            lines.append(persist_line or "/dev/sdb3 %s ext4 rw 0 0" % self.persist)
        lines.extend(extra)
        self.mounts.write_text("\n".join(lines) + ("\n" if lines else ""),
                               encoding="utf-8")

    def container(self):
        return Path(self.tool.container_path())

    def mapper_file(self):
        return Path(self.tool.mapper_path())

    def make_open(self):
        self.mapper_file().parent.mkdir(parents=True, exist_ok=True)
        self.mapper_file().write_text("mapped", encoding="ascii")
        self.write_mounts(["/dev/mapper/fz-private %s ext4 rw,nosuid,nodev 0 0"
                           % self.mount_point])

    def run_main(self, argv, tool=None):
        tool = tool or self.tool
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = tool.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


@contextlib.contextmanager
def symlink_at(tool, link, target, is_dir=False):
    try:
        os.symlink(str(target), str(link), target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        original = tool.os.path.islink
        wanted = os.path.normpath(str(link))

        def fake_islink(path):
            return os.path.normpath(str(path)) == wanted or original(path)

        tool.os.path.islink = fake_islink
        try:
            yield
        finally:
            tool.os.path.islink = original
    else:
        yield


class BaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-private-test-")
        self.addCleanup(self.tmp.cleanup)
        self.fx = Fixture(self.tmp.name)

    def fresh(self):
        tmp = tempfile.TemporaryDirectory(prefix="fz-private-test-")
        self.addCleanup(tmp.cleanup)
        return Fixture(tmp.name)

    def create_ok(self, fx=None, mib=128):
        fx = fx or self.fx
        code, out, err = fx.run_main(["create", "--size-mib", str(mib)])
        self.assertEqual(code, 0, err)
        fx.runner.calls.clear()
        return fx


class CreateTests(BaseTest):
    def test_create_success_uses_fallocate_luks2_argon2id_and_ext4(self):
        code, out, err = self.fx.run_main(["create", "--size-mib", "256"])
        self.assertEqual(code, 0, err)
        path = self.fx.container()
        self.assertTrue(path.is_file())
        self.assertIn("created 256 MiB container", out)
        calls = self.fx.runner.calls
        self.assertEqual([call[0][0] for call in calls],
                         ["fallocate", "cryptsetup", "cryptsetup",
                          "mkfs.ext4", "cryptsetup"])
        self.assertEqual([call[1] for call in calls],
                         [False, True, True, False, False])
        self.assertEqual(calls[0][0],
                         ["fallocate", "-l", str(256 * MIB), str(path)])
        fmt = calls[1][0]
        self.assertEqual(fmt[:7], ["cryptsetup", "luksFormat", "--type", "luks2",
                                   "--pbkdf", "argon2id", "--pbkdf-memory"])
        self.assertEqual(fmt[7], str(self.fx.tool.ARGON2_MEMORY_KB))
        self.assertIn("--verify-passphrase", fmt)
        self.assertEqual(fmt[-1], str(path))
        self.assertGreaterEqual(self.fx.tool.ARGON2_MEMORY_KB, 256 * 1024)
        self.assertLessEqual(self.fx.tool.ARGON2_MEMORY_KB, 2 * 1024 * 1024)
        self.assertEqual(calls[2][0],
                         ["cryptsetup", "open", "--type", "luks2", str(path),
                          "fz-private"])
        self.assertEqual(calls[3][0],
                         ["mkfs.ext4", "-q", str(self.fx.mapper_file())])
        self.assertEqual(calls[4][0], ["cryptsetup", "close", "fz-private"])
        joined = " ".join(" ".join(call[0]) for call in calls)
        for forbidden in ("--key-file", "--keyfile", "--batch-mode", "--force",
                          "--lazy", "--stdin", "-d "):
            self.assertNotIn(forbidden, joined)
        self.assertFalse(self.fx.mapper_file().exists())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_create_refuses_each_missing_program_before_writing(self):
        for name in ("cryptsetup", "fallocate", "mkfs.ext4"):
            with self.subTest(name=name):
                fx = self.fresh()
                fx.programs.pop(name)
                code, out, err = fx.run_main(["create", "--size-mib", "128"])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(name, err)
                self.assertFalse(fx.container().exists())
                self.assertEqual(fx.runner.calls, [])

    def test_create_refuses_missing_kernel_support_before_writing(self):
        cases = ("device-mapper", "loop devices", "dm-crypt")
        for needle in cases:
            with self.subTest(needle=needle):
                fx = self.fresh()
                if needle == "device-mapper":
                    fx.dm_control.unlink()
                elif needle == "loop devices":
                    fx.loop_control.unlink()
                else:
                    fx.sys_dm.rmdir()
                code, out, err = fx.run_main(["create", "--size-mib", "128"])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(needle, err)
                self.assertFalse(fx.container().exists())
                self.assertEqual(fx.runner.calls, [])

    def test_create_requires_root_and_terminal(self):
        self.fx.root_user = False
        code, _out, err = self.fx.run_main(["create", "--size-mib", "128"])
        self.assertEqual(code, 1)
        self.assertIn("root", err)
        self.assertFalse(self.fx.container().exists())
        self.assertEqual(self.fx.runner.calls, [])
        fx = self.fresh()
        fx.terminal = False
        code, _out, err = fx.run_main(["create", "--size-mib", "128"])
        self.assertEqual(code, 1)
        self.assertIn("terminal", err)
        self.assertFalse(fx.container().exists())
        self.assertEqual(fx.runner.calls, [])

    def test_create_refuses_when_keep_files_partition_is_not_really_mounted(self):
        cases = (
            dict(persist=False),
            dict(persist_line="overlay %s overlay rw 0 0"),
            dict(persist_line="/dev/sdb3 %s tmpfs rw 0 0"),
            dict(persist_line="none %s ext4 rw 0 0"),
        )
        for case in cases:
            with self.subTest(case=case):
                fx = self.fresh()
                if "persist_line" in case:
                    fx.write_mounts(persist_line=case["persist_line"] % fx.persist)
                else:
                    fx.write_mounts(persist=False)
                code, _out, err = fx.run_main(["create", "--size-mib", "128"])
                self.assertEqual(code, 1)
                self.assertIn("not mounted", err)
                self.assertFalse(fx.container().exists())
                self.assertEqual(fx.runner.calls, [])

    def test_create_refuses_existing_file_and_symlink(self):
        self.fx.container().write_bytes(b"keep-me")
        code, _out, err = self.fx.run_main(["create", "--size-mib", "128"])
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertEqual(self.fx.container().read_bytes(), b"keep-me")
        self.assertEqual(self.fx.runner.calls, [])
        fx = self.fresh()
        target = fx.root / "other-file"
        target.write_bytes(b"not-mine")
        with symlink_at(fx.tool, fx.container(), target):
            code, _out, err = fx.run_main(["create", "--size-mib", "128"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertEqual(target.read_bytes(), b"not-mine")
            self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        real_dir = fx.root / "real-dir"
        real_dir.mkdir()
        with symlink_at(fx.tool, fx.mount_point, real_dir, is_dir=True):
            code, _out, err = fx.run_main(["create", "--size-mib", "128"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertFalse(fx.container().exists())
            self.assertEqual(fx.runner.calls, [])

    def test_create_refuses_small_size_and_small_free_space(self):
        for size in ("63", "0"):
            with self.subTest(size=size):
                fx = self.fresh()
                code, _out, err = fx.run_main(["create", "--size-mib", size])
                self.assertEqual(code, 1)
                self.assertIn("at least 64 MiB", err)
                self.assertFalse(fx.container().exists())
                self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.free = 64 * MIB + 512 * MIB - 1
        code, _out, err = fx.run_main(["create", "--size-mib", "64"])
        self.assertEqual(code, 1)
        self.assertIn("not enough free space", err)
        self.assertIn("512 MiB must stay free", err)
        self.assertFalse(fx.container().exists())
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.free = 64 * MIB + 512 * MIB
        code, _out, err = fx.run_main(["create", "--size-mib", "64"])
        self.assertEqual(code, 0, err)
        self.assertTrue(fx.container().is_file())

    def test_create_removes_only_the_new_file_after_every_failing_step(self):
        for fail_index in range(1, 6):
            with self.subTest(fail_index=fail_index):
                fx = self.fresh()
                fx.runner.fail_match = lambda argv, index, fi=fail_index: index == fi
                code, out, err = fx.run_main(["create", "--size-mib", "128"])
                self.assertEqual(code, 1, out)
                self.assertIn("removed the container file created by this run", err)
                self.assertFalse(fx.container().exists())
                self.assertFalse(fx.mapper_file().exists())
                closes = [call for call in fx.runner.calls
                          if call[0][:2] == ["cryptsetup", "close"]]
                if fail_index >= 3:
                    self.assertTrue(closes)


class OpenTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.fx.container().write_bytes(b"luks-container-test")

    def test_open_mounts_at_private_folder_with_nosuid_nodev(self):
        code, out, err = self.fx.run_main(["open"])
        self.assertEqual(code, 0, err)
        self.assertIn("opened at", out)
        self.assertIn("owned by live", out)
        mp = self.fx.mount_point
        self.assertTrue(mp.is_dir())
        self.assertTrue(self.fx.mapper_file().exists())
        calls = self.fx.runner.calls
        self.assertEqual([call[0] for call in calls], [
            ["cryptsetup", "open", "--type", "luks2",
             str(self.fx.container()), "fz-private"],
            ["mount", "-o", "nosuid,nodev", str(self.fx.mapper_file()), str(mp)],
            ["chmod", "0700", str(mp)],
            ["chown", "live:live", str(mp)],
        ])
        self.assertEqual([call[1] for call in calls], [True, False, False, False])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(mp).st_mode), 0o700)

    def test_open_already_open_says_so_and_exits_zero(self):
        self.fx.make_open()
        code, out, err = self.fx.run_main(["open"])
        self.assertEqual(code, 0, err)
        self.assertIn("already open", out)
        self.assertEqual(self.fx.runner.calls, [])

    def test_open_refuses_missing_container_root_terminal_support_and_paths(self):
        cases = [
            (lambda fx: fx.container().unlink(), "not found", "missing container")
        ]
        for change, needle, label in cases:
            with self.subTest(label=label):
                fx = self.fresh()
                fx.container().write_bytes(b"luks")
                change(fx)
                code, _out, err = fx.run_main(["open"])
                self.assertEqual(code, 1)
                self.assertIn(needle, err)
                self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.root_user = False
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("root", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.terminal = False
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("terminal", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.programs.pop("cryptsetup")
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("cryptsetup", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.loop_control.unlink()
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("loop devices", err)
        self.assertEqual(fx.runner.calls, [])

    def test_open_refuses_symlinks_and_non_directory_mount_point(self):
        fx = self.fresh()
        target = fx.root / "real-container"
        target.write_bytes(b"luks")
        with symlink_at(fx.tool, fx.container(), target):
            code, _out, err = fx.run_main(["open"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        real_dir = fx.root / "real-dir"
        real_dir.mkdir()
        with symlink_at(fx.tool, fx.mount_point, real_dir, is_dir=True):
            code, _out, err = fx.run_main(["open"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertEqual(fx.runner.calls, [])
            self.assertEqual(list(real_dir.iterdir()), [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.mount_point.write_text("not a folder", encoding="ascii")
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("not a directory", err)
        self.assertEqual(fx.runner.calls, [])

    def test_open_refuses_partly_open_state(self):
        self.fx.mapper_file().write_text("mapped", encoding="ascii")
        code, _out, err = self.fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("partly open", err)
        self.assertEqual(self.fx.runner.calls, [])
        fx = self.fresh()
        fx.container().write_bytes(b"luks")
        fx.write_mounts(["/dev/mapper/fz-private %s ext4 rw,nosuid,nodev 0 0"
                         % fx.mount_point])
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("partly open", err)
        self.assertEqual(fx.runner.calls, [])

    def test_open_wrong_passphrase_leaves_no_mapping_mount_or_loop(self):
        fx = self.fx
        created = []

        def on_call(argv, index, interactive):
            if argv[:2] == ["cryptsetup", "open"]:
                fx.mapper_file().write_text("partial", encoding="ascii")
                created.append(index)

        runner = FakeRunner(fx.tool, on_call=on_call,
                            fail_match=lambda argv, index: argv[:2] == ["cryptsetup", "open"])
        fx.tool.run_command = runner
        code, out, err = fx.run_main(["open"])
        self.assertEqual(code, 1, out)
        self.assertIn("wrong passphrase", err)
        self.assertFalse(fx.mapper_file().exists())
        self.assertFalse(fx.mount_point.exists())
        self.assertTrue(created)
        closes = [call for call in runner.calls if call[0][:2] == ["cryptsetup", "close"]]
        self.assertEqual(len(closes), 1)
        self.assertEqual(closes[0][0], ["cryptsetup", "close", "fz-private"])
        self.assertFalse(any(call[0][0] == "mount" for call in runner.calls))

    def test_open_mount_failure_cleans_up_mapping_and_created_folder(self):
        fx = self.fx
        fx.runner.fail_match = lambda argv, index: argv[0] == "mount"
        code, _out, err = fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertIn("mount failed", err)
        self.assertFalse(fx.mapper_file().exists())
        self.assertFalse(fx.mount_point.exists())
        names = [call[0][0] for call in fx.runner.calls]
        closes = [call for call in fx.runner.calls
                  if call[0][:2] == ["cryptsetup", "close"]]
        self.assertTrue(closes)
        self.assertNotIn("umount", names)
        self.assertNotIn("chmod", names)

    def test_open_chmod_and_chown_failure_clean_up_after_mount(self):
        for fail_cmd in ("chmod", "chown"):
            with self.subTest(fail_cmd=fail_cmd):
                fx = self.fresh()
                fx.container().write_bytes(b"luks")
                fx.runner.fail_match = lambda argv, index, name=fail_cmd: argv[0] == name
                code, _out, err = fx.run_main(["open"])
                self.assertEqual(code, 1)
                self.assertIn(fail_cmd, err)
                self.assertFalse(fx.mapper_file().exists())
                self.assertFalse(fx.mount_point.exists())
                names = [call[0][0] for call in fx.runner.calls]
                self.assertIn("umount", names)
                closes = [call for call in fx.runner.calls
                          if call[0][:2] == ["cryptsetup", "close"]]
                self.assertTrue(closes)
                umount = [call[0] for call in fx.runner.calls if call[0][0] == "umount"]
                self.assertEqual(umount, [["umount", str(fx.mount_point)]])

    def test_open_failure_keeps_a_preexisting_mount_folder(self):
        self.fx.mount_point.mkdir()
        self.fx.runner.fail_match = lambda argv, index: argv[0] == "chmod"
        code, _out, err = self.fx.run_main(["open"])
        self.assertEqual(code, 1)
        self.assertTrue(self.fx.mount_point.is_dir())
        self.assertFalse(self.fx.mapper_file().exists())


class CloseTests(BaseTest):
    def test_close_unmounts_then_closes_without_force_or_lazy(self):
        self.fx.make_open()
        code, out, err = self.fx.run_main(["close"])
        self.assertEqual(code, 0, err)
        self.assertIn("closed", out)
        calls = self.fx.runner.calls
        self.assertEqual([call[0] for call in calls], [
            ["umount", str(self.fx.mount_point)],
            ["cryptsetup", "close", "fz-private"],
        ])
        joined = " ".join(" ".join(call[0]) for call in calls)
        for forbidden in ("-l", "-f", "--lazy", "--force"):
            self.assertNotIn(" %s " % forbidden, " %s " % joined)
        self.assertFalse(self.fx.mapper_file().exists())

    def test_close_busy_unmount_refuses_and_leaves_container_open(self):
        self.fx.make_open()
        self.fx.runner.fail_match = lambda argv, index: argv[0] == "umount"
        code, out, err = self.fx.run_main(["close"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("still in use", err)
        self.assertIn("container stays open", err)
        self.assertTrue(self.fx.mapper_file().exists())
        names = [call[0][0] for call in self.fx.runner.calls]
        self.assertEqual(names, ["umount"])
        self.assertNotIn("close", names)
        self.assertEqual(self.fx.runner.calls[0][0],
                         ["umount", str(self.fx.mount_point)])

    def test_close_mapping_failure_reports_truthfully(self):
        self.fx.make_open()
        self.fx.runner.fail_match = lambda argv, index: argv[:2] == ["cryptsetup", "close"]
        code, _out, err = self.fx.run_main(["close"])
        self.assertEqual(code, 1)
        self.assertIn("container stays open", err)
        self.assertTrue(self.fx.mapper_file().exists())
        names = [call[0][0] for call in self.fx.runner.calls]
        self.assertEqual(names, ["umount", "cryptsetup"])

    def test_close_when_not_open_is_clear_and_exit_zero(self):
        code, out, err = self.fx.run_main(["close"])
        self.assertEqual(code, 0, err)
        self.assertIn("not open", out)
        self.assertEqual(self.fx.runner.calls, [])

    def test_close_mapping_only_skips_umount(self):
        self.fx.mapper_file().write_text("mapped", encoding="ascii")
        code, _out, err = self.fx.run_main(["close"])
        self.assertEqual(code, 0, err)
        self.assertEqual([call[0] for call in self.fx.runner.calls],
                         [["cryptsetup", "close", "fz-private"]])
        self.assertFalse(self.fx.mapper_file().exists())

    def test_close_refuses_non_root_missing_support_and_symlinks(self):
        fx = self.fresh()
        fx.make_open()
        fx.root_user = False
        code, _out, err = fx.run_main(["close"])
        self.assertEqual(code, 1)
        self.assertIn("root", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.make_open()
        fx.programs.pop("cryptsetup")
        code, _out, err = fx.run_main(["close"])
        self.assertEqual(code, 1)
        self.assertIn("cryptsetup", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.make_open()
        fx.dm_control.unlink()
        code, _out, err = fx.run_main(["close"])
        self.assertEqual(code, 1)
        self.assertIn("device-mapper", err)
        self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.make_open()
        target = fx.root / "real-container"
        target.write_bytes(b"luks")
        with symlink_at(fx.tool, fx.container(), target):
            code, _out, err = fx.run_main(["close"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertEqual(fx.runner.calls, [])
        fx = self.fresh()
        fx.make_open()
        real_dir = fx.root / "real-dir"
        real_dir.mkdir()
        with symlink_at(fx.tool, fx.mount_point, real_dir, is_dir=True):
            code, _out, err = fx.run_main(["close"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)
            self.assertEqual(fx.runner.calls, [])


class StatusTests(BaseTest):
    def test_status_needs_no_root_and_json_reports_missing_container(self):
        self.fx.root_user = False
        code, out, err = self.fx.run_main(["status", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["persist_mounted"], True)
        self.assertEqual(data["container"], str(self.fx.container()))
        self.assertEqual(data["container_exists"], False)
        self.assertIsNone(data["container_size_bytes"])
        self.assertEqual(data["mapping_active"], False)
        self.assertEqual(data["mounted"], False)
        self.assertEqual(data["open"], False)
        self.assertEqual(self.fx.runner.calls, [])

    def test_status_human_reports_partition_container_size_and_state(self):
        code, out, err = self.fx.run_main(["status"])
        self.assertEqual(code, 0, err)
        self.assertIn("keep-files partition: mounted at", out)
        self.assertIn("missing", out)
        self.assertIn("state: closed", out)
        self.fx.container().write_bytes(b"x" * 1024)
        code, out, err = self.fx.run_main(["status"])
        self.assertEqual(code, 0, err)
        self.assertIn("1024 bytes", out)
        self.fx.write_mounts(persist=False)
        code, out, err = self.fx.run_main(["status"])
        self.assertEqual(code, 0, err)
        self.assertIn("not mounted at", out)

    def test_status_reports_open_state(self):
        self.fx.container().write_bytes(b"luks")
        self.fx.make_open()
        code, out, err = self.fx.run_main(["status", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["mapping_active"], True)
        self.assertEqual(data["mounted"], True)
        self.assertEqual(data["open"], True)
        code, out, err = self.fx.run_main(["status"])
        self.assertEqual(code, 0, err)
        self.assertIn("state: open at", out)
        self.assertEqual(self.fx.runner.calls, [])

    def test_status_refuses_symlinks(self):
        target = self.fx.root / "real-container"
        target.write_bytes(b"x")
        with symlink_at(self.fx.tool, self.fx.container(), target):
            code, out, err = self.fx.run_main(["status", "--json"])
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertIn("symlink", err)
        fx = self.fresh()
        real_dir = fx.root / "real-dir"
        real_dir.mkdir()
        with symlink_at(fx.tool, fx.mount_point, real_dir, is_dir=True):
            code, _out, err = fx.run_main(["status"])
            self.assertEqual(code, 1)
            self.assertIn("symlink", err)


class SourceAndDocTests(BaseTest):
    def test_source_hygiene_no_env_no_passphrase_argument_no_delete(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("os.environ", source)
        self.assertNotIn("input=", source)
        self.assertNotIn("stdin=", source)
        self.assertNotIn("--key-file", source)
        self.assertNotIn("--keyfile", source)
        self.assertNotIn("--batch-mode", source)
        self.assertNotIn("--lazy", source)
        self.assertNotIn("--force", source)
        self.assertEqual(source.count("subprocess.run"), 2)
        code, out, err = self.fx.run_main(["delete"])
        self.assertNotEqual(code, 0)
        self.assertIn("invalid choice", err)
        self.assertFalse(self.fx.container().exists())
        self.assertEqual(self.fx.runner.calls, [])

    def test_no_private_network_or_person_data_in_owned_files(self):
        ipv4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        mac = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
        for path in (SCRIPT, Path(__file__)):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(ipv4.search(text), path)
            self.assertIsNone(mac.search(text), path)

    def test_doc_is_short_ascii_lf_and_covers_limits(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode("ascii")
        self.assertLessEqual(len(text.splitlines()), 70)
        lower = text.lower()
        for needle in ("luks2", "ext4", "protects", "open container", "memory",
                       "outside", "lost passphrase", "not proven on the laptop yet",
                       "status", "create", "open", "close"):
            self.assertIn(needle, lower)
        ipv4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        mac = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
        self.assertIsNone(ipv4.search(text))
        self.assertIsNone(mac.search(text))


class ReviewFixes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fx = Fixture(self.tmp.name)

    def test_mount_point_is_not_below_a_folder_the_user_controls(self):
        self.assertEqual("/run/fz-private", load_tool().MOUNT_POINT)

    def test_piped_input_is_not_a_terminal(self):
        tool = load_tool()
        with unittest.mock.patch.object(tool.sys, "stdin", io.StringIO("secret")):
            self.assertFalse(tool.has_terminal())

    def test_create_refuses_while_something_is_open_under_the_name(self):
        self.fx.make_open()
        code, _out, err = self.fx.run_main(["create", "--size-mib", "64"])
        self.assertEqual(1, code)
        self.assertIn("already open", err)
        self.assertFalse(self.fx.container().exists())
        self.assertEqual([], self.fx.runner.calls)

    def test_ctrl_c_during_create_removes_the_new_file(self):
        tool = self.fx.tool
        real = load_tool().run_command

        def stop(argv, **_kw):
            if argv[0] == "cryptsetup":
                raise KeyboardInterrupt
            return SimpleResult()
        tool.run_command = real
        real.__globals__["PrivateError"] = tool.PrivateError
        real.__globals__["subprocess"] = unittest.mock.Mock(run=stop, PIPE=-1, SubprocessError=OSError)
        self.fx.runner = None
        code, _out, err = self.fx.run_main(["create", "--size-mib", "64"])
        self.assertEqual(1, code)
        self.assertIn("Ctrl+C", err)
        self.assertFalse(self.fx.container().exists())


if __name__ == "__main__":
    unittest.main()
