#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for `fz-waydroid lifecycle`: a fake waydroid on PATH, no root, Android or hardware."""
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-waydroid"
BASH = shutil.which("bash")

APP = "org.fz.alpha"
APK = "alpha.apk"
DATA = b"fake apk bytes\n"
SHA = hashlib.sha256(DATA).hexdigest()

FAKE_WAYDROID = r"""#!/bin/sh
echo "$*" >> "$FAKE_CALLS"
case "$1" in
  status)
    if [ -e "$FAKE_RUNNING" ]; then echo "Session: RUNNING"; else echo "Session: STOPPED"; fi
    if [ -e "$FAKE_DIED" ]; then echo "Container: STOPPED"; else echo "Container: RUNNING"; fi
    exit 0
    ;;
  session)
    # like the real client: without WAYLAND_DISPLAY it looks for wayland-0 and gives up when that is missing
    if [ "$2" = start ]; then
      sock="$XDG_RUNTIME_DIR/${WAYLAND_DISPLAY:-wayland-0}"
      echo "display $sock" >> "$FAKE_CALLS"
      if [ ! -e "$sock" ]; then echo "Wayland socket '$sock' doesn't exist; are you running a Wayland compositor?"; exit 1; fi
      : > "$FAKE_RUNNING"
    fi
    if [ "$2" = stop ]; then rm -f "$FAKE_RUNNING"; fi
    exit 0
    ;;
  app)
    [ "$2" = install ] && [ -f "$3" ] || { echo "app: bad install" >&2; exit 1; }
    name=$(basename "$3")
    pkg=$(awk -F '\t' -v n="$name" '$1==n {print $2; exit}' "$FAKE_APK_MAP")
    [ -n "$pkg" ] || { echo "no package for $name" >&2; exit 1; }
    if [ -f "$FAKE_FAIL_INSTALL" ] && grep -qx "$pkg" "$FAKE_FAIL_INSTALL"; then exit 1; fi
    printf '%s\n' "$pkg" >> "$FAKE_INSTALLED"
    [ -e "$FAKE_NO_DATA" ] || mkdir -p "$FAKE_ANDROID/data/data/$pkg"
    exit 0
    ;;
  shell)
    # like the real client: options without "--" are its own (a usage error), and it never passes on an exit status
    shift
    if [ "$1" = -- ]; then shift; else
      for a in "$@"; do case "$a" in -*) echo "waydroid: error: unrecognized arguments: $a" >&2; exit 2;; esac; done
    fi
    if [ "$1" = /system/bin/sh ]; then
      shift; [ "$1" = -c ] || exit 0
      script=$2; shift 3
      FAKE_INNER=1 sh -c "$script" sh "$0" android "$@"
    else
      "$0" android "$@"
    fi
    exit 0
    ;;
  android)
    shift
    cmd=$1; shift
    case "$cmd" in
      getprop)
        case "$1" in
          ro.product.cpu.abilist) cat "$FAKE_ABI_FILE" ;;
          ro.product.cpu.abi) head -n 1 "$FAKE_ABI_FILE" ;;
          sys.boot_completed)
            n=$(cat "$FAKE_BOOT_POLLS" 2>/dev/null || echo 0)
            if [ "$n" -gt 0 ]; then echo $((n-1)) > "$FAKE_BOOT_POLLS"; echo ""; else echo 1; fi ;;
          *) echo "" ;;
        esac
        exit 0
        ;;
      ping)
        [ -e "$FAKE_NET_FAIL" ] && exit 1
        exit 0
        ;;
      curl)
        if [ -e "$FAKE_NO_CURL" ]; then echo "curl: inaccessible or not found" >&2; exit 127; fi
        if [ -e "$FAKE_HTTPS_FAIL" ]; then echo "curl: (7) connection refused" >&2; exit 7; fi
        exit 0
        ;;
      pidof)
        if [ -e "$FAKE_NO_PROCESS" ]; then exit 1; fi
        # a start during the replacement of the app is lost; the next one counts
        if [ -e "$FAKE_LOST_START" ]; then exit 1; fi
        echo 4242; exit 0
        ;;
      dumpsys)
        # an app that was there before: its time changes only some polls after the install returned
        if [ -f "$FAKE_REPLACE_POLLS" ]; then
          n=$(cat "$FAKE_REPLACE_POLLS")
          if [ "$n" -gt 0 ]; then echo $((n-1)) > "$FAKE_REPLACE_POLLS"; echo "    lastUpdateTime=2026-12-27 10:00:00"
          else echo "    lastUpdateTime=2026-12-31 03:00:00"; fi
        fi
        exit 0
        ;;
      logcat)
        echo "12-31 03:00:00.000 I/ActivityManager( 100): Killing 4241:$FAKE_LOG_PKG/u0a1 (adj 0): stop $FAKE_LOG_PKG due to installPackageLI"
        echo "12-31 03:00:00.000 I/Other( 100): $FAKE_LOG_PKG private text"
        exit 0
        ;;
      wget|busybox|toybox)
        if [ -e "$FAKE_NO_WGET" ]; then echo "wget: not found" >&2; exit 127; fi
        if [ -e "$FAKE_HTTPS_FAIL" ]; then echo "wget: connection refused" >&2; exit 1; fi
        exit 0
        ;;
      pm)
        [ "$1" = list ] && [ "$2" = packages ] || exit 1
        if [ -n "$3" ]; then
          if [ -f "$FAKE_INSTALLED" ] && grep -qx "$3" "$FAKE_INSTALLED"; then echo "package:$3"; fi
        elif [ -f "$FAKE_INSTALLED" ]; then
          sed 's/^/package:/' "$FAKE_INSTALLED"
        fi
        exit 0
        ;;
      monkey)
        pkg=; syskeys=2.0
        while [ $# -gt 0 ]; do
          if [ "$1" = -p ]; then pkg=$2; shift; fi
          if [ "$1" = --pct-syskeys ]; then syskeys=$2; shift; fi
          shift
        done
        if [ -f "$FAKE_LOST_START" ]; then
          n=$(cat "$FAKE_LOST_START"); if [ "$n" -gt 0 ]; then echo $((n-1)) > "$FAKE_LOST_START"; else rm -f "$FAKE_LOST_START"; fi
        fi
        # like the real container (laptop run of 2026-12-27)
        if [ "$syskeys" != 0 ]; then echo "** SYS_KEYS has no physical keys but with factor $syskeys%."; exit 251; fi
        if [ -f "$FAKE_FAIL_LAUNCH" ] && grep -qx "$pkg" "$FAKE_FAIL_LAUNCH"; then
          echo "No activities found to run, monkey aborted" >&2; exit 1
        fi
        if [ ! -f "$FAKE_INSTALLED" ] || ! grep -qx "$pkg" "$FAKE_INSTALLED"; then
          echo "No activities found to run, monkey aborted" >&2; exit 1
        fi
        echo "Events injected: 1"
        exit 0
        ;;
      ls)
        if [ "$1" = -d ]; then
          [ -d "$FAKE_ANDROID$2" ] || exit 1
          echo "$2"; exit 0
        fi
        if [ "$1" = -a ]; then
          [ -d "$FAKE_ANDROID$2" ] || exit 1
          ls -a "$FAKE_ANDROID$2"; exit $?
        fi
        exit 1
        ;;
      touch)
        p="$FAKE_ANDROID$1"
        mkdir -p "$(dirname "$p")" 2>/dev/null
        : > "$p"
        exit 0
        ;;
      *) exit 0 ;;
    esac
    ;;
esac
exit 0
"""

