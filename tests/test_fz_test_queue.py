#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-test-queue: fixed extra tests, timeouts, saved state and no double runs (fake tools only)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin"
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
SCRIPT = BIN / "fz-test-queue"

_loader = importlib.machinery.SourceFileLoader("fz_test_queue", str(SCRIPT))
_spec = importlib.util.spec_from_loader("fz_test_queue", _loader)
MOD = importlib.util.module_from_spec(_spec)
sys.modules["fz_test_queue"] = MOD
_loader.exec_module(MOD)


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-queue-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.persist = self.root / "persist"
        self.bluetooth = self.root / "bluetooth"
        self.bluetooth.mkdir()
        self.asound = self.root / "cards"
        self.boot_ids = ["boot-one"]
        for patcher in (
            mock.patch.object(MOD, "is_root", lambda: True),
            mock.patch.object(MOD.fz_diag, "PERSIST", str(self.persist)),
            mock.patch.object(MOD.fz_diag, "boot_id", lambda: self.boot_ids[-1]),
            mock.patch.object(MOD, "BLUETOOTH_ROOT", str(self.bluetooth)),
            mock.patch.object(MOD, "ASOUND_CARDS", str(self.asound)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.clear_env()
        self.addCleanup(self.clear_env)

    def clear_env(self):
        for name in ("FZ_TEST_QUEUE_FAN_TOOL", "FZ_TEST_QUEUE_BLUETOOTHCTL", "FZ_TEST_QUEUE_AMIXER",
                     "FZ_TEST_QUEUE_BLUETOOTH", "FZ_TEST_QUEUE_ASOUND"):
            os.environ.pop(name, None)

    def fake_script(self, name, body):
        path = self.root / (name + ".py")
        path.write_text(body, encoding="utf-8")
        return [sys.executable, str(path)]

    def main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = MOD.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def state_file(self):
        return self.persist / "accept" / "fz-test-queue.json"

    def state(self):
        return json.loads(self.state_file().read_text())

    def rows(self):
        state = self.state()
        return {row["id"]: row for row in state["items"]}

    def good_audio(self):
        self.asound.write_text(" 0 [x1e80100       ]: simple-card - X1E80100\n", encoding="utf-8")
        return self.fake_script("amixer_ok", "print(\"numid=1,iface=MIXER,name='Master'\")\n"
                                             "print(\"numid=2,iface=MIXER,name='Speaker'\")\n")


class Listing(QueueTest):
    def test_list_shows_the_three_known_ids(self):
        rc, out, _ = self.main(["--list"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.split(), ["fan", "bluetooth", "audio"])

    def test_unknown_and_repeated_ids_are_refused_before_anything_runs(self):
        never = mock.Mock(side_effect=AssertionError("must not run"))
        with mock.patch.object(MOD, "fan_command", never):
            rc, _, err = self.main(["--items", "gpu", "--request-id", "rid"])
            self.assertEqual(rc, 2)
            self.assertIn("unknown test id", err)
            rc, _, err = self.main(["--items", "fan,fan", "--request-id", "rid"])
            self.assertEqual(rc, 2)
            self.assertIn("repeated test id", err)
            rc, _, err = self.main(["--items", "fan;rm -rf /", "--request-id", "rid"])
            self.assertEqual(rc, 2)
            self.assertIn("unknown test id", err)
        never.assert_not_called()
        self.assertFalse(self.state_file().exists())

    def test_root_is_required_to_run_items(self):
        with mock.patch.object(MOD, "is_root", lambda: False):
            rc, _, err = self.main(["--items", "fan", "--request-id", "rid"])
        self.assertEqual(rc, 2)
        self.assertIn("root", err)
        self.assertFalse(self.state_file().exists())

    def test_status_shows_saved_results_or_none(self):
        rc, out, _ = self.main(["--status"])
        self.assertEqual(rc, 0)
        self.assertIn("no saved results", out)
        self.assertTrue(MOD.state_path().endswith(os.path.join("accept", "fz-test-queue.json")))


class Items(QueueTest):
    def test_fan_pass_saves_running_first_then_pass_with_reason_and_duration(self):
        snapshot = self.root / "snapshot.json"
        script = self.fake_script(
            "fan_ok",
            "import json\nfrom pathlib import Path\n"
            "state = json.loads(Path(%r).read_text(encoding='utf-8'))\n"
            "Path(%r).write_text(json.dumps(state), encoding='utf-8')\n"
            "print(json.dumps({'ok': True, 'rpm': 2100, 'temp_c': 42.5}))\n"
            % (str(self.state_file()), str(snapshot)))
        with mock.patch.object(MOD, "fan_command", lambda: script):
            rc, out, _ = self.main(["--items", "fan", "--request-id", "rid"])
        self.assertEqual(rc, 0)
        running = json.loads(snapshot.read_text())
        running_rows = {row["id"]: row for row in running["items"]}
        self.assertEqual((running_rows["fan"]["status"], running_rows["fan"]["boot_id"]), ("running", "boot-one"))
        self.assertIn("fan: PASS", out)
        row = self.rows()["fan"]
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["boot_id"], "boot-one")
        self.assertIn("2100", row["reason"])
        self.assertIsInstance(row["seconds"], float)

    def test_a_failed_item_does_not_stop_the_next_one(self):
        fail = self.fake_script("fan_fail", "import sys\nprint('fan exploded')\nsys.exit(1)\n")
        good = self.good_audio()
        with mock.patch.object(MOD, "fan_command", lambda: fail), \
                mock.patch.object(MOD, "audio_controls_command", lambda card: good):
            rc, _, _ = self.main(["--items", "fan,audio", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        rows = self.rows()
        self.assertEqual(rows["fan"]["status"], "FAIL")
        self.assertIn("fan exploded", rows["fan"]["reason"])
        self.assertEqual(rows["audio"]["status"], "PASS")

    def test_a_hung_item_times_out_and_the_next_item_still_runs(self):
        sleep = self.fake_script("fan_sleep", "import time\ntime.sleep(10)\n")
        good = self.good_audio()
        old = MOD.ITEM_TABLE["fan"]
        with mock.patch.object(MOD, "fan_command", lambda: sleep), \
                mock.patch.object(MOD, "audio_controls_command", lambda card: good), \
                mock.patch.dict(MOD.ITEM_TABLE, {"fan": dict(old, timeout=0.4)}):
            started = time.monotonic()
            rc, _, _ = self.main(["--items", "fan,audio", "--request-id", "rid"])
            elapsed = time.monotonic() - started
        self.assertEqual(rc, 1)
        self.assertLess(elapsed, 8.0)
        rows = self.rows()
        self.assertEqual(rows["fan"]["status"], "TIMEOUT")
        self.assertIn("timed out", rows["fan"]["reason"])
        self.assertEqual(rows["audio"]["status"], "PASS")

    @unittest.skipIf(sys.platform == "win32", "process groups are POSIX only")
    def test_a_timeout_kills_the_whole_process_group(self):
        marker = self.root / "child-alive"
        child = ("import time\nfrom pathlib import Path\ntime.sleep(1.0)\n"
                 "Path(%r).write_text('alive', encoding='utf-8')\n" % str(marker))
        parent = ("import subprocess, sys, time\n"
                  "subprocess.Popen([sys.executable, '-c', %r])\n"
                  "time.sleep(30)\n" % child)
        script = self.fake_script("fan_group", parent)
        old = MOD.ITEM_TABLE["fan"]
        with mock.patch.object(MOD, "fan_command", lambda: script), \
                mock.patch.dict(MOD.ITEM_TABLE, {"fan": dict(old, timeout=0.4)}):
            rc, _, _ = self.main(["--items", "fan", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        time.sleep(1.5)
        self.assertFalse(marker.exists(), "a descendant survived the timeout")
        self.assertEqual(self.rows()["fan"]["status"], "TIMEOUT")

    def test_running_from_an_earlier_boot_is_hung_and_not_run_again(self):
        self.state_file().parent.mkdir(parents=True, exist_ok=True)
        self.state_file().write_text(json.dumps({
            "version": 1, "request_id": "rid",
            "items": [{"id": "fan", "title": "Fan status", "status": "running", "boot_id": "boot-old",
                       "started_epoch": time.time()}]}), encoding="utf-8")
        never = mock.Mock(side_effect=AssertionError("hung item must not run again"))
        good = self.good_audio()
        with mock.patch.object(MOD, "fan_command", never), \
                mock.patch.object(MOD, "audio_controls_command", lambda card: good):
            rc, out, _ = self.main(["--items", "fan,audio", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        never.assert_not_called()
        rows = self.rows()
        self.assertEqual(rows["fan"]["status"], "HUNG")
        self.assertIn("earlier boot", rows["fan"]["reason"])
        self.assertEqual(rows["audio"]["status"], "PASS")
        self.assertIn("fan: HUNG", out)

    def test_finished_items_and_hung_items_are_not_run_twice_for_the_same_request(self):
        counter = self.root / "count"
        fan = self.fake_script(
            "fan_count",
            "from pathlib import Path\np = Path(%r)\np.write_text((p.read_text() if p.exists() else '') + 'x')\n"
            "print('{\"ok\": true}')\n" % str(counter))
        with mock.patch.object(MOD, "fan_command", lambda: fan):
            first = self.main(["--items", "fan", "--request-id", "rid"])[0]
            second = self.main(["--items", "fan", "--request-id", "rid"])[0]
            other = self.main(["--items", "fan", "--request-id", "other"])[0]
        self.assertEqual((first, second, other), (0, 0, 0))
        self.assertEqual(counter.read_text(), "xx")
        self.assertEqual(self.rows()["fan"]["status"], "PASS")


class Bluetooth(QueueTest):
    def test_fixed_scan_command_is_bounded_to_ten_seconds_and_never_pairs(self):
        fake = self.root / "bluetoothctl"
        fake.write_text("#!/bin/sh\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_BLUETOOTHCTL": str(fake)}):
            cmd = MOD.bluetooth_scan_command()
        self.assertEqual(cmd, [str(fake), "--timeout", "10", "scan", "on"])
        self.assertNotIn("pair", " ".join(cmd).lower())

    def test_adapter_present_then_bounded_scan_passes(self):
        (self.bluetooth / "hci0").mkdir()
        one, two = ":".join(["0A"] * 6), ":".join(["0B"] * 6)  # no MAC-shaped literal in the source
        scan = self.fake_script("bt_ok", "print('[\\x1b[0;92mNEW\\x1b[0m] Device %s name')\n"
                                          "print('[NEW] Device %s other')\n"
                                          "print('[CHG] Device %s RSSI: -60')\n" % (one, two, two))
        with mock.patch.object(MOD, "bluetooth_scan_command", lambda: scan):
            rc, _, _ = self.main(["--items", "bluetooth", "--request-id", "rid"])
        self.assertEqual(rc, 0)
        row = self.rows()["bluetooth"]
        self.assertEqual(row["status"], "PASS")
        self.assertIn("2 device(s)", row["reason"])

    def test_a_missing_adapter_fails_and_a_missing_tool_is_skipped(self):
        never = mock.Mock(side_effect=AssertionError("scan must not run without an adapter"))
        with mock.patch.object(MOD, "bluetooth_scan_command", never):
            rc, _, _ = self.main(["--items", "bluetooth", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.rows()["bluetooth"]["status"], "FAIL")
        never.assert_not_called()
        (self.bluetooth / "hci0").mkdir()
        with mock.patch.object(MOD, "bluetooth_scan_command", lambda: None):
            rc, _, _ = self.main(["--items", "bluetooth", "--request-id", "rid2"])
        self.assertEqual(rc, 0)
        self.assertEqual(self.rows()["bluetooth"]["status"], "SKIP")

    def test_a_failed_scan_is_a_failure(self):
        (self.bluetooth / "hci0").mkdir()
        scan = self.fake_script("bt_fail", "import sys\nprint('no controller')\nsys.exit(1)\n")
        with mock.patch.object(MOD, "bluetooth_scan_command", lambda: scan):
            rc, _, _ = self.main(["--items", "bluetooth", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.rows()["bluetooth"]["status"], "FAIL")


class Audio(QueueTest):
    def test_fixed_amixer_command_is_read_only(self):
        fake = self.root / "amixer"
        fake.write_text("#!/bin/sh\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_AMIXER": str(fake)}):
            cmd = MOD.audio_controls_command("3")
        self.assertEqual(cmd, [str(fake), "-c", "3", "controls"])
        self.assertFalse(any(word in cmd for word in ("set", "sset", "cset")))

    def test_sound_card_and_controls_pass_read_only(self):
        seen = []
        good = self.good_audio()
        with mock.patch.object(MOD, "audio_controls_command", lambda card: seen.append(card) or good):
            rc, _, _ = self.main(["--items", "audio", "--request-id", "rid"])
        self.assertEqual(rc, 0)
        self.assertEqual(seen, ["0"])
        row = self.rows()["audio"]
        self.assertEqual(row["status"], "PASS")
        self.assertIn("2 control(s)", row["reason"])

    def test_missing_card_empty_controls_and_missing_amixer(self):
        never = mock.Mock(side_effect=AssertionError("amixer must not run without a card"))
        with mock.patch.object(MOD, "audio_controls_command", never):
            rc, _, _ = self.main(["--items", "audio", "--request-id", "r1"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.rows()["audio"]["status"], "FAIL")
        never.assert_not_called()
        self.asound.write_text(" 0 [x1e80100       ]: simple-card - X1E80100\n", encoding="utf-8")
        empty = self.fake_script("amixer_empty", "pass\n")
        with mock.patch.object(MOD, "audio_controls_command", lambda card: empty):
            rc, _, _ = self.main(["--items", "audio", "--request-id", "r2"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.rows()["audio"]["status"], "FAIL")
        with mock.patch.object(MOD, "audio_controls_command", lambda card: None):
            rc, _, _ = self.main(["--items", "audio", "--request-id", "r3"])
        self.assertEqual(rc, 0)
        self.assertEqual(self.rows()["audio"]["status"], "SKIP")


class Status(QueueTest):
    def test_status_after_a_run_shows_the_saved_items(self):
        script = self.fake_script("fan_ok", "print('{\"ok\": true, \"rpm\": 1000}')\n")
        with mock.patch.object(MOD, "fan_command", lambda: script):
            self.main(["--items", "fan", "--request-id", "rid-9"])
        rc, out, _ = self.main(["--status"])
        self.assertEqual(rc, 0)
        self.assertIn("rid-9", out)
        self.assertIn("fan: PASS", out)


class Wiring(unittest.TestCase):
    def test_the_new_tool_is_registered_like_its_neighbours(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n# SPDX-License-Identifier: GPL-2.0-or-later\n"))
        build = (ROOT / "builder/public-image/build-root.sh").read_text(encoding="utf-8")
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        modes = next(line for line in build.splitlines() if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/bin/fz-test-queue ", install)
        self.assertIn("usr/local/bin/fz-test-queue|", modes)
        self.assertIn("have fz-test-queue ", (OVERLAY / "usr/local/bin/fz-help").read_text(encoding="utf-8"))
        self.assertIn("fz-test-queue", (ROOT / "docs/DIAGNOSTICS-0.4.md").read_text(encoding="utf-8"))
        self.assertIn("fz-test-queue", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
