#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for `fz-waydroid selftest`: fake proc/sysfs, stubbed commands, no root or hardware."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-waydroid"
BASH = shutil.which("bash")
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0

REQUIRED = (
    "CONFIG_ARM64_4K_PAGES", "CONFIG_ANDROID_BINDER_IPC", "CONFIG_ANDROID_BINDERFS",
    "CONFIG_PSI", "CONFIG_MEMFD_CREATE", "CONFIG_CGROUPS", "CONFIG_MEMCG",
    "CONFIG_CGROUP_PIDS", "CONFIG_CPUSETS", "CONFIG_CGROUP_FREEZER", "CONFIG_USER_NS",
    "CONFIG_PID_NS", "CONFIG_NET_NS", "CONFIG_FUSE_FS", "CONFIG_BLK_DEV_LOOP",
    "CONFIG_OVERLAY_FS", "CONFIG_IPV6", "CONFIG_VETH", "CONFIG_BRIDGE",
    "CONFIG_SECCOMP_FILTER", "CONFIG_NETFILTER", "CONFIG_NF_TABLES", "CONFIG_IP_NF_NAT",
)


@unittest.skipIf(sys.platform == "win32" or not BASH, "needs a POSIX host with bash")
class WaydroidSelftest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-waydroid-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls"
        self.proc = self.tmp / "proc"
        (self.proc / "pressure").mkdir(parents=True)
        self.write(self.proc / "filesystems", "nodev\tsysfs\nnodev\tbinder\n")
        self.write(self.proc / "pressure/memory", "some avg10=0.00 total=0\n")
        self.sysfs = self.tmp / "sys"
        self.write(self.sysfs / "fs/cgroup/cgroup.controllers", "cpuset cpu io memory pids freezer\n")
        self.moddir = self.tmp / "modules/testkernel"
        self.write(self.moddir / "kernel/drivers/android/binder_linux.ko.zst", "module\n")
        self.way = self.tmp / "var/lib/waydroid"
        self.way.mkdir(parents=True)
        self.persist = self.tmp / "run/fz-persist"
        self.persist.mkdir(parents=True)
        self.runuser = self.tmp / "run/user"
        self.write(self.runuser / "1000/wayland-0", "")
        self.config = self.tmp / "kernel.config"
        self.write(self.config, "".join("%s=y\n" % option for option in REQUIRED))

        self.stub("getconf", 'echo "${FAKE_PAGESIZE:-4096}"')
        self.stub("uname", "echo testkernel")
        self.stub("df", '''last=
for a in "$@"; do last=$a; done
case "$last" in
  "$FAKE_W") echo "${FAKE_AVAIL_W:-${FAKE_AVAIL:-8589934592}}" ;;
  "$FAKE_P") echo "${FAKE_AVAIL_P:-${FAKE_AVAIL:-8589934592}}" ;;
  *) echo "${FAKE_AVAIL:-8589934592}" ;;
esac''')
        self.stub("mountpoint", 'case ":$FAKE_MOUNTS:" in *":$2:"*) exit 0;; esac\nexit 1')
        self.stub("python3", 'case "$*" in *personality*) exit "${FAKE_PERSONALITY:-1}";; esac\nexit 0')
        for name in ("waydroid", "lxc-start", "dnsmasq", "nft", "modprobe", "systemctl", "mount"):
            self.stub(name, 'echo "$0 $*" >> "$FAKE_CALLS"\nexit 0')
        self.stub("getent", 'case "$1" in passwd) echo "tester:x:1000:1000::/home/tester:/bin/bash";; *) echo "203.0.113.1 ota.waydro.id";; esac')
        self.stub("id", 'case "$*" in "-u tester") echo "${FAKE_DESKTOP_UID:-1000}";; *) echo 0;; esac')
        self.stub("logger", "exit 0")

        env = dict(os.environ)
        env.update({
            "FZ_WAYDROID_PATH": str(self.bin) + os.pathsep + env.get("PATH", ""),
            "FZ_WAYDROID_LOG": str(self.tmp / "fz-waydroid.log"),
            "FZ_WAYDROID_PROC": str(self.proc),
            "FZ_WAYDROID_SYSFS": str(self.sysfs),
            "FZ_WAYDROID_MODDIR": str(self.moddir),
            "FZ_WAYDROID_DIR": str(self.way),
            "FZ_WAYDROID_CONFIG": str(self.config),
            "FZ_WAYDROID_RUNUSER": str(self.runuser),
            "FZ_PERSIST_MNT": str(self.persist),
            "FAKE_MOUNTS": str(self.persist),
            "FAKE_CALLS": str(self.calls),
            "FAKE_W": str(self.way),
            "FAKE_P": str(self.persist),
            "FAKE_AVAIL": "8589934592",
            "FAKE_PERSONALITY": "1",
        })
        self.env = env

    def write(self, path, text, mode=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        if mode is not None:
            os.chmod(path, mode)
        return path

    def stub(self, name, body):
        return self.write(self.bin / name, "#!/bin/sh\n" + body + "\n", 0o755)

    def run_tool(self, *args):
        return subprocess.run([BASH, str(TOOL), *args], capture_output=True, text=True,
                              env=self.env, timeout=120)

    def call_log(self):
        return self.calls.read_text(encoding="utf-8") if self.calls.exists() else ""

    def test_ready_is_read_only_and_predicts_arm64_only(self):
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("page size: 4096 [ok]", result.stdout)
        self.assertIn("binder: present [ok]", result.stdout)
        self.assertIn("PSI:", result.stdout)
        self.assertIn("cgroup v2: memory pids cpuset [ok]", result.stdout)
        self.assertIn("tools: waydroid lxc-start dnsmasq nft python3 [ok]", result.stdout)
        self.assertIn("Wayland socket: present for tester [ok]", result.stdout)
        self.assertIn("kernel config", result.stdout)
        self.assertIn("persistence: %s/waydroid (not bound yet; init binds it) [ok]" % self.persist, result.stdout)
        self.assertIn("free space: 8.0 GB", result.stdout)
        self.assertIn("arch=arm64_only (predicted; expected) [ok]", result.stdout)
        self.assertIn("images: not initialised yet", result.stdout)
        self.assertIn("RESULT: READY", result.stdout)
        self.assertNotIn("warning(s)", result.stdout)
        self.assertEqual(self.call_log(), "")

    def test_report_file_gets_the_same_lines(self):
        report = self.tmp / "selftest.txt"
        result = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), result.stdout)
        self.assertEqual(report.stat().st_mode & 0o777, 0o644)
        self.assertEqual(list(self.tmp.glob("selftest.txt.*")), [])

    def test_report_rerun_overwrites_its_own_report(self):
        report = self.tmp / "selftest.txt"
        first = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        second = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), second.stdout)

    def test_report_accepts_an_empty_existing_file(self):
        report = self.write(self.tmp / "empty.txt", "")
        result = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), result.stdout)

    def test_report_refuses_symlink_and_leaves_target_untouched(self):
        target = self.write(self.tmp / "existing.txt", "keep me\n")
        link = self.tmp / "report-link"
        os.symlink(target, link)
        result = self.run_tool("selftest", "--report", str(link))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep me\n")
        self.assertTrue(link.is_symlink())

    def test_report_refuses_a_directory(self):
        report = self.tmp / "report-dir"
        report.mkdir()
        result = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("not a regular file", result.stderr)
        self.assertTrue(report.is_dir())

    def test_report_refuses_foreign_non_empty_file(self):
        report = self.write(self.tmp / "foreign.txt", "someone else's notes\n")
        result = self.run_tool("selftest", "--report", str(report))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("refusing report file", result.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), "someone else's notes\n")

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.run_tool("selftest", "--report").returncode, 2)
        self.assertEqual(self.run_tool("selftest", "--report=").returncode, 2)
        self.assertEqual(self.run_tool("selftest", "extra").returncode, 2)

    def test_blockers_are_listed_and_arch_arm64_stops(self):
        self.write(self.proc / "filesystems", "nodev\tsysfs\n")
        (self.moddir / "kernel/drivers/android/binder_linux.ko.zst").unlink()
        (self.proc / "pressure/memory").unlink()
        (self.sysfs / "fs/cgroup/cgroup.controllers").unlink()
        self.env.update({"FAKE_PAGESIZE": "65536", "FAKE_AVAIL": "1073741824",
                         "FAKE_MOUNTS": "", "FAKE_PERSONALITY": "0"})
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("page size: 65536", result.stdout)
        self.assertIn("binder: MISSING", result.stdout)
        self.assertIn("PSI: %s/pressure/memory missing [BLOCKER]" % self.proc, result.stdout)
        self.assertIn("cgroup.controllers missing [BLOCKER]", result.stdout)
        self.assertIn("persistence: no keep-files partition", result.stdout)
        self.assertIn("free space: not checked", result.stdout)
        self.assertIn("arch=arm64 (predicted; expected arm64_only) [BLOCKER]", result.stdout)
        self.assertIn("STOP:", result.stdout)
        self.assertIn("RESULT: BLOCKED", result.stdout)

    def test_low_free_space_is_a_blocker(self):
        self.env["FAKE_AVAIL"] = "1073741824"
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("free space: 1.0 GB on %s, need 4.0 GB before init [BLOCKER]" % self.persist, result.stdout)

    def test_low_free_space_with_initialised_images_is_only_a_warning(self):
        self.write(self.way / "images/system.img", "system\n")
        self.write(self.way / "images/vendor.img", "vendor\n")
        self.env["FAKE_AVAIL"] = "1073741824"
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("already initialised [warn]", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_free_space_uses_waydroid_when_it_is_a_mount_point(self):
        self.env.update({
            "FAKE_MOUNTS": "%s:%s" % (self.persist, self.way),
            "FAKE_AVAIL_P": "1073741824",
            "FAKE_AVAIL_W": "8589934592",
        })
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("persistence: %s/waydroid (already bound) [ok]" % self.persist, result.stdout)
        self.assertIn("free space: 8.0 GB on %s" % self.way, result.stdout)

    def test_low_space_on_mounted_waydroid_is_a_blocker(self):
        self.env.update({
            "FAKE_MOUNTS": "%s:%s" % (self.persist, self.way),
            "FAKE_AVAIL_P": "8589934592",
            "FAKE_AVAIL_W": "1073741824",
        })
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("free space: 1.0 GB on %s" % self.way, result.stdout)
        self.assertIn("[BLOCKER]", result.stdout)

    @unittest.skipIf(IS_ROOT, "root can write the read-only test directory")
    def test_unwritable_persistence_filesystem_is_a_blocker(self):
        os.chmod(self.persist, 0o555)
        self.addCleanup(os.chmod, self.persist, 0o755)
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("free space: %s is not writable [BLOCKER]" % self.persist, result.stdout)

    def test_missing_kernel_config_is_a_warning_not_a_blocker(self):
        self.env["FZ_WAYDROID_CONFIG"] = str(self.tmp / "no-such.config")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("kernel config: NOT verified", result.stdout)
        self.assertIn("sudo modprobe configs", result.stdout)
        self.assertIn("[warn]", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_empty_kernel_config_is_a_warning_not_every_option_missing(self):
        self.write(self.config, "")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("kernel config: NOT verified", result.stdout)
        self.assertNotIn("kernel config (", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_undecodable_kernel_config_is_a_warning_not_every_option_missing(self):
        broken = self.write(self.tmp / "broken.config.gz", "not a gzip file\n")
        self.env["FZ_WAYDROID_CONFIG"] = str(broken)
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("kernel config: NOT verified", result.stdout)
        self.assertNotIn("kernel config (", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_missing_wayland_socket_is_a_warning_only(self):
        shutil.rmtree(str(self.runuser / "1000"))
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Wayland socket: none found", result.stdout)
        self.assertIn("[warn]", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_incomplete_images_are_a_warning(self):
        self.write(self.way / "images/system.img", "system\n")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("images: present but incomplete", result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_warnings_are_counted_together(self):
        shutil.rmtree(str(self.runuser / "1000"))
        self.env["FZ_WAYDROID_CONFIG"] = str(self.tmp / "no-such.config")
        self.write(self.way / "images/system.img", "system\n")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: READY (3 warning(s))", result.stdout)

    def test_initialised_config_is_used_instead_of_prediction(self):
        self.write(self.way / "waydroid.cfg", "arch = arm64_only\n")
        self.write(self.way / "images/system.img", "system\n")
        self.write(self.way / "images/vendor.img", "vendor\n")
        self.env["FAKE_PERSONALITY"] = "0"
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("arch=arm64_only (waydroid.cfg; expected) [ok]", result.stdout)
        self.assertIn("images: initialised", result.stdout)

    def test_initialised_normal_arm64_is_a_blocker(self):
        self.write(self.way / "waydroid.cfg", "arch = arm64\n")
        self.write(self.way / "images/system.img", "system\n")
        self.write(self.way / "images/vendor.img", "vendor\n")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("arch=arm64 (waydroid.cfg; expected arm64_only) [BLOCKER]", result.stdout)
        self.assertIn("STOP:", result.stdout)

    def test_missing_tools_are_a_blocker(self):
        minbin = self.tmp / "minbin"
        minbin.mkdir()
        for item in self.bin.iterdir():
            if item.name not in ("waydroid", "lxc-start", "dnsmasq", "nft"):
                shutil.copy2(item, minbin / item.name)
        for name in ("grep", "tr", "sed", "head", "cat", "awk", "tail", "ls"):
            source = shutil.which(name)
            if source:
                os.symlink(source, minbin / name)
        self.env["FZ_WAYDROID_PATH"] = str(minbin)
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tools: MISSING waydroid lxc-start dnsmasq nft [BLOCKER]", result.stdout)

    def test_an_empty_binder_module_is_not_ready(self):
        self.write(self.proc / "filesystems", "nodev\tsysfs\n")
        self.write(self.moddir / "kernel/drivers/android/binder_linux.ko.zst", "")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("binder: MISSING", result.stdout)

    def test_a_binder_module_that_is_not_loaded_counts_as_ready(self):
        self.write(self.proc / "filesystems", "nodev\tsysfs\n")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not loaded by this test", result.stdout)
        self.assertEqual(self.call_log(), "")

    def test_images_on_an_unbound_partition_are_a_warning(self):
        self.write(self.persist / "waydroid/images/system.img", "system\n")
        result = self.run_tool("selftest")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("are not bound over %s [warn]" % self.way, result.stdout)
        self.assertIn("RESULT: READY (1 warning(s))", result.stdout)

    def test_init_refuses_low_space_before_downloading(self):
        self.env["FAKE_AVAIL"] = "1073741824"
        result = self.run_tool("init")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not enough free space", result.stdout)
        self.assertIn("at least 4.0 GB", result.stdout)
        calls = self.call_log()
        self.assertNotIn("waydroid init", calls)
        self.assertNotIn("systemctl", calls)
        self.assertNotIn("mount --bind", calls)

    def test_init_still_runs_when_space_is_enough(self):
        result = self.run_tool("init")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("waydroid init -s VANILLA", self.call_log())


if __name__ == "__main__":
    unittest.main()