FAKE_RUNUSER = """#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in
    -u) shift 2 ;;
    --) shift; break ;;
    *) break ;;
  esac
done
exec "$@"
"""


@unittest.skipIf(sys.platform == "win32" or not BASH, "needs a POSIX host with bash")
class WaydroidLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-waydroid-lifecycle-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.apks = self.tmp / "apks"
        self.apks.mkdir()
        self.way = self.tmp / "var/lib/waydroid"
        self.write(self.way / "images/system.img", "system\n")
        self.write(self.way / "images/vendor.img", "vendor\n")
        self.persist = self.tmp / "run/fz-persist"
        self.persist.mkdir(parents=True)
        # a short path of its own: a socket name may not be longer than 107 characters
        self.runuser = Path(tempfile.mkdtemp(prefix="fzr-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, str(self.runuser), True)
        self.calls = self.tmp / "calls"
        self.installed = self.write(self.tmp / "installed", "")
        self.running = self.tmp / "running"
        self.android = self.tmp / "android"
        self.android.mkdir()
        self.map = self.write(self.tmp / "apk-map", "")
        self.abi = self.write(self.tmp / "abi", "arm64-v8a\n")
        self.state = self.way / "fz-lifecycle.state"

        self.write(self.apks / APK, DATA, 0o644)
        self.write(self.apks / "apps.tsv", "%s\t%s\t%s\n" % (APP, APK, SHA))

        self.stub("waydroid", FAKE_WAYDROID)
        self.stub("runuser", FAKE_RUNUSER)
        self.stub("systemctl", 'echo "systemctl $*" >> "$FAKE_CALLS"\n'
                               'if [ "$2" = show-environment ] && [ -n "$FAKE_USER_DISPLAY" ]; then '
                               'echo "WAYLAND_DISPLAY=$FAKE_USER_DISPLAY"; fi\nexit 0')
        self.wayland("wayland-1")
        self.stub("mountpoint", 'case ":$FAKE_MOUNTS:" in *":$2:"*) exit 0;; esac\nexit 1')
        self.stub("id", 'case "$*" in "-u tester") echo "${FAKE_DESKTOP_UID:-1000}";; *) echo 0;; esac')
        self.stub("getent", 'case "$1" in passwd) echo "tester:x:1000:1000::/home/tester:/bin/bash";; *) exit 0;; esac')
        self.stub("logger", "exit 0")
        self.stub("modprobe", 'echo "modprobe $*" >> "$FAKE_CALLS"')
        self.stub("dmesg", 'cat "$FAKE_DMESG" 2>/dev/null')
        self.dev = self.tmp / "dev"
        self.dev.mkdir()
        for node in ("binder", "vndbinder", "hwbinder"):
            (self.dev / node).symlink_to("/dev/null")  # any character device

        env = dict(os.environ)
        env.update({
            "FZ_WAYDROID_PATH": str(self.bin) + os.pathsep + env.get("PATH", ""),
            "FZ_WAYDROID_LOG": str(self.tmp / "fz-waydroid.log"),
            "FZ_WAYDROID_DIR": str(self.way),
            "FZ_WAYDROID_RUNUSER": str(self.runuser),
            "FZ_WAYDROID_SESSION_WAIT": "2",
            "FZ_WAYDROID_BOOT_WAIT": "10",
            "FZ_WAYDROID_INSTALL_WAIT": "0",
            "FZ_WAYDROID_LAUNCH_WAIT": "0",
            "FZ_WAYDROID_NET_TRIES": "1",
            "FZ_WAYDROID_DEVDIR": str(self.dev),
            "FZ_WAYDROID_POLL": "0.1",
            "FAKE_DIED": str(self.tmp / "died"),
            "FAKE_DMESG": str(self.tmp / "dmesg.txt"),
            "FAKE_BOOT_POLLS": str(self.tmp / "boot-polls"),
            "FAKE_NO_CURL": str(self.tmp / "no-curl"),
            "FAKE_NO_PROCESS": str(self.tmp / "no-process"),
            "FAKE_LOST_START": str(self.tmp / "lost-start"),
            "FAKE_REPLACE_POLLS": str(self.tmp / "replace-polls"),
            "FAKE_LOG_PKG": APP,
            "FZ_PERSIST_MNT": str(self.persist),
            "FAKE_MOUNTS": str(self.way),
            "FAKE_CALLS": str(self.calls),
            "FAKE_RUNNING": str(self.running),
            "FAKE_INSTALLED": str(self.installed),
            "FAKE_FAIL_INSTALL": str(self.tmp / "fail-install"),
            "FAKE_FAIL_LAUNCH": str(self.tmp / "fail-launch"),
            "FAKE_APK_MAP": str(self.map),
            "FAKE_ANDROID": str(self.android),
            "FAKE_NO_DATA": str(self.tmp / "no-data"),
            "FAKE_ABI_FILE": str(self.abi),
            "FAKE_NET_FAIL": str(self.tmp / "net-fail"),
            "FAKE_HTTPS_FAIL": str(self.tmp / "https-fail"),
            "FAKE_NO_WGET": str(self.tmp / "no-wget"),
        })
        self.env = env

    def write(self, path, text, mode=None):
        if isinstance(text, bytes):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
        if mode is not None:
            os.chmod(path, mode)
        return path

    def wayland(self, name):
        """A real socket, as the compositor makes it, next to its lock file."""
        folder = self.runuser / "1000"
        folder.mkdir(exist_ok=True)
        self.write(folder / (name + ".lock"), "")
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        server.bind(str(folder / name))

    def stub(self, name, body):
        return self.write(self.bin / name, "#!/bin/sh\n" + body + "\n", 0o755)

    def map_app(self, apk=APK, package=APP):
        text = self.map.read_text(encoding="utf-8")
        self.write(self.map, text + "%s\t%s\n" % (apk, package))

    def before(self, *args):
        return self.run_tool("lifecycle", "--before", "--apks", str(self.apks), *args)

    def after(self, *args):
        return self.run_tool("lifecycle", "--after", "--apks", str(self.apks), *args)

    def test_waits_until_an_app_that_was_there_is_replaced(self):
        """Laptop, 2026-12-31: F-Droid was there from an earlier run, was started during its replacement and lost."""
        self.map_app()
        self.write(self.tmp / "replace-polls", "3")
        self.env["FZ_WAYDROID_INSTALL_WAIT"] = "20"
        done = self.before()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("second try", done.stdout)
        calls = self.calls.read_text(encoding="utf-8")
        self.assertGreaterEqual(calls.split("android monkey")[0].count("android dumpsys package " + APP), 4)

    def test_no_sign_of_a_replacement_is_said_and_goes_on(self):
        self.map_app()
        self.write(self.tmp / "replace-polls", "9999")
        done = self.before()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("did not report the installed app as replaced", done.stdout)

    def test_a_lost_start_is_tried_once_more_and_said(self):
        self.map_app()
        self.write(self.tmp / "lost-start", "1")
        done = self.before()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("launched on the second try (first: no %s process" % APP, done.stdout)
        self.assertIn("installPackageLI", done.stdout)
        self.assertNotIn("private text", done.stdout)

    def test_two_lost_starts_fail_with_the_reason(self):
        self.map_app()
        self.write(self.tmp / "lost-start", "9")
        done = self.before()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r"launch failed \(no .* process .* after the launch, twice\) \[FAIL\]")
        self.assertEqual(self.calls.read_text(encoding="utf-8").count("android monkey"), 2)

    def run_tool(self, *args):
        return subprocess.run([BASH, str(TOOL), *args], capture_output=True, text=True,
                              env=self.env, timeout=180)

    def call_log(self):
        return self.calls.read_text(encoding="utf-8") if self.calls.exists() else ""

    def test_before_installs_launches_writes_marker_and_saves_state(self):
        self.map_app()
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("session: started [ok]", result.stdout)
        self.assertIn("ABI: arm64-v8a (arm64 only) [ok]", result.stdout)
        self.assertIn("DNS inside Android: f-droid.org", result.stdout)
        self.assertIn("HTTPS inside Android: https://f-droid.org/ fetched with curl [ok]", result.stdout)
        self.assertIn("app %s: installed, launched, marker in /data/data/%s [ok]" % (APP, APP), result.stdout)
        self.assertIn("RESULT: PREPARED (1 app(s)", result.stdout)
        calls = self.call_log()
        self.assertIn("app install", calls)
        self.assertIn("android monkey --pct-syskeys 0 -p %s" % APP, calls)
        self.assertNotIn("init", calls)
        state = self.state.read_text(encoding="utf-8")
        self.assertIn("phase\tbefore", state)
        self.assertIn("\tmarker\t", state)
        markers = list((self.android / "data/data" / APP).glob(".fz-lifecycle-*"))
        self.assertEqual(len(markers), 1)
        self.assertIn(markers[0].name.split("-", 2)[-1], state)

    def test_after_verifies_install_launch_and_surviving_marker(self):
        self.map_app()
        first = self.before()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        before_calls = self.call_log()
        result = self.after()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("app %s: still installed, launched, marker survived [ok]" % APP, result.stdout)
        self.assertIn("RESULT: PASS (1 app(s) installed and launched after a restart", result.stdout)
        self.assertNotIn(" app install", self.call_log()[len(before_calls):])

    def test_after_fails_when_the_marker_did_not_survive(self):
        self.map_app()
        self.assertEqual(self.before().returncode, 0)
        for marker in (self.android / "data/data" / APP).glob(".fz-lifecycle-*"):
            marker.unlink()
        result = self.after()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("marker did not survive", result.stdout)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_after_fails_when_the_app_is_no_longer_installed(self):
        self.map_app()
        self.assertEqual(self.before().returncode, 0)
        self.write(self.installed, "")
        result = self.after()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no longer installed", result.stdout)

    def test_after_without_a_before_state_fails_clearly(self):
        self.map_app()
        result = self.after()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no readable state file", result.stdout)
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_state_file_fallback_is_reported_as_unproven_data(self):
        self.map_app()
        self.write(self.tmp / "no-data", "")
        first = self.before()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn("marker not feasible, state file only (app data not proven) [info]", first.stdout)
        self.assertIn("\tstate\t", self.state.read_text(encoding="utf-8"))
        result = self.after()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("state-only, app data not proven", result.stdout)
        self.assertIn("1 state-only", result.stdout)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_missing_apk_is_info_and_skipped(self):
        self.map_app()
        self.write(self.apks / "apps.tsv",
                   "%s\t%s\t%s\nmissing.app\tmissing.apk\t%s\n" % (APP, APK, SHA, SHA))
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("missing.apk is missing", result.stdout)
        self.assertIn("[info: skipped]", result.stdout)
        self.assertIn("RESULT: PREPARED (1 app(s)", result.stdout)
        self.assertNotIn("missing.app", self.installed.read_text(encoding="utf-8"))
        after = self.after()
        self.assertEqual(after.returncode, 0, after.stdout + after.stderr)
        self.assertIn("skipped in --before", after.stdout)
        self.assertIn("RESULT: PASS (1 app(s)", after.stdout)

    def test_a_pinned_hash_mismatch_fails_before_installing(self):
        self.map_app()
        self.write(self.apks / "apps.tsv", "%s\t%s\t%s\n" % (APP, APK, "0" * 64))
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("sha256 mismatch", result.stdout)
        self.assertIn("[FAIL]", result.stdout)
        self.assertNotIn("app install", self.call_log())
        self.assertIn("RESULT: FAIL", result.stdout)

    def test_uninitialised_waydroid_is_reported_before_anything_starts(self):
        (self.way / "images/vendor.img").unlink()
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("images: not initialised", result.stdout)
        self.assertIn("fz-waydroid init", result.stdout)
        self.assertEqual(self.call_log(), "")

    def test_arm64_only_abi_is_required(self):
        self.map_app()
        self.write(self.abi, "arm64-v8a,armeabi-v7a\n")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("ABI: arm64-v8a,armeabi-v7a", result.stdout)
        self.assertIn("need arm64-v8a with no 32-bit ABI [FAIL]", result.stdout)

    def test_dns_failure_fails_the_run(self):
        self.map_app()
        self.write(self.tmp / "net-fail", "")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("DNS inside Android: ping f-droid.org failed [FAIL]", result.stdout)

    def test_the_session_gets_the_real_socket_name(self):
        # the laptop's desktop is on wayland-1; without a name Waydroid looks for wayland-0 and gives up
        self.map_app()
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("session: starting as tester on wayland-1", result.stdout)
        self.assertIn("display %s/1000/wayland-1" % self.runuser, self.call_log())

    def test_the_name_from_the_users_service_manager_wins_over_another_socket(self):
        self.map_app()
        self.wayland("wayland-7")
        self.env["FAKE_USER_DISPLAY"] = "wayland-1"
        result = self.before()
        self.assertIn("session: starting as tester on wayland-1", result.stdout)

    def test_a_name_without_a_socket_is_not_used(self):
        self.map_app()
        self.env["FAKE_USER_DISPLAY"] = "wayland-9"
        result = self.before()
        self.assertIn("session: starting as tester on wayland-1", result.stdout)

    def test_no_desktop_is_named_as_the_reason(self):
        self.map_app()
        (self.runuser / "1000/wayland-1").unlink()
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no Wayland socket", result.stdout)
        self.assertNotIn("session start", self.call_log())

    def test_the_reason_waydroid_gives_is_in_the_report(self):
        self.map_app()
        text = (self.bin / "waydroid").read_text(encoding="utf-8")
        self.write(self.bin / "waydroid", text.replace(': > "$FAKE_RUNNING"', 'echo "WayDroid container is not listening"'), 0o755)
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("could not be started (WayDroid container is not listening) [FAIL]", result.stdout)

    def test_it_waits_until_android_has_booted(self):
        self.map_app()
        self.write(self.tmp / "boot-polls", "2\n")
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("boot: Android finished booting after", result.stdout)

    def test_android_that_never_boots_fails_and_installs_nothing(self):
        self.map_app()
        self.write(self.tmp / "boot-polls", "999\n")
        self.env["FZ_WAYDROID_BOOT_WAIT"] = "1"
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("did not finish booting within 1 s [FAIL]", result.stdout)
        self.assertNotIn("app install", self.call_log())

    def test_binder_is_loaded_before_the_container_service_starts(self):
        self.map_app()
        self.before()
        calls = self.call_log().splitlines()
        self.assertLess(calls.index("modprobe binder_linux"), calls.index("systemctl start waydroid-container"))

    def test_a_missing_binder_device_is_named_and_not_waited_for(self):
        # what LXC leaves behind is an ordinary file, which is just as useless as no file
        self.write(self.way / "waydroid.cfg", "[waydroid]\nbinder = binder\nvndbinder = vndbinder\nhwbinder = hwbinder\n")
        (self.dev / "binder").unlink()
        (self.dev / "hwbinder").unlink()
        self.write(self.dev / "hwbinder", "")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("binder devices are missing in %s: binder hwbinder [FAIL]" % self.dev, result.stdout)
        self.assertNotIn("app install", self.call_log())
        self.assertIn("session stop", self.call_log())

    def test_the_device_names_saved_by_waydroid_are_the_ones_checked(self):
        self.map_app()
        self.write(self.way / "waydroid.cfg",
                   "[waydroid]\nbinder = anbox-binder\nvndbinder = anbox-vndbinder\nhwbinder = anbox-hwbinder\n")
        self.assertIn("anbox-binder anbox-vndbinder anbox-hwbinder [FAIL]", self.before().stdout)
        for node in ("binder", "vndbinder", "hwbinder"):
            (self.dev / node).rename(self.dev / ("anbox-" + node))
        self.assertIn("boot: Android finished booting", self.before().stdout)

    def test_android_that_stops_by_itself_is_reported_at_once_with_its_reason(self):
        self.write(self.tmp / "boot-polls", "999\n")
        self.write(self.tmp / "died", "")
        self.write(self.tmp / "dmesg.txt",
                   "[ 281.1] init: Service vold has 'reboot_on_failure' option and failed, shutting down system.\n"
                   "[ 281.2] init: Got shutdown_command 'reboot,vold-failed' Calling HandlePowerctlMessage()\n"
                   "[ 281.3] init: Clear action queue\n")
        self.write(self.way / "waydroid.log", "useful line\nFailed to add presence handler: None\n")
        self.env["FZ_WAYDROID_BOOT_WAIT"] = "60"
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Android stopped by itself after \d s \(.*reboot,vold-failed.*\) \[FAIL\]")
        log = (self.tmp / "fz-waydroid.log").read_text(encoding="utf-8")
        self.assertIn("useful line", log)
        self.assertNotIn("presence handler", log)
        self.assertIn("session stop", self.call_log())

    def test_an_app_without_a_running_process_is_not_launched(self):
        self.map_app()
        self.write(self.tmp / "no-process", "")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no %s process" % APP, result.stdout)

    def test_https_falls_back_to_wget(self):
        self.map_app()
        self.write(self.tmp / "no-curl", "")
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("fetched with wget [ok]", result.stdout)

    def test_https_without_a_downloader_is_incomplete_not_a_claim(self):
        self.map_app()
        self.write(self.tmp / "no-curl", "")
        self.write(self.tmp / "no-wget", "")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("HTTPS inside Android: not verified", result.stdout)
        self.assertIn("RESULT: INCOMPLETE", result.stdout)
        self.assertTrue(self.state.is_file())

    def test_https_failure_fails_the_run(self):
        self.map_app()
        self.write(self.tmp / "https-fail", "")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("HTTPS inside Android: https://f-droid.org/ failed", result.stdout)

    def test_launch_failure_fails_the_app(self):
        self.map_app()
        self.write(self.tmp / "fail-launch", APP + "\n")
        result = self.before()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("launch failed", result.stdout)

    def test_an_already_running_session_is_not_started_again(self):
        self.map_app()
        self.write(self.running, "")
        result = self.before()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("session: already RUNNING [ok]", result.stdout)
        self.assertNotIn("session start", self.call_log())

    def test_google_apps_are_refused(self):
        self.write(self.apks / "apps.tsv", "com.google.android.apps.docs\t%s\t\n" % APK)
        result = self.before()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("Google app", result.stderr)
        self.assertEqual(self.call_log(), "")

    def test_report_file_gets_the_same_lines_and_is_reused_by_after(self):
        self.map_app()
        report = self.tmp / "lifecycle.txt"
        first = self.before("--report", str(report))
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), first.stdout)
        self.assertTrue(report.read_text(encoding="utf-8").startswith("fz-waydroid lifecycle:"))
        second = self.after("--report", str(report))
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(report.read_text(encoding="utf-8"), second.stdout)
        self.assertEqual(list(self.tmp.glob("lifecycle.txt.*")), [])

    def test_report_file_refuses_a_symlink(self):
        self.map_app()
        target = self.write(self.tmp / "keep.txt", "keep\n")
        link = self.tmp / "report-link"
        os.symlink(target, link)
        result = self.before("--report", str(link))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("symlink", result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep\n")

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.run_tool("lifecycle", "--before").returncode, 2)
        self.assertEqual(self.run_tool("lifecycle", "--apks", str(self.apks)).returncode, 2)
        self.assertEqual(self.run_tool("lifecycle", "--before", "--after", "--apks", str(self.apks)).returncode, 2)
        self.assertEqual(self.run_tool("lifecycle", "--before", "--apks", str(self.tmp / "absent")).returncode, 2)
        self.assertEqual(self.run_tool("lifecycle", "--before", "--apks", str(self.apks), "--bogus").returncode, 2)

    def test_app_option_forms_the_table_without_a_manifest(self):
        self.map_app()
        (self.apks / "apps.tsv").unlink()
        result = self.run_tool("lifecycle", "--before", "--apks", str(self.apks), "--app", "%s=%s=%s" % (APP, APK, SHA))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PREPARED", result.stdout)

    def test_the_table_has_three_columns_at_most(self):
        self.write(self.apks / "apps.tsv", "%s\t%s\t%s\textra\n" % (APP, APK, SHA))
        result = self.before()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("more than 3 fields", result.stderr)


if __name__ == "__main__":
    unittest.main()
