#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-accept (the one-command acceptance test): pure parsers, verdict logic and a crash-free smoke run."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin/fz-accept"
LOADER = importlib.machinery.SourceFileLoader("fz_accept", str(TOOL))
SPEC = importlib.util.spec_from_loader("fz_accept", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_accept"] = MOD
LOADER.exec_module(MOD)


class Parsers(unittest.TestCase):
    def test_failed_units(self):
        text = "● iio-sensor-proxy.service loaded failed failed IIO Sensor Proxy service\n  foo.service loaded failed failed Foo\n"
        self.assertEqual(MOD.parse_failed_units(text), {"iio-sensor-proxy.service", "foo.service"})
        self.assertEqual(MOD.parse_failed_units(""), set())

    def test_no_wifi_device_is_a_fault_on_the_laptop_and_a_skip_elsewhere(self):
        for laptop, status in ((True, "fail"), (False, "skip")):
            with self.subTest(laptop=laptop), mock.patch.object(MOD, "RESULTS", []), \
                    mock.patch.object(MOD, "sh", return_value=(0, "lo:loopback:connected\n")), \
                    mock.patch.object(MOD, "is_laptop", return_value=laptop):
                self.assertEqual(MOD.check_network(0), "none")
                self.assertEqual([(r["id"], r["status"]) for r in MOD.RESULTS], [("wifi", status)])

    def test_the_laptop_is_recognised_by_its_product_name(self):
        with mock.patch.object(MOD, "read", return_value=""):
            self.assertTrue(MOD.is_laptop("83N3"))
            self.assertFalse(MOD.is_laptop("QEMU Virtual Machine"))

    def test_nmcli_and_wifi_state(self):
        rows = MOD.parse_nmcli_devices("wlP4p1s0:wifi:connected\nlo:loopback:connected (externally)\np2p-dev-wlP4p1s0:wifi-p2p:disconnected\n")
        self.assertEqual(MOD.wifi_state(rows), "connected")
        self.assertEqual(MOD.wifi_state(MOD.parse_nmcli_devices("wlan0:wifi:disconnected\n")), "down")
        self.assertEqual(MOD.wifi_state(MOD.parse_nmcli_devices("lo:loopback:connected\n")), "none")

    def test_fz_app_status(self):
        p, b = MOD.parse_fz_app_status("fz-app: persistent: yes (/run/fz-persist)\nfz-app: bound: home, wifi, flatpak, pacman-cache\nfz-app: apps: 0 recorded")
        self.assertTrue(p)
        self.assertEqual(b, ["home", "wifi", "flatpak", "pacman-cache"])
        p, b = MOD.parse_fz_app_status("fz-app: persistent: no (nothing is mounted)\nfz-app: bound: none")
        self.assertFalse(p)
        self.assertEqual(b, [])

    def test_kernel_problems_ignore_ordinary_warnings_and_waydroid(self):
        text = "[ 1.0] ath12k: warning\n[ 2.0] BUG: unable to handle\n[ 3.0] Waydroid Oops lines are ignored\n[ 4.0] INFO: task blocked for more than 120 seconds"
        probs = MOD.kernel_problems(text)
        self.assertEqual(len(probs), 2)
        self.assertEqual(MOD.kernel_problems("clean\nstill clean"), [])

    def test_kernel_problems_ignore_android_init_panic_on_oops(self):
        # seen on the laptop on 2026-12-18: the Android container's init writes this line into dmesg (kernel taint 0)
        line = ("[  406.506775] init: Command 'write /proc/sys/kernel/panic_on_oops 1' action=init (/system/etc/init/hw/init.rc:281) "
                "took 0ms and failed: Unable to write to file '/proc/sys/kernel/panic_on_oops': open() failed: Read-only file system")
        self.assertEqual(MOD.kernel_problems(line), [])
        self.assertEqual(MOD.kernel_problems("init: Command 'write /proc/sys/kernel/panic_on_oops 1' failed"), [])
        # real problems still count, including a real Oops next to the Android line
        self.assertEqual(len(MOD.kernel_problems(line + "\n[ 500.1] Internal error: Oops: 0000000096000004 [#1] SMP")), 1)
        self.assertEqual(len(MOD.kernel_problems("[ 7.0] Oops - bad mode")), 1)

    def test_prev_shutdown_judgement(self):
        dirty = "[    4.7] FAT-fs (sda1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck."
        ok_log = "2026-11-29T17:30:51Z remount ro of /run/archiso/bootmnt ok after 0 retries"
        self.assertEqual(MOD.judge_prev_shutdown("", "")[0], "pass")
        # dirty at mount but the last Linux shutdown reported a clean remount: the flag came from outside (Windows)
        self.assertEqual(MOD.judge_prev_shutdown(dirty, ok_log)[0], "pass")
        # dirty and no sign of a clean shutdown
        self.assertEqual(MOD.judge_prev_shutdown(dirty, "")[0], "fail")
        self.assertEqual(MOD.judge_prev_shutdown(dirty, "2026-11-29T17:30:51Z remount ro of x FAILED")[0], "fail")
        # a real file system error always fails
        self.assertEqual(MOD.judge_prev_shutdown("EXT4-fs (sda2): error count since last fsck: 1", ok_log)[0], "fail")

    def test_battery_percent(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "energy_now").write_text("31150000\n")
            Path(d, "energy_full").write_text("62300000\n")
            self.assertEqual(MOD.battery_percent(d), 50)
            Path(d, "capacity").write_text("87\n")
            self.assertEqual(MOD.battery_percent(d), 87)
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(MOD.battery_percent(d))
            Path(d, "charge_now").write_text("1\n")
            Path(d, "charge_full").write_text("0\n")
            self.assertIsNone(MOD.battery_percent(d))

    def test_appimage_paths_match_what_fz_app_appimage_writes(self):
        home = os.path.join("home", "live")
        dest, desk = MOD.appimage_paths(home)
        self.assertEqual(dest, os.path.join(home, "Applications", "fz-accept-test.AppImage"))
        self.assertEqual(desk, os.path.join(home, ".local", "share", "applications", "fz-accept-test.desktop"))

    def test_stage1_appimage_installs_with_fz_app_as_the_user_and_returns_both_paths(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        with tempfile.TemporaryDirectory() as d:
            source = Path(d, "true")
            source.write_bytes(b"\x7fELF\x02\x01\x01\x00")
            home = Path(d, "home")
            home.mkdir()
            dest, desk = MOD.appimage_paths(str(home))
            calls = []

            def fake_sh(cmd, timeout=60):
                calls.append(cmd)
                Path(dest).parent.mkdir(parents=True, exist_ok=True)
                Path(desk).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
                os.chmod(dest, 0o755)
                Path(desk).write_text("[Desktop Entry]\n", encoding="utf-8")
                return 0, "installed fz-accept-test.AppImage"

            with mock.patch.object(MOD, "APPIMAGE_SOURCE", str(source)), \
                    mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home), "FZ_APP_HOME": str(home)}), \
                    mock.patch.object(MOD, "sh", fake_sh):
                info = MOD.stage1_appimage()
        self.assertEqual(info, {"file": dest, "desktop": desk})
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("fz-app appimage "))
        self.assertNotIn("sudo", calls[0])
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["appimage-install"], "pass")
        self.assertEqual(statuses["appimage-copy"], "pass")
        self.assertEqual(statuses["appimage-menu"], "pass")

    def test_stage1_appimage_is_skipped_when_running_as_root(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        calls = []
        with mock.patch.object(MOD.os, "geteuid", return_value=0, create=True), \
                mock.patch.object(MOD, "sh", lambda *a, **k: calls.append(a) or (0, "")):
            self.assertIsNone(MOD.stage1_appimage())
        self.assertEqual(calls, [])
        self.assertEqual(MOD.RESULTS[0]["id"], "appimage-install")
        self.assertEqual(MOD.RESULTS[0]["status"], "skip")
        self.assertIn("root", MOD.RESULTS[0]["detail"])

    def test_stage2_appimage_checks_runs_and_removes_only_the_recorded_files(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d, "Applications", "fz-accept-test.AppImage")
            desk = Path(d, ".local", "share", "applications", "fz-accept-test.desktop")
            dest.parent.mkdir(parents=True)
            desk.parent.mkdir(parents=True)
            dest.write_bytes(b"\x7fELF")
            os.chmod(dest, 0o755)
            desk.write_text("[Desktop Entry]\n", encoding="utf-8")
            keep = Path(d, "fz-accept-test.txt")
            keep.write_text("keep", encoding="utf-8")
            calls = []

            def fake_sh(cmd, timeout=60):
                calls.append(cmd)
                return 0, ""

            state = {"appimage": {"file": str(dest), "desktop": str(desk)}}
            with mock.patch.object(MOD, "sh", fake_sh):
                MOD.stage2_appimage(state)
            self.assertIsNone(state["appimage"])
            self.assertEqual(len(calls), 1)
            self.assertIn(str(dest), calls[0])
            self.assertFalse(dest.exists())
            self.assertFalse(desk.exists())
            self.assertTrue(keep.exists())
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["appimage-survived"], "pass")
        self.assertEqual(statuses["appimage-runs"], "pass")
        self.assertEqual(statuses["appimage-cleanup"], "pass")

    def test_stage2_appimage_skips_with_a_reason_when_stage1_did_not_install_it(self):
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        MOD.stage2_appimage({})
        self.assertEqual(len(MOD.RESULTS), 1)
        self.assertEqual(MOD.RESULTS[0]["id"], "appimage-survived")
        self.assertEqual(MOD.RESULTS[0]["status"], "skip")
        self.assertIn("did not install", MOD.RESULTS[0]["detail"])

    def test_desktop_exec_commands_use_the_first_token_of_every_exec_line(self):
        text = ('[Desktop Entry]\nExec="/opt/My App/bin/run" --gui %F\n\n'
                '[Desktop Action openWithOpenAnything]\nExec=fz-open --gui %F\n')
        self.assertEqual(MOD.desktop_exec_commands(text), ["/opt/My App/bin/run", "fz-open"])
        self.assertEqual(MOD.desktop_exec_commands(""), [])

    def test_successful_open_count_ignores_broken_lines_and_acceptance_files(self):
        text = "\n".join([
            "not json",
            json.dumps({"path": "/home/live/note.txt", "rc": 0}),
            json.dumps({"path": "/tmp/fz-accept-abc/sample.zip", "rc": 0}),
            json.dumps({"path": "/home/live/photo.jpg", "rc": 1}),
            json.dumps({"rc": 0}),
            json.dumps({"path": "/home/live/deb", "rc": 0}),
            "{broken",
        ])
        self.assertEqual(MOD.successful_opens(text), 2)
        self.assertEqual(MOD.successful_opens(""), 0)

    def test_open_anything_log_evidence_answers_without_asking(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        with tempfile.TemporaryDirectory() as d:
            home = Path(d, "home")
            (home / ".local/state/fz-open").mkdir(parents=True)
            (home / ".local/state/fz-open/runs.jsonl").write_text(
                '{"path": "/home/live/a.txt", "rc": 0}\nbroken\n{"path": "/home/live/b.zip", "rc": 0}\n',
                encoding="utf-8")
            cmdline = Path(d, "cmdline")
            cmdline.write_text("quiet splash\n")
            asked = []
            fake_stdin = mock.Mock()
            fake_stdin.isatty.return_value = True
            with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}), \
                    mock.patch.object(MOD, "CMDLINE", str(cmdline)), \
                    mock.patch.object(MOD.sys, "stdin", fake_stdin), \
                    mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "y"), \
                    mock.patch.object(MOD, "sh", lambda *a, **k: (0, "")):
                MOD.ask(True, True)
        result = [r for r in MOD.RESULTS if r["id"] == "human-open-anything"][0]
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["detail"], "confirmed from fz-open's log: 2 successful opens")
        self.assertFalse([p for p in asked if "Open Anything" in p])

    def test_open_anything_question_takes_the_label_from_the_service_menu(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "fz-open-anything.desktop")
            path.write_text('[Desktop Entry]\nName=Open Anything\nActions=openWithOpenAnything;\n\n'
                            '[Desktop Action openWithOpenAnything]\nName=Open with Test Entry\n'
                            'Exec=/usr/local/bin/fz-open --gui %F\n', encoding="utf-8")
            with mock.patch.object(MOD, "SERVICE_MENU_DESKTOP", str(path)):
                text = MOD.open_anything_question()
        self.assertIn('"Open with Test Entry"', text)
        self.assertIn("fz-open --gui", text)
        self.assertIn("viewer", text)

    def test_open_anything_desktop_check_requires_both_files_and_their_exec(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d, "fz-open")
            exe.write_text("#!/bin/sh\n", encoding="utf-8")
            if os.name != "nt":
                os.chmod(exe, 0o755)
            service = Path(d, "service.desktop")
            launcher = Path(d, "launcher.desktop")
            service.write_text("[Desktop Entry]\nName=Open Anything\n\n"
                               "[Desktop Action openWithOpenAnything]\nName=Open with Open Anything\n"
                               "Exec=%s --gui %%F\n" % exe.as_posix(), encoding="utf-8")
            launcher.write_text("[Desktop Entry]\nName=Open Anything\nExec=%s --gui %%F\n" % exe.as_posix(), encoding="utf-8")
            with mock.patch.object(MOD, "SERVICE_MENU_DESKTOP", str(service)), \
                    mock.patch.object(MOD, "LAUNCHER_DESKTOP", str(launcher)):
                MOD.check_open_anything_desktops()
            self.assertEqual(MOD.RESULTS[-1]["id"], "open-anything-menu")
            self.assertEqual(MOD.RESULTS[-1]["status"], "pass")

            MOD.RESULTS.clear()
            service.write_text("[Desktop Entry]\nName=Open Anything\n", encoding="utf-8")
            with mock.patch.object(MOD, "SERVICE_MENU_DESKTOP", str(service)), \
                    mock.patch.object(MOD, "LAUNCHER_DESKTOP", str(launcher)):
                MOD.check_open_anything_desktops()
            self.assertEqual(MOD.RESULTS[-1]["status"], "fail")
            self.assertIn("no Exec line", MOD.RESULTS[-1]["detail"])

            MOD.RESULTS.clear()
            launcher.unlink()
            with mock.patch.object(MOD, "SERVICE_MENU_DESKTOP", str(service)), \
                    mock.patch.object(MOD, "LAUNCHER_DESKTOP", str(launcher)):
                MOD.check_open_anything_desktops()
            self.assertEqual(MOD.RESULTS[-1]["status"], "fail")
            self.assertIn("missing", MOD.RESULTS[-1]["detail"])

            MOD.RESULTS.clear()
            service.write_text("[Desktop Entry]\nName=Open Anything\nExec=%s --gui %%F\n" % exe.as_posix(),
                               encoding="utf-8")
            launcher.write_text("[Desktop Entry]\nName=Open Anything\nExec=%s --gui %%F\n"
                                % Path(d, "missing-fz-open").as_posix(), encoding="utf-8")
            with mock.patch.object(MOD, "SERVICE_MENU_DESKTOP", str(service)), \
                    mock.patch.object(MOD, "LAUNCHER_DESKTOP", str(launcher)):
                MOD.check_open_anything_desktops()
            self.assertEqual(MOD.RESULTS[-1]["status"], "fail")
            self.assertIn("missing or not executable", MOD.RESULTS[-1]["detail"])

    @unittest.skipIf(sys.platform == "win32", "needs pwd")
    def test_desktop_user_prefers_sudo_user(self):
        old = os.environ.get("SUDO_USER")
        try:
            os.environ["SUDO_USER"] = "live"
            self.assertEqual(MOD.desktop_user(), "live")
        finally:
            if old is None:
                os.environ.pop("SUDO_USER", None)
            else:
                os.environ["SUDO_USER"] = old

    def test_stage1_state_remembers_the_test_appimage(self):
        info = {"file": "/home/live/Applications/fz-accept-test.AppImage",
                "desktop": "/home/live/.local/share/applications/fz-accept-test.desktop"}
        state = MOD.stage1_state("htop", info, "org.gnome.Calculator")
        self.assertTrue(state["stage1_done"])
        self.assertEqual(state["appimage"], info)
        self.assertEqual(state["flatpak"], "org.gnome.Calculator")

    def test_state_survives_an_unreadable_persistent_copy(self):
        """Regression: an old root-owned state file made stage 2 invisible and the owner repeated stage 1 twice."""
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            # "~" is HOME on POSIX and USERPROFILE on Windows
            with mock.patch.dict(os.environ, {"HOME": d, "USERPROFILE": d}), mock.patch.object(MOD, "PERSIST", d + "/persist"):
                MOD.save_state({"stage1_done": True, "boot": "abc", "time": 5})
                self.assertEqual(MOD.load_state().get("boot"), "abc")
                Path(d, "persist", "accept", "state.json").unlink()  # persistent copy gone or unreadable
                self.assertEqual(MOD.load_state().get("boot"), "abc")  # the home copy still answers
                Path(d, ".fz-accept-state.json").write_text("not json")
                self.assertEqual(MOD.load_state(), {})

    def test_module_blacklist_parsing(self):
        self.assertEqual(MOD.parse_module_blacklist("quiet module_blacklist=foo,dispcc_x1e80100 splash"),
                         {"foo", "dispcc_x1e80100"})
        self.assertEqual(MOD.parse_module_blacklist("quiet splash"), set())
        self.assertEqual(MOD.parse_module_blacklist("module_blacklist=a module_blacklist=dispcc_x1e80100,b"),
                         {"a", "dispcc_x1e80100", "b"})
        self.assertEqual(MOD.parse_module_blacklist("not_module_blacklist=dispcc_x1e80100"), set())

    def test_default_run_asks_nothing_and_no_mode_has_a_sound_test(self):
        from unittest import mock
        self.addCleanup(MOD.RESULTS.clear)
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        for full in (False, True):
            MOD.RESULTS.clear()
            asked, commands = [], []
            with self.subTest(full=full), mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "y"), \
                    mock.patch.object(MOD.sys, "stdin", fake_stdin), \
                    mock.patch.object(MOD, "OPEN_RUNS", ""), \
                    mock.patch.object(MOD, "sh", lambda cmd, *a, **k: commands.append(cmd) or (0, "")):
                MOD.ask(True, full)
                self.assertFalse([p for p in asked if "Front Left" in p or "Sound:" in p])
                self.assertFalse([c for c in commands if "speaker-test" in str(c)])
                self.assertNotIn("human-sound", {r["id"] for r in MOD.RESULTS})
                if full:
                    self.assertTrue([p for p in asked if "Open with Open Anything" in p])
                else:
                    self.assertEqual(asked, [])
                    self.assertEqual({r["status"] for r in MOD.RESULTS}, {"skip"})

    def test_blacklisted_display_driver_skips_external_even_with_full(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        asked = []
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        with tempfile.TemporaryDirectory() as d:
            cmdline = Path(d, "cmdline")
            cmdline.write_text("BOOT_IMAGE=froodzos module_blacklist=foo,dispcc_x1e80100 bar\n")
            with mock.patch.object(MOD, "CMDLINE", str(cmdline)), \
                    mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "y"), \
                    mock.patch.object(MOD.sys, "stdin", fake_stdin), mock.patch.object(MOD, "OPEN_RUNS", ""), \
                    mock.patch.object(MOD, "sh", lambda *a, **k: (0, "")):
                MOD.ask(True, True)
        self.assertEqual(len(asked), 4)
        self.assertFalse([p for p in asked if "External display" in p])
        self.assertTrue([p for p in asked if "Open Anything:" in p])
        external = [r for r in MOD.RESULTS if r["id"] == "human-external"][0]
        self.assertEqual(external["status"], "skip")
        self.assertEqual(external["detail"], "not supported in this build: the display driver is switched off")
        self.assertEqual(MOD.verdict(MOD.RESULTS)[0], "PASS")

    def test_external_answer_no_is_information_with_note(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        def answer(prompt=""):
            if prompt.startswith("  what did you see"):
                return "HDMI stayed black"
            return "n" if "External display" in prompt else "y"
        with tempfile.TemporaryDirectory() as d:
            cmdline = Path(d, "cmdline")
            cmdline.write_text("quiet splash\n")
            with mock.patch.object(MOD, "CMDLINE", str(cmdline)), \
                    mock.patch("builtins.input", answer), \
                    mock.patch.object(MOD.sys, "stdin", fake_stdin), mock.patch.object(MOD, "OPEN_RUNS", ""), \
                    mock.patch.object(MOD, "sh", lambda *a, **k: (0, "")):
                MOD.ask(True, True)
        external = [r for r in MOD.RESULTS if r["id"] == "human-external"][0]
        self.assertEqual(external["status"], "info")
        self.assertEqual(external["detail"], "answered no (outside the supported scope, does not count): HDMI stayed black")
        self.assertEqual(MOD.verdict(MOD.RESULTS)[0], "PASS")

    def test_answer_no_inside_the_scope_still_fails(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        def answer(prompt=""):
            if prompt.startswith("  what did you see"):
                return "no pointer"
            return "n" if "Touchpad:" in prompt else "y"
        with tempfile.TemporaryDirectory() as d:
            cmdline = Path(d, "cmdline")
            cmdline.write_text("quiet splash\n")
            with mock.patch.object(MOD, "CMDLINE", str(cmdline)), \
                    mock.patch("builtins.input", answer), \
                    mock.patch.object(MOD.sys, "stdin", fake_stdin), mock.patch.object(MOD, "OPEN_RUNS", ""), \
                    mock.patch.object(MOD, "sh", lambda *a, **k: (0, "")):
                MOD.ask(True, True)
        touchpad = [r for r in MOD.RESULTS if r["id"] == "human-touchpad"][0]
        self.assertEqual(touchpad["status"], "fail")
        self.assertEqual(touchpad["detail"], "answered no: no pointer")
        self.assertEqual(MOD.verdict(MOD.RESULTS)[0], "FAIL")

    @unittest.skipIf(os.name == "nt", "sysfs device names contain colons, which Windows file names cannot")
    def test_speaker_state_reads_both_amplifiers_and_counts_bus_clashes(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            for name, number in (("sdw:1:0:0217:0204:00:1", "2"), ("sdw:1:0:0217:0204:00:0", "1"), ("sdw:3:0:0217:010d:00:3", "1")):
                dev = Path(d, name)
                dev.mkdir()
                Path(dev, "status").write_text("Attached")
                Path(dev, "device_number").write_text(number)
            with mock.patch.object(MOD, "SDW_DEVICES", d), mock.patch.object(MOD, "sh", lambda *a, **k: (1, "0")):
                text = MOD.speaker_state()
        self.assertEqual(text, "amps: sdw:1:0:0217:0204:00:0 Attached dev=1; sdw:1:0:0217:0204:00:1 Attached dev=2 | bus clashes logged: 0")

    @unittest.skipIf(os.name == "nt", "needs a POSIX shell")
    def test_unreadable_kernel_log_is_not_reported_as_zero_clashes(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            sudo = Path(d, "sudo")
            for script, want in (("exit 1", "unknown (kernel log not readable)"), ("echo quiet", "0"),
                                 ("printf 'SWR bus clsh\\nx\\nSWR bus clsh\\n'", "2")):
                sudo.write_text("#!/bin/sh\n%s\n" % script)
                sudo.chmod(0o755)
                with self.subTest(script=script), mock.patch.dict(os.environ, {"PATH": d + os.pathsep + os.environ["PATH"]}), \
                        mock.patch.object(MOD, "SDW_DEVICES", d):
                    self.assertEqual(MOD.speaker_state(), "amps: none | bus clashes logged: " + want)

    def test_kde_ini_section_reads_only_the_exact_nested_group(self):
        text = ("# comment\n[Libinput][Defaults][Touchpad]\nTapToClick=true\nNaturalScroll=1\n"
                "[Libinput][Defaults][Pointer]\nNaturalScroll=false\n")
        values = MOD.parse_kde_ini_section(text, "Libinput][Defaults][Touchpad")
        self.assertEqual(values, {"TapToClick": "true", "NaturalScroll": "1"})
        self.assertEqual(MOD.parse_kde_ini_section(text, "missing"), {})

    def test_config_boolean_accepts_kconfig_true_spellings(self):
        for value in ("true", "TRUE", "1", "yes", "on", " true "):
            self.assertTrue(MOD.config_boolean(value), value)
        for value in ("false", "0", "no", "off", "", None):
            self.assertFalse(MOD.config_boolean(value), value)

    def test_busctl_reply_parsers(self):
        self.assertEqual(MOD.busctl_strings('as 2 "i2c-FTCS0038:00" "other"'), ["i2c-FTCS0038:00", "other"])
        self.assertEqual(MOD.busctl_strings(""), [])
        self.assertTrue(MOD.busctl_boolean("b true"))
        self.assertFalse(MOD.busctl_boolean("b false"))
        self.assertFalse(MOD.busctl_boolean(""))

    def test_verdict_only_fails_on_a_failure(self):
        r = [{"status": "pass"}, {"status": "skip"}, {"status": "info"}]
        self.assertEqual(MOD.verdict(r)[0], "PASS")
        r.append({"status": "fail"})
        v, c = MOD.verdict(r)
        self.assertEqual(v, "FAIL")
        self.assertEqual(c["fail"], 1)


class InputChecks(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        self.mock = mock
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kcminput = Path(self.tmp.name, "kcminputrc")

    def write_kcminput(self, tap="true", natural="true"):
        self.kcminput.write_text("[Libinput][Defaults][Touchpad]\nTapToClick=%s\nNaturalScroll=%s\n" % (tap, natural),
                                 encoding="utf-8")
        return str(self.kcminput)

    def test_touchpad_defaults_are_checked_without_a_live_session(self):
        with self.mock.patch.object(MOD, "KCMINPUT", self.write_kcminput()), \
                self.mock.patch.object(MOD, "sh", lambda *a, **k: (1, "")):
            MOD.check_touchpad_settings()
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["touchpad-defaults"], "pass")
        self.assertEqual(statuses["touchpad-tap"], "skip")
        self.assertEqual(statuses["touchpad-natural-scroll"], "skip")

    def test_touchpad_defaults_fail_when_a_key_is_missing_or_false(self):
        with self.mock.patch.object(MOD, "KCMINPUT", self.write_kcminput(tap="false")), \
                self.mock.patch.object(MOD, "sh", lambda *a, **k: (1, "")):
            MOD.check_touchpad_settings()
        defaults = [r for r in MOD.RESULTS if r["id"] == "touchpad-defaults"][0]
        self.assertEqual(defaults["status"], "fail")
        self.assertIn("TapToClick=false", defaults["detail"])

    def test_live_kwin_touchpad_properties_decide_tap_and_scroll(self):
        def fake_sh(cmd, *args, **kwargs):
            if "devicesSysNames" in cmd:
                return 0, 'as 1 "i2c-FTCS0038:00"'
            if " touchpad" in cmd:
                return 0, "b true"
            if " tapToClick" in cmd:
                return 0, "b true"
            if " naturalScroll" in cmd:
                return 0, "b false"
            return 1, "unexpected"
        with self.mock.patch.object(MOD, "KCMINPUT", self.write_kcminput()), \
                self.mock.patch.object(MOD, "sh", fake_sh):
            MOD.check_touchpad_settings()
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["touchpad-tap"], "pass")
        self.assertEqual(statuses["touchpad-natural-scroll"], "fail")

    def test_headphone_jack_control_pass_fail_and_missing_amixer(self):
        card_controls = ("numid=7,iface=CARD,name='Headphone Jack'\n"
                         "numid=8,iface=CARD,name='Mic Jack'\n"
                         "numid=9,iface=MIXER,name='Speaker Playback Volume'")
        with self.mock.patch.object(MOD, "sh", lambda *a, **k: (0, card_controls)):
            MOD.check_headphone_jack()
        self.assertEqual(MOD.RESULTS[-1]["status"], "pass")
        self.assertIn("Headphone Jack", MOD.RESULTS[-1]["detail"])
        MOD.RESULTS.clear()
        with self.mock.patch.object(MOD, "sh", lambda *a, **k: (0, "numid=1,iface=CARD,name='Headset Jack'")):
            MOD.check_headphone_jack()
        self.assertEqual(MOD.RESULTS[-1]["status"], "pass")
        MOD.RESULTS.clear()
        with self.mock.patch.object(MOD, "sh", lambda *a, **k: (0, "numid=2,iface=MIXER,name='Speaker Playback Volume'\n"
                                                                    "numid=3,iface=CARD,name='Mic Jack'")):
            MOD.check_headphone_jack()
        self.assertEqual(MOD.RESULTS[-1]["status"], "fail")
        self.assertIn("Mic Jack", MOD.RESULTS[-1]["detail"])  # the report names what the card does expose
        MOD.RESULTS.clear()
        with self.mock.patch.object(MOD, "sh", lambda *a, **k: (127, "not found")):
            MOD.check_headphone_jack()
        self.assertEqual(MOD.RESULTS[-1]["status"], "skip")
        MOD.RESULTS.clear()
        with self.mock.patch.object(MOD, "sh") as sh:
            MOD.check_headphone_jack(False)
        sh.assert_not_called()
        self.assertEqual(MOD.RESULTS[-1]["status"], "skip")
        self.assertIn("no sound card", MOD.RESULTS[-1]["detail"])


    def test_headphone_jack_check_lists_card_controls_not_the_simple_mixer(self):
        # Regression (laptop, 2026-12-06): `amixer scontents` never lists iface=CARD jack controls, so the
        # check failed on a real sound card. It must ask for `controls`.
        seen = []

        def fake_sh(cmd, *args, **kwargs):
            seen.append(cmd)
            return 0, "numid=7,iface=CARD,name='Headphone Jack'"
        with self.mock.patch.object(MOD, "sh", fake_sh):
            MOD.check_headphone_jack()
        self.assertEqual(len(seen), 1)
        self.assertIn("amixer -c 0 controls", seen[0])
        self.assertNotIn("scontents", seen[0])

    def test_touchpad_check_tries_the_second_kwin_path_and_keeps_the_first_error_text(self):
        calls = []

        def fake_sh(cmd, *args, **kwargs):
            calls.append(cmd)
            if "devicesSysNames" in cmd and "/org/kde/KWin/InputDevice " in cmd:
                return 0, 'as 1 "i2c-FTCS0038:00"'
            if "devicesSysNames" in cmd:
                return 1, "Failed to get property devicesSysNames: Unknown object"
            if " touchpad" in cmd or " tapToClick" in cmd:
                return 0, "b true"
            if " naturalScroll" in cmd:
                return 0, "b true"
            return 1, "unexpected"
        with self.mock.patch.object(MOD, "KCMINPUT", self.write_kcminput()), \
                self.mock.patch.object(MOD, "sh", fake_sh):
            MOD.check_touchpad_settings()
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["touchpad-tap"], "pass")
        self.assertEqual(statuses["touchpad-natural-scroll"], "pass")
        self.assertEqual(sum("devicesSysNames" in c for c in calls), 2)

    def test_touchpad_skip_says_why_kwin_did_not_answer(self):
        with self.mock.patch.object(MOD, "KCMINPUT", self.write_kcminput()), \
                self.mock.patch.object(MOD, "sh", lambda *a, **k: (1, "Failed to connect to bus: No such file")):
            MOD.check_touchpad_settings()
        tap = [r for r in MOD.RESULTS if r["id"] == "touchpad-tap"][0]
        self.assertEqual(tap["status"], "skip")
        self.assertIn("Failed to connect to bus", tap["detail"])
        self.assertIn("shipped default", tap["detail"])


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host")
class ShellHelper(unittest.TestCase):
    def test_timeout_returns_even_when_a_grandchild_keeps_the_pipe_open(self):
        t0 = time.monotonic()
        rc, out = MOD.sh("sleep 30 & sleep 30", 2)
        self.assertEqual(rc, 124)
        self.assertIn("timed out", out)
        self.assertLess(time.monotonic() - t0, 15)

    def test_normal_output_and_exit_code(self):
        self.assertEqual(MOD.sh("echo hi; echo err >&2; exit 3"), (3, "hi\nerr"))


class WindowsPinTable(unittest.TestCase):
    def app(self, sid):
        return next(a for a in MOD.WINDOWS_APPS if a["sid"] == sid)

    def test_sumatra_pdf_is_pinned_for_arm64_with_a_sha256(self):
        app = self.app("sumatra-arm64")
        self.assertEqual(app["label"], "SumatraPDF")
        self.assertEqual(app["arch"], "arm64")
        self.assertEqual(app["installer"], "SumatraPDF-3.6.1-arm64-install.exe")
        self.assertRegex(app["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(app["sha256"], "758e6e870ffeb87ea44f4424f47043578ca35462cf026f43f6ff9fd334b3d0fa")
        self.assertEqual(app["install_args"], ("-install", "-silent"))
        self.assertIn("SumatraPDF.exe", app["exe"])
        # no option makes this version finish by itself, so the check is that its window stays open
        self.assertEqual(app["run_args"], ())
        self.assertGreaterEqual(app["window_seconds"], 10)
        self.assertTrue(app["optional"])

    def test_7zip_pins_and_result_names_are_unchanged(self):
        arm, x64 = self.app("arm64"), self.app("x64")
        self.assertEqual(arm["installer"], "7z2606-arm64.exe")
        self.assertEqual(arm["sha256"], "036a00d478ef81f4b4b85fb37b0f934d558341f3f51aa7d36d2a26454740e625")
        self.assertEqual(arm["install_args"], ("/S",))
        self.assertEqual(arm["exe"], "drive_c/Program Files/7-Zip/7z.exe")
        self.assertEqual(arm["run_args"], ("i",))
        self.assertFalse(arm["optional"])
        self.assertEqual(x64["installer"], "7z2606-x64.exe")
        self.assertEqual(x64["sha256"], "9b697f65ecc2d9b0152f5ee96d72dde522a7827690349d9307935dacf40f42ec")
        self.assertEqual(x64["install_args"], ("/S",))
        self.assertFalse(x64["optional"])
        self.assertEqual(MOD.WINDOWS_INSTALL_OK, (0, 3010, 1641, 194, 105))


@unittest.skipIf(sys.platform == "win32", "needs a POSIX shell for the fake fz-wine-run")
class WindowsPrograms(unittest.TestCase):
    def setUp(self):
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)

    def fake_wine_run(self, directory):
        script = Path(directory, "fz-wine-run")
        script.write_text(
            "#!/bin/sh\n"
            "if [ -n \"$FZ_TEST_MARKER\" ]; then echo called >> \"$FZ_TEST_MARKER\"; fi\n"
            "if [ -n \"$FZ_TEST_LOG\" ]; then echo \"$*\" >> \"$FZ_TEST_LOG\"; fi\n"
            "if [ \"$1\" = \"--dry-run\" ]; then\n"
            "  echo 'warning: the prefix follows' >&2\n"
            "  printf '{\"prefix\": \"%s\"}\\n' \"$FZ_TEST_PREFIX\"\n"
            "  exit 0\n"
            "fi\n"
            "if [ \"$1\" = \"--remove-menu\" ]; then\n"
            "  target=$(readlink -f \"$2\")\n"
            "  for f in \"$HOME/.local/share/applications/fz-wine-\"*.desktop; do\n"
            "    [ -f \"$f\" ] || continue\n"
            "    grep -Fq \"X-FroodzOS-Wine-Prefix=$target\" \"$f\" && rm -f \"$f\"\n"
            "  done\n"
            "  exit 0\n"
            "fi\n"
            "last=\"\"\n"
            "for arg in \"$@\"; do\n"
            "  last=\"$arg\"\n"
            "  if [ \"$arg\" = \"-install\" ]; then\n"
            "    mkdir -p \"$FZ_TEST_PREFIX/drive_c/users/tester/AppData/Local/SumatraPDF\"\n"
            "    : > \"$FZ_TEST_PREFIX/drive_c/users/tester/AppData/Local/SumatraPDF/SumatraPDF.exe\"\n"
            "    exit ${FZ_TEST_INSTALL_RC:-0}\n"
            "  fi\n"
            "done\n"
            "if [ \"$last\" = \"/S\" ]; then\n"
            "  mkdir -p \"$FZ_TEST_PREFIX/drive_c/Program Files/7-Zip\"\n"
            "  : > \"$FZ_TEST_PREFIX/drive_c/Program Files/7-Zip/7z.exe\"\n"
            "  exit ${FZ_TEST_INSTALL_RC:-0}\n"
            "fi\n"
            "[ -z \"$FZ_TEST_WINDOW\" ] || exec sleep 30\n"
            "exit 0\n", encoding="utf-8")
        script.chmod(0o755)

    def app(self, sid):
        return next(a for a in MOD.WINDOWS_APPS if a["sid"] == sid)

    def env(self, home, bindir, prefix=""):
        values = {"HOME": str(home), "USERPROFILE": str(home),
                  "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", "")}
        if prefix:
            values["FZ_TEST_PREFIX"] = prefix
        return values

    def test_installer_with_a_wrong_hash_is_never_run(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            source = folder / "7z2606-arm64.exe"
            source.write_bytes(b"not the pinned installer")
            marker = Path(d, "called")
            self.fake_wine_run(bindir)
            env = self.env(home, bindir, str(home / ".local/share/fz-wine/prefixes/7z2606-arm64"))
            env["FZ_TEST_MARKER"] = str(marker)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(MOD, "WINDOWS_APPS", (dict(self.app("arm64"), installer=source.name, sha256="0" * 64),)):
                found = MOD.stage1_windows(str(folder))
        self.assertEqual(found, [])
        self.assertFalse(marker.exists())
        result = [r for r in MOD.RESULTS if r["id"] == "windows-install-arm64"][0]
        self.assertEqual(result["status"], "fail")
        self.assertIn("not run", result["detail"])

    def test_successful_install_is_saved_in_state(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            source = folder / "7z2606-arm64.exe"
            source.write_bytes(b"pinned installer")
            digest = MOD.sha256_file(str(source))
            prefix = str(home / ".local/share/fz-wine/prefixes/7z2606-arm64")
            self.fake_wine_run(bindir)
            Path(prefix).parent.mkdir(parents=True)
            Path(prefix + ".ready").write_text("image 0123456789ab\n")
            with mock.patch.dict(os.environ, self.env(home, bindir, prefix)), \
                    mock.patch.object(MOD, "WINDOWS_APPS", (dict(self.app("arm64"), installer=source.name, sha256=digest),)), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                found = MOD.stage1_windows(str(folder))
                MOD.save_state(MOD.stage1_state("htop", None, windows=found))
                saved = MOD.load_state()
            detail = [r for r in MOD.RESULTS if r["id"] == "windows-install-arm64"][0]["detail"]
            self.assertIn("shared Windows files: in the image", detail)
            self.assertEqual(MOD.windows_base(""), "its own full copy")
        exe = str(Path(prefix, "drive_c/Program Files/7-Zip/7z.exe"))
        self.assertEqual(found, [{"arch": "arm64", "exe": exe, "prefix": prefix}])
        self.assertEqual(saved["windows"], found)
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["windows-install-arm64"], "pass")
        self.assertEqual(statuses["windows-run-arm64"], "pass")

    def test_a_bad_installer_exit_status_still_checks_and_records_the_program(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            source = folder / "7z2606-arm64.exe"
            source.write_bytes(b"pinned installer")
            digest = MOD.sha256_file(str(source))
            prefix = str(home / ".local/share/fz-wine/prefixes/7z2606-arm64")
            logs = home / ".local/state/fz-wine/logs"
            logs.mkdir(parents=True)
            (logs / "run.log").write_text("first line\nwine: the last line\n")
            self.fake_wine_run(bindir)
            env = dict(self.env(home, bindir, prefix), FZ_TEST_INSTALL_RC="137")
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(MOD, "WINDOWS_APPS", (dict(self.app("arm64"), installer=source.name, sha256=digest),)):
                found = MOD.stage1_windows(str(folder))
        self.assertEqual([e["prefix"] for e in found], [prefix])
        results = {r["id"]: r for r in MOD.RESULTS}
        self.assertEqual(results["windows-install-arm64"]["status"], "fail")
        self.assertIn("installer exit 137", results["windows-install-arm64"]["detail"])
        self.assertIn("wine: the last line", results["windows-install-arm64"]["detail"])
        self.assertEqual(results["windows-run-arm64"]["status"], "pass")

    def test_missing_sumatra_installer_is_information_not_a_failure(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            self.fake_wine_run(bindir)
            with mock.patch.dict(os.environ, self.env(home, bindir)), \
                    mock.patch.object(MOD, "WINDOWS_APPS", (self.app("sumatra-arm64"),)):
                found = MOD.stage1_windows(str(folder))
        self.assertEqual(found, [])
        result = [r for r in MOD.RESULTS if r["id"] == "windows-install-sumatra-arm64"][0]
        self.assertEqual(result["status"], "info")
        self.assertIn("optional installer", result["detail"])

    def test_sumatra_installer_with_a_wrong_hash_is_never_run(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            source = folder / "SumatraPDF-3.6.1-arm64-install.exe"
            source.write_bytes(b"not the pinned installer")
            marker = Path(d, "called")
            self.fake_wine_run(bindir)
            env = self.env(home, bindir, str(home / ".local/share/fz-wine/prefixes/sumatrapdf-3.6.1-arm64-i-0123456789ab"))
            env["FZ_TEST_MARKER"] = str(marker)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(MOD, "WINDOWS_APPS",
                                      (dict(self.app("sumatra-arm64"), installer=source.name, sha256="0" * 64),)):
                found = MOD.stage1_windows(str(folder))
        self.assertEqual(found, [])
        self.assertFalse(marker.exists())
        result = [r for r in MOD.RESULTS if r["id"] == "windows-install-sumatra-arm64"][0]
        self.assertEqual(result["status"], "fail")
        self.assertIn("not run", result["detail"])

    def test_sumatra_opens_its_window_and_survives_the_reboot(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
            for path in (home, bindir, folder):
                path.mkdir()
            source = folder / "SumatraPDF-3.6.1-arm64-install.exe"
            source.write_bytes(b"pinned installer")
            digest = MOD.sha256_file(str(source))
            prefix = str(home / ".local/share/fz-wine/prefixes/sumatrapdf-3.6.1-arm64-i-0123456789ab")
            Path(prefix).parent.mkdir(parents=True)
            Path(prefix + ".ready").write_text("image 0123456789ab\n")
            calls = Path(d, "calls")
            self.fake_wine_run(bindir)
            env = dict(self.env(home, bindir, prefix), FZ_TEST_LOG=str(calls), WAYLAND_DISPLAY="wayland-1",
                       FZ_TEST_WINDOW="1")
            apps = (dict(self.app("sumatra-arm64"), installer=source.name, sha256=digest, window_seconds=1),)
            with mock.patch.dict(os.environ, env), mock.patch.object(MOD, "WINDOWS_APPS", apps):
                found = MOD.stage1_windows(str(folder))
            exe = str(Path(prefix, "drive_c/users/tester/AppData/Local/SumatraPDF/SumatraPDF.exe"))
            self.assertEqual(found, [{"arch": "arm64", "sid": "sumatra-arm64", "label": "SumatraPDF",
                                      "exe": exe, "prefix": prefix}])
            statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
            self.assertEqual(statuses["windows-install-sumatra-arm64"], "pass")
            self.assertEqual(statuses["windows-run-sumatra-arm64"], "pass")
            logged = calls.read_text(encoding="utf-8")
            self.assertIn("-install -silent", logged)
            self.assertIn("--no-gui %s\n" % exe, logged)
            state = {"windows": found}
            with mock.patch.dict(os.environ, env), mock.patch.object(MOD, "WINDOWS_APPS", apps), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                MOD.stage2_windows(state)
            self.assertEqual(Path(exe).is_file(), False)
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["windows-survived-sumatra-arm64"], "pass")
        self.assertEqual(statuses["windows-cleanup"], "pass")
        self.assertIsNone(state["windows"])

    def window_app(self, behaviour, display="wayland-1"):
        """run_windows_app on a window program whose fake launcher behaves as told."""
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir = Path(d, "home"), Path(d, "bin")
            logs = home / ".local/state/fz-wine/logs"
            logs.mkdir(parents=True)
            bindir.mkdir()
            for name, body in (("fz-wine-run", behaviour), ("systemctl", "exit 1")):
                (bindir / name).write_text("#!/bin/sh\nLOG='%s/run.log'\n%s\n" % (logs, body), encoding="utf-8")
                (bindir / name).chmod(0o755)
            env = dict(self.env(home, bindir), DISPLAY="", WAYLAND_DISPLAY=display)
            with mock.patch.dict(os.environ, env):
                return MOD.run_windows_app({"run_args": (), "window_seconds": 1}, "/x/App.exe")

    def test_a_window_program_must_stay_open(self):
        self.assertEqual(self.window_app("echo ready > \"$LOG\"; exec sleep 30")[0], "pass")
        status, detail = self.window_app("echo crashed > \"$LOG\"; exit 0")
        self.assertEqual(status, "fail")
        self.assertIn("did not stay open", detail)

    def test_a_window_program_without_a_usable_display_fails(self):
        status, detail = self.window_app("echo 'err:winediag:nodrv_CreateWindow no driver' > \"$LOG\"; exec sleep 30")
        self.assertEqual(status, "fail")
        self.assertIn("no usable display", detail)

    def test_a_window_program_is_skipped_without_a_desktop(self):
        status, detail = self.window_app("exit 0", display="")
        self.assertEqual(status, "skip")
        self.assertIn("needs a running desktop", detail)

    def test_desktop_env_comes_from_the_users_service_manager(self):
        from unittest import mock
        out = "HOME=/home/live\nDISPLAY=:1\nWAYLAND_DISPLAY=wayland-1\nXAUTHORITY=/run/user/1000/xauth_x\nLANG=C"
        with mock.patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": "", "XAUTHORITY": ""}), \
                mock.patch.object(MOD, "sh", return_value=(0, out)):
            self.assertEqual(MOD.desktop_env(), {"DISPLAY": ":1", "WAYLAND_DISPLAY": "wayland-1",
                                                 "XAUTHORITY": "/run/user/1000/xauth_x"})

    def test_installer_exit_3010_and_1641_are_accepted(self):
        from unittest import mock
        for rc in ("3010", "1641"):
            with self.subTest(rc=rc), tempfile.TemporaryDirectory() as d:
                MOD.RESULTS.clear()
                home, bindir, folder = Path(d, "home"), Path(d, "bin"), Path(d, "windows")
                for path in (home, bindir, folder):
                    path.mkdir()
                source = folder / "7z2606-arm64.exe"
                source.write_bytes(b"pinned installer")
                digest = MOD.sha256_file(str(source))
                prefix = str(home / ".local/share/fz-wine/prefixes/7z2606-arm64")
                self.fake_wine_run(bindir)
                env = dict(self.env(home, bindir, prefix), FZ_TEST_INSTALL_RC=rc)
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(MOD, "WINDOWS_APPS",
                                          (dict(self.app("arm64"), installer=source.name, sha256=digest),)):
                    found = MOD.stage1_windows(str(folder))
                self.assertEqual([e["prefix"] for e in found], [prefix])
                result = [r for r in MOD.RESULTS if r["id"] == "windows-install-arm64"][0]
                self.assertEqual(result["status"], "pass")
                self.assertIn("installer exit %d" % (int(rc) % 256), result["detail"])

    def test_stage2_fails_when_the_installed_sumatra_exe_is_missing(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir = Path(d, "home"), Path(d, "bin")
            for path in (home, bindir):
                path.mkdir()
            prefix = home / ".local/share/fz-wine/prefixes/sumatrapdf-3.6.1-arm64-i-0123456789ab"
            prefix.mkdir(parents=True)
            exe = prefix / "drive_c/users/tester/AppData/Local/SumatraPDF/SumatraPDF.exe"
            self.fake_wine_run(bindir)
            state = {"windows": [{"arch": "arm64", "sid": "sumatra-arm64", "label": "SumatraPDF",
                                  "exe": str(exe), "prefix": str(prefix)}]}
            with mock.patch.dict(os.environ, self.env(home, bindir, str(prefix))), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                MOD.stage2_windows(state)
        result = [r for r in MOD.RESULTS if r["id"] == "windows-survived-sumatra-arm64"][0]
        self.assertEqual(result["status"], "fail")
        self.assertIn("installed program missing", result["detail"])

    def test_stage2_passes_and_cleans_only_the_test_prefix(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir = Path(d, "home"), Path(d, "bin")
            for path in (home, bindir):
                path.mkdir()
            fz = home / ".local/share/fz-wine"
            prefix = fz / "prefixes/7z2606-arm64"
            exe = prefix / "drive_c/Program Files/7-Zip/7z.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"MZ")
            Path(str(prefix) + ".ready").write_text("")
            Path(str(prefix) + ".lock").write_text("")
            work = fz / "work/7z2606-arm64/work"
            work.mkdir(parents=True)
            (work / "stuck").write_text("x")
            os.chmod(work, 0)
            base = fz / "base"
            base.mkdir()
            (base / "keep").write_text("keep")
            cache = home / ".cache/fz-accept-windows"
            (cache / "arm64").mkdir(parents=True)
            apps = home / ".local/share/applications"
            apps.mkdir(parents=True)
            desk = apps / "fz-wine-7z2606-arm64-0123456789abcdef.desktop"
            desk.write_text("[Desktop Entry]\nX-FroodzOS-Wine-Prefix=%s\n" % prefix)
            self.fake_wine_run(bindir)
            state = {"windows": [{"arch": "arm64", "exe": str(exe), "prefix": str(prefix)}]}
            with mock.patch.dict(os.environ, self.env(home, bindir, str(prefix))), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                MOD.stage2_windows(state)
                self.assertFalse(prefix.exists())
                self.assertFalse(desk.exists())
                self.assertFalse(Path(str(prefix) + ".ready").exists())
                self.assertFalse(Path(str(prefix) + ".lock").exists())
                self.assertFalse((fz / "work/7z2606-arm64").exists())
                self.assertFalse(cache.exists())
                self.assertEqual((base / "keep").read_text(), "keep")
        statuses = {r["id"]: r["status"] for r in MOD.RESULTS}
        self.assertEqual(statuses["windows-survived-arm64"], "pass")
        self.assertEqual(statuses["windows-cleanup"], "pass")
        self.assertIsNone(state["windows"])

    def test_cleanup_refuses_a_prefix_outside_the_prefixes_folder(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir = Path(d, "home"), Path(d, "bin")
            for path in (home, bindir):
                path.mkdir()
            fz = home / ".local/share/fz-wine"
            base = fz / "base"
            base.mkdir(parents=True)
            (base / "keep").write_text("keep")
            exe = base / "7z.exe"
            exe.write_bytes(b"MZ")
            self.fake_wine_run(bindir)
            state = {"windows": [{"arch": "x64", "exe": str(exe), "prefix": str(base)}]}
            with mock.patch.dict(os.environ, self.env(home, bindir, str(base))), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                MOD.stage2_windows(state)
                self.assertTrue((base / "keep").exists())
        cleanup = [r for r in MOD.RESULTS if r["id"] == "windows-cleanup"][0]
        self.assertEqual(cleanup["status"], "fail")
        self.assertIn("outside", cleanup["detail"])
        self.assertIsNone(state["windows"])

    def test_cleanup_does_not_follow_a_symlinked_test_prefix(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            home, bindir = Path(d, "home"), Path(d, "bin")
            for path in (home, bindir):
                path.mkdir()
            fz = home / ".local/share/fz-wine"
            prefixes = fz / "prefixes"
            other = prefixes / "7z2606-other"
            exe = other / "drive_c/Program Files/Other/other.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"MZ")
            link = prefixes / "7z2606-arm64"
            os.symlink(other, link)
            apps = home / ".local/share/applications"
            apps.mkdir(parents=True)
            desk = apps / "fz-wine-7z2606-other-0123456789abcdef.desktop"
            desk.write_text("[Desktop Entry]\nX-FroodzOS-Wine-Prefix=%s\n" % other)
            self.fake_wine_run(bindir)
            state = {"windows": [{"arch": "arm64", "exe": str(exe), "prefix": str(link)}]}
            with mock.patch.dict(os.environ, self.env(home, bindir, str(link))), \
                    mock.patch.object(MOD, "PERSIST", str(Path(d, "persist"))):
                MOD.stage2_windows(state)
            self.assertTrue(desk.exists())
            self.assertTrue(link.is_symlink())
            self.assertTrue(other.exists())
        cleanup = [r for r in MOD.RESULTS if r["id"] == "windows-cleanup"][0]
        self.assertEqual(cleanup["status"], "fail")
        self.assertIn("symlink", cleanup["detail"])


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host")
class Smoke(unittest.TestCase):
    def test_stage1_without_persistence_runs_to_the_end_and_writes_json(self):
        with tempfile.TemporaryDirectory(prefix="fz-accept-t-") as d:
            env = dict(os.environ, FZ_PERSIST_MNT=d + "/persist", FZ_ACCEPT_BOOTMNT=d + "/bootmnt", HOME=d)
            r = subprocess.run([sys.executable, str(TOOL), "--stage1", "--no-prompts", "--no-flatpak", "--report-dir", d + "/rep"],
                               capture_output=True, text=True, env=env, timeout=240)
            self.assertNotIn("Traceback", r.stderr + r.stdout)
            self.assertIn("ACCEPT_STAGE=1", r.stdout)
            self.assertIn(r.returncode, (0, 1))
            reports = sorted(Path(d, "rep").glob("accept-stage1-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
            self.assertEqual(body["stage"], 1)
            self.assertIn(body["verdict"], ("PASS", "FAIL"))
            ids = {x["id"] for x in body["results"]}
            for want in ("identity", "system", "persist", "open-anything", "open-anything-menu", "appimage-install",
                         "wine", "human-touchpad", "human-open-anything", "prev-shutdown", "speaker-order"):
                self.assertIn(want, ids)
            human = [x for x in body["results"] if x["id"].startswith("human-")]
            self.assertTrue(human and all(x["status"] == "skip" for x in human))
            self.assertTrue(Path(d, "rep").glob("accept-stage1-*.txt"))


if __name__ == "__main__":
    unittest.main()
