#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the Waydroid init gate: units, desktop wrapper and session commands."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
TOOL = OVL / "usr/local/sbin/fz-waydroid"
UI = OVL / "usr/local/bin/fz-waydroid-ui"
UNIT = OVL / "etc/systemd/system/fz-waydroid-logcat.service"
DROPIN = OVL / "etc/systemd/system/waydroid-container.service.d/10-fz-initialised.conf"
DESKTOP = OVL / "usr/share/applications/Waydroid.desktop"
BUILD = ROOT / "builder/public-image/build-root.sh"
BASH = shutil.which("bash")


class GateFiles(unittest.TestCase):
    def test_container_unit_requires_both_images(self):
        text = DROPIN.read_text(encoding="utf-8")
        self.assertIn("ConditionPathExists=/var/lib/waydroid/images/system.img", text)
        self.assertIn("ConditionPathExists=/var/lib/waydroid/images/vendor.img", text)

    def test_container_unit_loads_binder_before_waydroid_does(self):
        # Waydroid itself would load the module with other device names than the ones it saved at init
        lines = DROPIN.read_text(encoding="utf-8").splitlines()
        self.assertIn("ExecStartPre=-/usr/bin/modprobe binder_linux", lines)
        self.assertLess(lines.index("[Service]"), lines.index("ExecStartPre=-/usr/bin/modprobe binder_linux"))

    def test_logcat_unit_requires_both_images(self):
        text = UNIT.read_text(encoding="utf-8")
        self.assertIn("ConditionPathExists=/var/lib/waydroid/images/system.img", text)
        self.assertIn("ConditionPathExists=/var/lib/waydroid/images/vendor.img", text)

    def test_desktop_entry_runs_the_gated_wrapper(self):
        text = DESKTOP.read_text(encoding="utf-8")
        self.assertIn("Exec=/usr/local/bin/fz-waydroid-ui", text)

    def test_build_installs_the_gate_and_the_wrapper(self):
        text = BUILD.read_text(encoding="utf-8")
        self.assertIn("usr/local/bin/fz-waydroid-ui", text)
        self.assertIn("waydroid-container.service.d/10-fz-initialised.conf", text)
        self.assertIn('if sudo test -f "$BASE/merged/usr/share/applications/Waydroid.desktop"; then', text)


@unittest.skipIf(sys.platform == "win32" or not BASH, "needs a POSIX host with bash")
class GateBehaviour(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-waydroid-gate-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.way = self.tmp / "var/lib/waydroid"
        self.way.mkdir(parents=True)
        self.persist = self.tmp / "run/fz-persist"
        self.persist.mkdir(parents=True)
        self.runuser = self.tmp / "run/user"
        self.runuser.mkdir(parents=True)
        self.apks = self.tmp / "apks"
        self.apks.mkdir()
        self.write(self.apks / "apps.tsv", "org.fz.alpha alpha.apk\n")
        self.proc = self.tmp / "proc"
        self.write(self.proc / "filesystems", "nodev\tbinder\n")
        self.calls = self.tmp / "calls"
        self.write(self.way / "fz-lifecycle.state",
                   "# fz-waydroid lifecycle state v1\nphase\tbefore\n")

        self.stub("waydroid", r'''#!/bin/sh
echo "$*" >> "$FAKE_CALLS"
if [ "$1" = init ]; then exit "${FAKE_INIT_RC:-0}"; fi
exit 0''')
        self.stub("systemctl", 'echo "systemctl $*" >> "$FAKE_CALLS"\nexit 0')
        self.stub("runuser", r'''#!/bin/sh
while [ "$1" = "-u" ]; do shift; shift; done
[ "$1" = "--" ] && shift
exec "$@"''')
        self.stub("mountpoint", 'case ":$FAKE_MOUNTS:" in *":$2:"*) exit 0;; esac\nexit 1')
        self.stub("df", "echo 8589934592")
        self.stub("id", 'case "$*" in "-u tester") echo "${FAKE_DESKTOP_UID:-1000}";; *) echo 0;; esac')
        self.stub("getent", 'case "$1" in passwd) echo "tester:x:1000:1000::/home/tester:/bin/bash";; *) exit 0;; esac')
        for name in ("logger", "modprobe", "mount"):
            self.stub(name, "exit 0")

        env = dict(os.environ)
        env.update({
            "FZ_WAYDROID_PATH": str(self.bin) + os.pathsep + env.get("PATH", ""),
            "FZ_WAYDROID_LOG": str(self.tmp / "fz-waydroid.log"),
            "FZ_WAYDROID_PROC": str(self.proc),
            "FZ_WAYDROID_DIR": str(self.way),
            "FZ_WAYDROID_RUNUSER": str(self.runuser),
            "FZ_WAYDROID_SESSION_WAIT": "5",
            "FZ_PERSIST_MNT": str(self.persist),
            "FAKE_MOUNTS": str(self.persist),
            "FAKE_CALLS": str(self.calls),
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
        return self.write(self.bin / name, body + "\n", 0o755)

    def run_tool(self, *args, env=None):
        full = dict(self.env)
        if env:
            full.update(env)
        return subprocess.run([BASH, str(TOOL), *args], capture_output=True, text=True,
                              env=full, timeout=180)

    def run_ui(self, initialised):
        if initialised:
            self.write(self.way / "images/system.img", "system\n")
            self.write(self.way / "images/vendor.img", "vendor\n")
        env = {"PATH": str(self.bin), "FZ_WAYDROID_DIR": str(self.way),
               "FAKE_CALLS": str(self.calls)}
        return subprocess.run([BASH, str(UI)], capture_output=True, text=True,
                              env=env, timeout=60)

    def call_log(self):
        return self.calls.read_text(encoding="utf-8") if self.calls.exists() else ""

    def test_report_refuses_before_init(self):
        result = self.run_tool("report")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("images: not initialised", result.stdout)
        self.assertIn("sudo fz-waydroid init", result.stdout)
        self.assertEqual(self.call_log(), "")

    def test_after_refuses_before_init_without_starting_anything(self):
        result = self.run_tool("lifecycle", "--after", "--apks", str(self.apks))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("images: not initialised", result.stdout)
        self.assertIn("RESULT: FAIL", result.stdout)
        self.assertEqual(self.call_log(), "")

    def test_init_creates_the_images_before_starting_the_container(self):
        result = self.run_tool("init")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.call_log().splitlines()
        init_at = next(i for i, line in enumerate(calls) if line == "init -s VANILLA")
        start_at = next(i for i, line in enumerate(calls) if line == "systemctl start waydroid-container")
        self.assertLess(init_at, start_at)

    def test_a_failed_init_does_not_start_the_container(self):
        result = self.run_tool("init", env={"FAKE_INIT_RC": "1"})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("waydroid init failed", result.stdout)
        self.assertNotIn("systemctl start waydroid-container", self.call_log())

    def test_ui_wrapper_refuses_before_init(self):
        result = self.run_ui(False)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Waydroid is not initialised", result.stderr)
        self.assertIn("sudo fz-waydroid init", result.stderr)
        self.assertEqual(self.call_log(), "")

    def test_ui_wrapper_starts_after_init(self):
        result = self.run_ui(True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("show-full-ui", self.call_log())


if __name__ == "__main__":
    unittest.main()
