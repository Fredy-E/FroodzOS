#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-test-queue: fixed extra tests, timeouts, saved state and no double runs (fake tools only)."""
import importlib.machinery
import importlib.util
import io
import json
import math
import os
import random
import re
import struct
import sys
import tempfile
import time
import unittest
import wave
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
                     "FZ_TEST_QUEUE_BLUETOOTH", "FZ_TEST_QUEUE_ASOUND",
                     "FZ_TEST_QUEUE_PW_PLAY", "FZ_TEST_QUEUE_PW_RECORD", "FZ_TEST_QUEUE_WPCTL",
                     "FZ_FAKE_AUDIO_DIR", "FZ_FAKE_PLAYER_MODE", "FZ_FAKE_WPCTL_STATE",
                     "FZ_TEST_QUEUE_OPEN_TOOL", "FZ_TEST_QUEUE_IP", "FZ_TEST_QUEUE_NFT",
                     "FZ_TEST_QUEUE_PING", "FZ_TEST_QUEUE_MODPROBE", "FZ_TEST_QUEUE_NMCLI",
                     "FZ_TEST_QUEUE_PYTHON", "FZ_TEST_QUEUE_MKFS", "FZ_TEST_QUEUE_LOSETUP",
                     "FZ_TEST_QUEUE_FZ_PERSIST"):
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


def write_mono_wav(path, samples, rate=48000):
    frames = b"".join(struct.pack("<h", int(round(max(-1.0, min(1.0, value)) * 32767)))
                      for value in samples)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(frames)


class ToneDetection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-tone-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def tone(self, freq, channel=0, seconds=0.5, rate=8000, amplitude=None):
        path = self.root / "tone.wav"
        MOD.generate_tone_wav(str(path), freq, channel, seconds=seconds, rate=rate, amplitude=amplitude)
        return MOD.read_wav_mono(str(path))[0]

    def test_tone_present_is_heard_and_clearly_above_background_and_neighbour(self):
        rate = 8000
        background = [0.0] * 4000
        side = self.tone(1000, 0, rate=rate)
        metrics = MOD.tone_metrics(background, side, 1000, rate)
        self.assertTrue(metrics["heard"])
        self.assertGreater(metrics["tone_db"], -75.0)
        self.assertGreater(metrics["contrast_db"], 20.0)
        self.assertGreater(metrics["tone_db"] - metrics["bg_db"], 20.0)
        self.assertGreater(metrics["tone_db"] - metrics["neighbour_db"], 20.0)

    def test_tone_absent_is_not_heard(self):
        rate = 8000
        background = [0.0] * 4000
        side = [0.0] * 4000
        self.assertFalse(MOD.tone_metrics(background, side, 1000, rate)["heard"])

    def test_tone_buried_in_noise_is_not_heard(self):
        rate = 8000
        count = 4000
        rng = random.Random(7)
        side = [rng.uniform(-0.25, 0.25) + 0.001 * math.sin(2.0 * math.pi * 1000 * i / rate)
                for i in range(count)]
        metrics = MOD.tone_metrics([0.0] * count, side, 1000, rate)
        self.assertFalse(metrics["heard"])

    def test_wrong_frequency_is_not_heard_at_the_other_side_frequency(self):
        rate = 8000
        background = [0.0] * 4000
        side = self.tone(1500, 1, rate=rate)
        self.assertFalse(MOD.tone_metrics(background, side, 1000, rate)["heard"])
        self.assertTrue(MOD.tone_metrics(background, side, 1500, rate)["heard"])

    def test_digital_silence_is_not_heard(self):
        rate = 8000
        metrics = MOD.tone_metrics([0.0] * 4000, [0.0] * 4000, 1000, rate)
        self.assertFalse(metrics["heard"])
        self.assertLessEqual(metrics["tone_db"], MOD.SOUND_DB_FLOOR)
        self.assertEqual(metrics["contrast_db"], 0.0)

    def test_digital_amplitude_is_bounded_and_faded(self):
        rate = 8000
        path = self.root / "faded.wav"
        MOD.generate_tone_wav(str(path), 1000, 0, seconds=0.2, rate=rate, amplitude=0.5)
        with wave.open(str(path), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (2, 2, rate))
            raw = wav.readframes(wav.getnframes())
        values = struct.unpack("<%dh" % (len(raw) // 2), raw)
        left = values[0::2]
        right = values[1::2]
        self.assertEqual(set(right), {0})
        self.assertLessEqual(max(abs(value) for value in left), int(0.25 * 32768))
        self.assertEqual(left[0], 0)
        self.assertEqual(left[-1], 0)
        self.assertLess(abs(left[0]), abs(max(left, key=abs)))


class SoundCommands(unittest.TestCase):
    def test_fixed_argument_lists_use_the_session_and_never_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            play, record, wpctl = root / "pw-play", root / "pw-record", root / "wpctl"
            for path in (play, record, wpctl):
                path.write_text("#!/bin/sh\n", encoding="utf-8")
            session = {"prefix": ["runuser", "-u", "live", "--", "env", "XDG_RUNTIME_DIR=/run/user/1000"]}
            env = {"FZ_TEST_QUEUE_PW_PLAY": str(play), "FZ_TEST_QUEUE_PW_RECORD": str(record),
                   "FZ_TEST_QUEUE_WPCTL": str(wpctl)}
            with mock.patch.dict(os.environ, env):
                self.assertEqual(MOD.player_command(session, "/tmp/tone.wav"),
                                 session["prefix"] + [str(play), "/tmp/tone.wav"])
                self.assertEqual(MOD.recorder_command(session, "/tmp/rec.wav"),
                                 session["prefix"] + [str(record), "--rate=48000", "--channels=1",
                                                      "--format=s16", "/tmp/rec.wav"])
                self.assertEqual(MOD.wpctl_command(session, ["get-volume", "@DEFAULT_AUDIO_SINK@"]),
                                 session["prefix"] + [str(wpctl), "get-volume", "@DEFAULT_AUDIO_SINK@"])
            with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_PW_PLAY": str(root / "missing"),
                                              "FZ_TEST_QUEUE_PW_RECORD": str(root / "missing"),
                                              "FZ_TEST_QUEUE_WPCTL": str(root / "missing")}):
                self.assertIsNone(MOD.player_command(session, "/tmp/tone.wav"))
                self.assertIsNone(MOD.recorder_command(session, "/tmp/rec.wav"))
                self.assertIsNone(MOD.wpctl_command(session, ["get-volume", "@DEFAULT_AUDIO_SINK@"]))

    def test_speakers_limit_is_at_most_60_s_and_wiring_names_it_everywhere(self):
        self.assertLessEqual(MOD.ITEM_TABLE["speakers"]["timeout"], 60.0)
        self.assertGreater(MOD.ITEM_TABLE["speakers"]["timeout"], 0)
        autorun = (BIN / "fz-04-autorun").read_text(encoding="utf-8")
        all_tool = (BIN / "fz-04-all").read_text(encoding="utf-8")
        help_text = (BIN / "fz-help").read_text(encoding="utf-8")
        docs = (ROOT / "docs/DIAGNOSTICS-0.4.md").read_text(encoding="utf-8")
        self.assertIn('KNOWN_EXTRA = ("fan", "fantest", "bluetooth", "audio", "speakers", "firewall", '
                      '"keepguard", "openfiles")', autorun)
        self.assertIn('EXTRA_TEST_IDS = ("fan", "fantest", "bluetooth", "audio", "speakers", "firewall", '
                      '"keepguard", "openfiles")', all_tool)
        self.assertIn('"speakers": "Left and right speakers', all_tool)
        self.assertIn('"fantest": "Bounded fan test', all_tool)
        self.assertIn('"fantest": 40.0', all_tool)
        self.assertIn('"firewall": 40.0', all_tool)
        self.assertIn('"keepguard": 40.0', all_tool)
        self.assertIn('"openfiles": 240.0', all_tool)
        self.assertIn("fantest", help_text)
        self.assertIn("speakers", help_text)
        self.assertIn("firewall", help_text)
        self.assertIn("keepguard", help_text)
        self.assertIn("openfiles", help_text)
        self.assertIn("swapped left/right cannot be detected", docs)
        self.assertIn("never saved and never logged", docs)
        for word in ("firewall", "keepguard", "openfiles", "at most 12", "240 s"):
            self.assertIn(word, docs)
        self.assertEqual(MOD.ITEM_TABLE["firewall"]["timeout"], 40.0)
        self.assertEqual(MOD.ITEM_TABLE["keepguard"]["timeout"], 40.0)
        self.assertEqual(MOD.ITEM_TABLE["openfiles"]["timeout"], 240.0)
        self.assertIn("MAX_EXTRA = 12", autorun)
        self.assertIn("MAX_EXTRA_TESTS = 12", all_tool)
        loader = importlib.machinery.SourceFileLoader("fz_04_all_speakers_check", str(BIN / "fz-04-all"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        all_mod = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = all_mod
        self.addCleanup(sys.modules.pop, loader.name, None)
        loader.exec_module(all_mod)
        limits = {item: info["timeout"] for item, info in MOD.ITEM_TABLE.items()}
        self.assertEqual(all_mod.EXTRA_TEST_LIMITS, limits)
        self.assertGreater(all_mod.extra_queue_timeout(list(MOD.ITEM_TABLE)), sum(limits.values()))
        for item in MOD.ITEM_TABLE:
            self.assertGreater(all_mod.extra_queue_timeout([item]), MOD.ITEM_TABLE[item]["timeout"])


class Listing(QueueTest):
    def test_list_shows_the_known_ids(self):
        rc, out, _ = self.main(["--list"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.split(), ["fan", "fantest", "bluetooth", "audio", "speakers",
                                       "firewall", "keepguard", "openfiles"])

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


class Speakers(QueueTest):
    def setUp(self):
        super().setUp()
        self.shm = self.root / "shm"
        self.shm.mkdir()
        self.fixtures = self.root / "fixtures"
        self.fixtures.mkdir()
        self.wpctl_state = self.root / "wpctl-state.json"
        self.recorder = self.root / "fake_recorder.py"
        self.recorder.write_text(
            "import os, shutil, sys, time\n"
            "src = os.path.join(os.environ['FZ_FAKE_AUDIO_DIR'], os.path.basename(sys.argv[-1]))\n"
            "if not os.path.isfile(src):\n"
            "    sys.exit(4)\n"
            "shutil.copyfile(src, sys.argv[-1])\n"
            "time.sleep(30)\n", encoding="utf-8")
        self.player = self.root / "fake_player.py"
        self.player.write_text(
            "import os, sys, time\n"
            "mode = os.environ.get('FZ_FAKE_PLAYER_MODE', 'ok')\n"
            "if mode == 'hang':\n"
            "    time.sleep(30)\n"
            "elif mode == 'fail':\n"
            "    sys.exit(3)\n", encoding="utf-8")
        self.wpctl = self.root / "fake_wpctl.py"
        self.wpctl.write_text(
            "import json, os, sys\n"
            "path = os.environ['FZ_FAKE_WPCTL_STATE']\n"
            "state = json.loads(open(path, encoding='utf-8').read())\n"
            "args = sys.argv[1:]\n"
            "state.setdefault('calls', []).append(args)\n"
            "if args[:1] == ['get-volume']:\n"
            "    print('Volume: %s%s' % (state['volume'], ' [MUTED]' if state.get('muted') else ''))\n"
            "elif args[:1] == ['set-volume']:\n"
            "    state['volume'] = args[2]\n"
            "elif args[:1] == ['set-mute']:\n"
            "    state['muted'] = args[2] == '1'\n"
            "open(path, 'w', encoding='utf-8').write(json.dumps(state))\n", encoding="utf-8")
        self.set_volume("0.650000", False)
        env = {"FZ_TEST_QUEUE_PW_PLAY": str(self.player), "FZ_TEST_QUEUE_PW_RECORD": str(self.recorder),
               "FZ_TEST_QUEUE_WPCTL": str(self.wpctl), "FZ_FAKE_AUDIO_DIR": str(self.fixtures),
               "FZ_FAKE_WPCTL_STATE": str(self.wpctl_state)}
        env_patch = mock.patch.dict(os.environ, env)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.session = {"user": "live", "uid": None, "gid": None, "prefix": []}
        for patcher in (
            mock.patch.object(MOD, "SOUND_TMP_ROOT", str(self.shm)),
            mock.patch.object(MOD, "SOUND_SILENCE_S", 0.2),
            mock.patch.object(MOD, "SOUND_TONE_S", 0.25),
            mock.patch.object(MOD, "SOUND_START_DELAY_S", 0.2),
            mock.patch.object(MOD, "SOUND_TAIL_S", 0.0),
            mock.patch.object(MOD, "sound_session", lambda: (self.session, "")),
            mock.patch.object(MOD, "recorder_command",
                              lambda session, path: [sys.executable, str(self.recorder), path]),
            mock.patch.object(MOD, "player_command",
                              lambda session, path: [sys.executable, str(self.player), path]),
            mock.patch.object(MOD, "wpctl_command",
                              lambda session, args: [sys.executable, str(self.wpctl)] + list(args)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def set_volume(self, volume, muted):
        self.wpctl_state.write_text(json.dumps({"volume": volume, "muted": muted, "calls": []}), encoding="utf-8")

    def volume_state(self):
        return json.loads(self.wpctl_state.read_text(encoding="utf-8"))

    def zero_fixture(self, name, seconds=0.25, rate=48000):
        write_mono_wav(self.fixtures / name, [0.0] * int(seconds * rate), rate)

    def tone_fixture(self, name, freq, channel, seconds=0.25, rate=48000, amplitude=None):
        MOD.generate_tone_wav(str(self.fixtures / name), freq, channel, seconds=seconds, rate=rate,
                              amplitude=amplitude)

    def standard_fixtures(self, left=True, right=True):
        self.zero_fixture("background.wav")
        if left:
            self.tone_fixture("left.wav", 1000.0, 0)
        else:
            self.zero_fixture("left.wav")
        if right:
            self.tone_fixture("right.wav", 1500.0, 1)
        else:
            self.zero_fixture("right.wav")

    def test_both_tones_pass_and_the_recording_folder_is_removed(self):
        self.standard_fixtures()
        rc, out, _ = self.main(["--items", "speakers", "--request-id", "rid"])
        self.assertEqual(rc, 0, out)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "PASS")
        self.assertIn("both speakers heard", row["reason"])
        self.assertRegex(row["reason"], r"left -?\d+\.\d dBFS")
        self.assertRegex(row["reason"], r"right -?\d+\.\d dBFS")
        self.assertEqual(list(self.shm.iterdir()), [])
        self.assertEqual(list(self.persist.rglob("*.wav")), [])
        state = self.volume_state()
        self.assertEqual((state["volume"], state["muted"]), ("0.650000", False))
        set_calls = [call for call in state["calls"] if call[:2] == ["set-volume", "@DEFAULT_AUDIO_SINK@"]]
        self.assertEqual([call[2] for call in set_calls], ["0.40", "0.650000"])

    def test_left_found_but_right_missing_fails_and_names_right(self):
        self.standard_fixtures(right=False)
        rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("right not heard", row["reason"])
        self.assertRegex(row["reason"], r"left -?\d+\.\d dBFS")
        self.assertRegex(row["reason"], r"right -?\d+\.\d dBFS")
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_digital_silence_fails_microphone_recorded_nothing(self):
        self.zero_fixture("background.wav")
        self.zero_fixture("left.wav")
        self.zero_fixture("right.wav")
        rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("microphone recorded nothing", row["reason"])
        self.assertRegex(row["reason"], r"left -?\d+\.\d dBFS")
        self.assertRegex(row["reason"], r"right -?\d+\.\d dBFS")
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_a_missing_recording_fails_microphone_recorded_nothing(self):
        self.standard_fixtures()
        (self.fixtures / "background.wav").unlink()
        rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("microphone recorded nothing", row["reason"])
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_missing_tools_or_no_user_session_skip_with_the_reason(self):
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_PW_PLAY": str(self.root / "missing")}):
            rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid-tool"])
        self.assertEqual(rc, 0)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "SKIP")
        self.assertIn("pw-play is not installed", row["reason"])
        self.assertEqual(list(self.shm.iterdir()), [])
        with mock.patch.object(MOD, "sound_session", lambda: ({}, "no desktop user session for the speakers test")):
            rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid-session"])
        self.assertEqual(rc, 0)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "SKIP")
        self.assertIn("no desktop user session", row["reason"])
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_volume_is_put_back_after_failure(self):
        self.standard_fixtures()
        self.set_volume("0.650000", True)
        with mock.patch.dict(os.environ, {"FZ_FAKE_PLAYER_MODE": "fail"}):
            rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid-fail"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.rows()["speakers"]["status"], "FAIL")
        state = self.volume_state()
        self.assertEqual((state["volume"], state["muted"]), ("0.650000", True))
        set_calls = [call for call in state["calls"] if call[:2] == ["set-volume", "@DEFAULT_AUDIO_SINK@"]]
        self.assertEqual([call[2] for call in set_calls], ["0.40", "0.650000"])
        self.assertIn(["set-mute", "@DEFAULT_AUDIO_SINK@", "0"], state["calls"])
        self.assertIn(["set-mute", "@DEFAULT_AUDIO_SINK@", "1"], state["calls"])
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_volume_is_put_back_after_timeout(self):
        self.standard_fixtures()
        self.set_volume("0.350000", False)
        old = MOD.ITEM_TABLE["speakers"]
        with mock.patch.dict(os.environ, {"FZ_FAKE_PLAYER_MODE": "hang"}), \
                mock.patch.dict(MOD.ITEM_TABLE, {"speakers": dict(old, timeout=0.25)}):
            started = time.monotonic()
            rc, _, _ = self.main(["--items", "speakers", "--request-id", "rid-timeout"])
            elapsed = time.monotonic() - started
        self.assertEqual(rc, 1)
        row = self.rows()["speakers"]
        self.assertEqual(row["status"], "TIMEOUT")
        self.assertIn("timed out", row["reason"])
        self.assertLess(elapsed, 8.0)
        state = self.volume_state()
        self.assertEqual((state["volume"], state["muted"]), ("0.350000", False))
        set_calls = [call for call in state["calls"] if call[:2] == ["set-volume", "@DEFAULT_AUDIO_SINK@"]]
        self.assertEqual([call[2] for call in set_calls], ["0.40", "0.350000"])
        self.assertEqual(list(self.shm.iterdir()), [])

    def test_help_says_the_recording_is_deleted_and_swapped_sides_cannot_be_detected(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                MOD.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        text = out.getvalue()
        self.assertIn("never saved and never logged", text)
        self.assertIn("swapped left/right cannot be detected", text)


class Fantest(QueueTest):
    def setUp(self):
        super().setUp()
        self.result = self.root / "fan-result.json"
        patcher = mock.patch.object(MOD, "fan_result_path", lambda: str(self.result))
        patcher.start()
        self.addCleanup(patcher.stop)
        self._scripts = 0

    def payload(self, **overrides):
        data = {"pass": True, "give_back_ok": True, "initial_rpm": 1758,
                "samples": [{"second": 0, "rpm": 1758, "temp_c": 35.0},
                            {"second": 1, "rpm": 2800, "temp_c": 45.0}],
                "reasons": ["completed 20 s at PWM 128"]}
        if "pass_" in overrides:
            data["pass"] = overrides.pop("pass_")
        data.update(overrides)
        return data

    def result_script(self, payload, stdout="PASS: completed", rc=0, write=True):
        self._scripts += 1
        path = self.root / ("fan_test_%d.py" % self._scripts)
        lines = ["import json, sys", "from pathlib import Path"]
        if write:
            lines.append("Path(%r).write_text(json.dumps(%r), encoding='utf-8')"
                         % (str(self.result), payload))
        lines.extend(["print(%r)" % stdout, "sys.exit(%d)" % rc])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return [sys.executable, str(path)]

    def release_script(self):
        self._scripts += 1
        path = self.root / ("fan_release_%d.py" % self._scripts)
        counter = self.root / "release-count"
        path.write_text(
            "from pathlib import Path\n"
            "p = Path(%r)\n"
            "p.write_text((p.read_text() if p.exists() else '') + 'x', encoding='utf-8')\n"
            "print('returned fan control to firmware')\n" % str(counter),
            encoding="utf-8")
        return [sys.executable, str(path)], counter

    def test_fan_test_command_and_release_command_are_fixed(self):
        fake = self.root / "fz-fan"
        fake.write_text("#!/bin/sh\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_FAN_TOOL": str(fake)}):
            self.assertEqual(MOD.fan_test_command(),
                             [str(fake), "test", "--yes", "--pwm", "128", "--seconds", "20"])
            self.assertEqual(MOD.fan_release_command(), [str(fake), "release"])

    def test_fantest_passes_only_with_tool_pass_and_json_give_back(self):
        script = self.result_script(self.payload())
        with mock.patch.object(MOD, "fan_test_command", lambda: script):
            rc, out, _ = self.main(["--items", "fantest", "--request-id", "rid"])
        self.assertEqual(rc, 0, out)
        row = self.rows()["fantest"]
        self.assertEqual(row["status"], "PASS")
        for part in ("1758", "2800", "45.0"):
            self.assertIn(part, row["reason"])
        self.assertIn("returned to firmware", row["reason"])

    def test_fantest_fails_when_give_back_is_not_confirmed_even_if_tool_says_pass(self):
        for kwargs, fragment in (
                (dict(payload=self.payload(give_back_ok=False), rc=0, stdout="PASS: ok"),
                 "give_back_ok"),
                (dict(payload=self.payload(pass_=False), rc=1, stdout="FAIL: stopped"),
                 "result JSON pass"),
                (dict(payload=self.payload(), rc=1, stdout="PASS: ok"), "tool exit 1"),
                (dict(payload=self.payload(), rc=0, stdout="FAIL: odd"), "did not print PASS"),
        ):
            with self.subTest(fragment=fragment):
                script = self.result_script(**kwargs)
                with mock.patch.object(MOD, "fan_test_command", lambda script=script: script):
                    rc, _, _ = self.main(["--items", "fantest", "--request-id", "rid-" + str(self._scripts)])
                self.assertEqual(rc, 1)
                row = self.rows()["fantest"]
                self.assertEqual(row["status"], "FAIL")
                self.assertIn(fragment, row["reason"])
                self.assertIn("1758", row["reason"])
                self.assertIn("2800", row["reason"])
                self.assertIn("45.0", row["reason"])

    def test_fantest_fails_without_readable_result_json(self):
        script = self.result_script(self.payload(), stdout="FAIL: refused", rc=1, write=False)
        with mock.patch.object(MOD, "fan_test_command", lambda: script):
            rc, _, _ = self.main(["--items", "fantest", "--request-id", "rid"])
        self.assertEqual(rc, 1)
        row = self.rows()["fantest"]
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("no readable result JSON", row["reason"])

    def test_timeout_runs_fz_fan_release_once_and_says_so(self):
        self._scripts += 1
        sleeper = self.root / ("fan_sleep_%d.py" % self._scripts)
        sleeper.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
        release, counter = self.release_script()
        old = MOD.ITEM_TABLE["fantest"]
        with mock.patch.object(MOD, "fan_test_command", lambda: [sys.executable, str(sleeper)]), \
                mock.patch.object(MOD, "fan_release_command", lambda: release), \
                mock.patch.dict(MOD.ITEM_TABLE, {"fantest": dict(old, timeout=0.4)}):
            started = time.monotonic()
            rc, _, _ = self.main(["--items", "fantest", "--request-id", "rid-timeout"])
            elapsed = time.monotonic() - started
        self.assertEqual(rc, 1)
        self.assertLess(elapsed, 8.0)
        row = self.rows()["fantest"]
        self.assertEqual(row["status"], "TIMEOUT")
        self.assertIn("timed out", row["reason"])
        self.assertIn("ran fz-fan release (ok)", row["reason"])
        self.assertEqual(counter.read_text(encoding="utf-8"), "x")

    @unittest.skipIf(sys.platform == "win32", "SIGTERM and process groups are POSIX only")
    def test_timeout_sends_sigterm_first_and_waits_for_give_back(self):
        self._scripts += 1
        marker = self.root / "got-sigterm"
        script = self.root / ("fan_term_%d.py" % self._scripts)
        script.write_text(
            "import json, signal, sys, time\n"
            "from pathlib import Path\n"
            "def on_signal(signum, frame):\n"
            "    Path(%r).write_text('sigterm', encoding='utf-8')\n"
            "    Path(%r).write_text(json.dumps(%r), encoding='utf-8')\n"
            "    sys.exit(1)\n"
            "signal.signal(signal.SIGTERM, on_signal)\n"
            "print('started', flush=True)\n"
            "time.sleep(30)\n"
            % (str(marker), str(self.result), self.payload()), encoding="utf-8")
        release, counter = self.release_script()
        old = MOD.ITEM_TABLE["fantest"]
        with mock.patch.object(MOD, "fan_test_command", lambda: [sys.executable, str(script)]), \
                mock.patch.object(MOD, "fan_release_command", lambda: release), \
                mock.patch.object(MOD, "FAN_TEST_GRACE_S", 2.0), \
                mock.patch.dict(MOD.ITEM_TABLE, {"fantest": dict(old, timeout=0.5)}):
            rc, _, _ = self.main(["--items", "fantest", "--request-id", "rid-sig"])
        self.assertEqual(rc, 1)
        self.assertEqual(marker.read_text(encoding="utf-8"), "sigterm")
        row = self.rows()["fantest"]
        self.assertEqual(row["status"], "TIMEOUT")
        self.assertIn("sent SIGTERM", row["reason"])
        self.assertIn("ran fz-fan release (ok)", row["reason"])
        self.assertIn("1758", row["reason"])
        self.assertEqual(counter.read_text(encoding="utf-8"), "x")

    @unittest.skipIf(sys.platform == "win32", "SIGTERM and process groups are POSIX only")
    def test_timeout_kills_a_tool_that_ignores_sigterm_after_the_grace_period(self):
        self._scripts += 1
        script = self.root / ("fan_ignore_%d.py" % self._scripts)
        script.write_text("import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                          "time.sleep(30)\n", encoding="utf-8")
        release, counter = self.release_script()
        old = MOD.ITEM_TABLE["fantest"]
        with mock.patch.object(MOD, "fan_test_command", lambda: [sys.executable, str(script)]), \
                mock.patch.object(MOD, "fan_release_command", lambda: release), \
                mock.patch.object(MOD, "FAN_TEST_GRACE_S", 0.3), \
                mock.patch.dict(MOD.ITEM_TABLE, {"fantest": dict(old, timeout=0.3)}):
            rc, _, _ = self.main(["--items", "fantest", "--request-id", "rid-kill"])
        self.assertEqual(rc, 1)
        row = self.rows()["fantest"]
        self.assertEqual(row["status"], "TIMEOUT")
        self.assertIn("killed after grace", row["reason"])
        self.assertIn("ran fz-fan release (ok)", row["reason"])
        self.assertEqual(counter.read_text(encoding="utf-8"), "x")


class _FakeListener:
    def __init__(self, port):
        self.port = port
        self.closed = False

    def close(self):
        self.closed = True


class _FakeProc:
    def __init__(self, argv):
        self.argv = list(argv)
        self.stdout = None
        self.stopped = False

    def poll(self):
        return 0


class Firewall(QueueTest):
    def setUp(self):
        super().setUp()
        self.tool_path = {}
        for name in ("ip", "nft", "ping", "modprobe", "nmcli", "python3"):
            path = self.root / name
            path.write_text("#!/bin/sh\n", encoding="utf-8")
            self.tool_path[name] = str(path)
        env = {"FZ_TEST_QUEUE_IP": self.tool_path["ip"], "FZ_TEST_QUEUE_NFT": self.tool_path["nft"],
               "FZ_TEST_QUEUE_PING": self.tool_path["ping"], "FZ_TEST_QUEUE_MODPROBE": self.tool_path["modprobe"],
               "FZ_TEST_QUEUE_NMCLI": self.tool_path["nmcli"], "FZ_TEST_QUEUE_PYTHON": self.tool_path["python3"]}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.count = 0

    def run_case(self, mode="pass"):
        self.count += 1
        calls, listeners, listener_calls, procs, stopped, host_connects = [], [], [], [], [], []
        counter = [5]
        addr_v4 = ("2: lo: <LOOPBACK,UP> inet 127.0.0.1/8 scope host lo\n"
                   "3: fake0: <BROADCAST,UP> inet 192.0.2.20/24 brd 192.0.2.255 scope global fake0\n")
        route_v4 = "default via 192.0.2.1 dev fake0\n192.0.2.0/24 dev fake0 proto kernel scope link src 192.0.2.20\n"
        addr_v6 = "3: fake0: <BROADCAST,UP> inet6 fe80::1/64 scope link\n"
        route_v6 = "fe80::/64 dev fake0 proto kernel metric 256\n"
        if mode == "collision":
            addr_v4 += "4: other: <BROADCAST,UP> inet %s.1/30 scope global other\n" % MOD.FIREWALL_V4_BASES[0]
            route_v4 += "{0}.0/30 dev other proto kernel scope link src {0}.1\n".format(MOD.FIREWALL_V4_BASES[0])
            addr_v6 += "4: other: <BROADCAST,UP> inet6 fd5c:66f2:71a0::1/64 scope global\n"
            route_v6 += "fd5c:66f2:71a0::/64 dev other proto kernel metric 256\n"

        def fake_run(argv, timeout):
            argv = list(argv)
            calls.append(argv)
            name = os.path.basename(argv[0])
            if name == "modprobe":
                return 0, "", False
            if name == "nmcli":
                return 0, "", False
            if name == "nft":
                if argv[1:] != ["list", "table", "inet", "froodzos"]:
                    return 1, "unexpected nft command", False
                if mode == "counter_flat":
                    value = 5
                else:
                    value = counter[0]
                return 0, ("table inet froodzos {\nchain input {\n"
                           "type filter hook input priority filter; policy drop;\n"
                           "counter packets %d bytes %d drop\n}\n}" % (value, value * 60)), False
            if name != "ip":
                return 1, "unexpected command " + name, False
            if argv[1:4] == ["netns", "exec", MOD.FIREWALL_NS]:
                inner = argv[4]
                if inner == self.tool_path["python3"]:
                    if mode == "got_through":
                        return 0, "connected\n", False
                    if mode == "connect_helper_bad":
                        return 2, "helper broke", False
                    counter[0] += 3
                    return 1, "not connected: timed out\n", False
                if inner == self.tool_path["ping"]:
                    if mode == "ping_broken":
                        return 1, "1 packets transmitted, 0 received", False
                    if mode == "ping_timeout":
                        return 124, "timed out", True
                    return 0, "1 packets transmitted, 1 received", False
            if argv[1:] == ["netns", "add", MOD.FIREWALL_NS]:
                if mode == "ns_unavailable":
                    return 1, "Operation not supported", False
                return 0, "", False
            if argv[1:3] == ["link", "add"]:
                if mode == "veth_unavailable":
                    return 1, "Operation not supported", False
                return 0, "", False
            if argv[1:3] == ["addr", "add"] or (argv[1:4] == ["-n", MOD.FIREWALL_NS, "addr"]):
                if mode == "setup_timeout":
                    return 124, "timed out", True
                if mode == "ipv6_fail" and any("fd5c:" in item for item in argv):
                    return 1, "IPv6 disabled", False
                return 0, "", False
            if argv[1:4] == ["-o", "addr", "show"]:
                return 0, addr_v4, False
            if argv[1:3] == ["route", "show"]:
                return 0, route_v4, False
            if argv[1:4] == ["-o", "-6", "addr"]:
                return 0, addr_v6, False
            if argv[1:3] == ["-6", "route"]:
                return 0, route_v6, False
            return 0, "", False

        def fake_open_listener(address, family):
            listener_calls.append((address, family))
            listener = _FakeListener(50001)
            listeners.append(listener)
            return listener

        def fake_host_connect(address, port, family, timeout):
            host_connects.append((address, port, family, timeout))
            if mode == "hostout_broken":
                return False, "connection refused"
            return True, ""

        def fake_start_proc(argv):
            proc = _FakeProc(argv)
            procs.append(proc)
            return proc

        def fake_stop_proc(proc):
            stopped.append(proc)
            proc.stopped = True

        with mock.patch.object(MOD, "run_command", fake_run), \
                mock.patch.object(MOD, "firewall_open_host_listener", fake_open_listener), \
                mock.patch.object(MOD, "firewall_host_connect", fake_host_connect), \
                mock.patch.object(MOD, "firewall_start_listener_proc", fake_start_proc), \
                mock.patch.object(MOD, "firewall_stop_proc", fake_stop_proc):
            rc, out, _ = self.main(["--items", "firewall", "--request-id", "fw-%d" % self.count])
        return rc, self.rows()["firewall"], {
            "calls": calls, "listeners": listeners, "listener_calls": listener_calls,
            "procs": procs, "stopped": stopped, "host_connects": host_connects,
        }

    def test_pass_uses_real_addresses_and_exact_commands_and_cleans_up(self):
        rc, row, info = self.run_case("collision")
        self.assertEqual(rc, 0, row)
        self.assertEqual(row["status"], "PASS")
        calls = info["calls"]
        ip, nft, ping = self.tool_path["ip"], self.tool_path["nft"], self.tool_path["ping"]
        python, modprobe, nmcli = self.tool_path["python3"], self.tool_path["modprobe"], self.tool_path["nmcli"]
        ns, host, peer = MOD.FIREWALL_NS, MOD.FIREWALL_HOST_VETH, MOD.FIREWALL_NS_VETH
        host4, ns4 = (MOD.FIREWALL_V4_BASES[1] + end for end in (".1", ".2"))
        host6, ns6 = "fd5c:66f2:71a1::1", "fd5c:66f2:71a1::2"
        cleanup = [[ip, "netns", "del", ns], [ip, "link", "del", host], [ip, "link", "del", peer]]
        self.assertEqual(calls[:3], cleanup)
        self.assertEqual(calls[-3:], cleanup)
        for argv in ([modprobe, "veth"],
                     [ip, "link", "add", host, "type", "veth", "peer", "name", peer, "netns", ns],
                     [nmcli, "device", "set", host, "managed", "no"],
                     [ip, "addr", "add", host4 + "/30", "dev", host],
                     [ip, "link", "set", host, "up"],
                     [ip, "-n", ns, "addr", "add", ns4 + "/30", "dev", peer],
                     [ip, "-n", ns, "link", "set", peer, "up"],
                     [ip, "addr", "add", host6 + "/64", "dev", host, "nodad"],
                     [ip, "-n", ns, "addr", "add", ns6 + "/64", "dev", peer, "nodad"],
                     [ip, "netns", "exec", ns, ping, "-c", "1", "-W", "2", "-w", "3", host4],
                     [ip, "netns", "exec", ns, ping, "-6", "-c", "1", "-W", "2", "-w", "3", host6]):
            self.assertIn(argv, calls)
        connects = [argv for argv in calls if len(argv) > 6 and argv[1:4] == ["netns", "exec", ns]
                    and argv[4] == python and argv[6] == MOD._FW_CONNECT_SCRIPT]
        self.assertEqual(connects, [
            [ip, "netns", "exec", ns, python, "-c", MOD._FW_CONNECT_SCRIPT, host4, "50001", "1.5"],
            [ip, "netns", "exec", ns, python, "-c", MOD._FW_CONNECT_SCRIPT, host6, "50001", "1.5"]])
        self.assertEqual(info["listener_calls"], [(host4, 4), (host6, 6)])
        self.assertEqual(info["host_connects"], [(ns4, 49300, 4, 2.0), (ns6, 49300, 6, 2.0)])
        self.assertEqual([proc.argv for proc in info["procs"]], [
            [ip, "netns", "exec", ns, python, "-c", MOD._FW_LISTEN_SCRIPT, ns4, "49300", "5"],
            [ip, "netns", "exec", ns, python, "-c", MOD._FW_LISTEN_SCRIPT, ns6, "49300", "5"]])
        nft_calls = [argv for argv in calls if os.path.basename(argv[0]) == "nft"]
        self.assertEqual(len(nft_calls), 4)
        self.assertTrue(all(argv == [nft, "list", "table", "inet", "froodzos"] for argv in nft_calls))
        text = " ".join(" ".join(argv) for argv in calls).lower()
        for forbidden in ("nft flush", "nft delete", "nft insert", "nft add", "nft replace", "nft -f",
                          "reload", "fz-firewall", "iptables", "connection modify", "connection up", "wifi"):
            self.assertNotIn(forbidden, text)
        self.assertTrue(all(listener.closed for listener in info["listeners"]))
        self.assertTrue(all(proc.stopped for proc in info["procs"]))
        self.assertIn("IPv4 refused and counted", row["reason"])
        self.assertIn("IPv6 refused and counted", row["reason"])

    def test_refusal_missing_and_flat_counter_fail_and_clean_up(self):
        for mode, fragment in (("got_through", "got through"),
                               ("counter_flat", "drop counter did not rise"),
                               ("connect_helper_bad", "connect helper failed")):
            with self.subTest(mode=mode):
                rc, row, info = self.run_case(mode)
                self.assertEqual(rc, 1)
                self.assertEqual(row["status"], "FAIL")
                self.assertIn(fragment, row["reason"])
                ip = self.tool_path["ip"]
                ns = MOD.FIREWALL_NS
                self.assertEqual(info["calls"][-3:], [
                    [ip, "netns", "del", ns], [ip, "link", "del", MOD.FIREWALL_HOST_VETH],
                    [ip, "link", "del", MOD.FIREWALL_NS_VETH]])
                self.assertTrue(all(listener.closed for listener in info["listeners"]))

    def test_broken_controls_fail_or_skip_never_pass(self):
        for mode, fragment, status in (
                ("ping_broken", "ping from the namespace was not answered", "FAIL"),
                ("ping_timeout", "ping from the namespace timed out", "FAIL"),
                ("hostout_broken", "host could not connect out", "FAIL"),
                ("ns_unavailable", "network namespace is not available", "SKIP"),
                ("veth_unavailable", "veth pair is not available", "SKIP")):
            with self.subTest(mode=mode):
                rc, row, info = self.run_case(mode)
                self.assertNotEqual(row["status"], "PASS")
                self.assertEqual(row["status"], status)
                self.assertIn(fragment, row["reason"])
                ip = self.tool_path["ip"]
                self.assertEqual(info["calls"][-3:], [
                    [ip, "netns", "del", MOD.FIREWALL_NS],
                    [ip, "link", "del", MOD.FIREWALL_HOST_VETH],
                    [ip, "link", "del", MOD.FIREWALL_NS_VETH]])
                self.assertTrue(all(listener.closed for listener in info["listeners"]))
                self.assertTrue(all(proc.stopped for proc in info["procs"]))
                if status == "SKIP":
                    self.assertEqual(rc, 0)

    def test_timeout_cleans_up_and_ipv6_setup_failure_is_noted(self):
        rc, row, info = self.run_case("setup_timeout")
        self.assertEqual(rc, 1)
        self.assertEqual(row["status"], "TIMEOUT")
        ip = self.tool_path["ip"]
        self.assertEqual(info["calls"][-3:], [
            [ip, "netns", "del", MOD.FIREWALL_NS],
            [ip, "link", "del", MOD.FIREWALL_HOST_VETH],
            [ip, "link", "del", MOD.FIREWALL_NS_VETH]])
        rc, row, info = self.run_case("ipv6_fail")
        self.assertEqual(rc, 0)
        self.assertEqual(row["status"], "PASS")
        self.assertIn("IPv4 refused and counted", row["reason"])
        self.assertIn("IPv6 not set up", row["reason"])
        self.assertEqual(len(info["listener_calls"]), 1)
        self.assertEqual(info["listener_calls"][0][1], 4)


class OpenFiles(QueueTest):
    def setUp(self):
        super().setUp()
        self.tool = self.root / "fz-open-test"
        self.tool.write_text("#!/bin/sh\n", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_OPEN_TOOL": str(self.tool)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_fixed_command_and_seconds_argument(self):
        self.assertEqual(MOD.open_test_command(240.0), [str(self.tool), "--json", "--seconds", "220"])
        self.assertEqual(MOD.open_test_command(50.0), [str(self.tool), "--json", "--seconds", "30"])
        self.assertEqual(MOD.ITEM_TABLE["openfiles"]["timeout"], 240.0)

    def run_with(self, results):
        calls = []
        self.count = getattr(self, "count", 0) + 1

        def fake_run(argv, timeout):
            calls.append((list(argv), timeout))
            rc, out, timed_out = results
            return rc, out, timed_out
        with mock.patch.object(MOD, "run_command", fake_run):
            rc, text, _ = self.main(["--items", "openfiles", "--request-id", "rid-%d" % self.count])
        return rc, text, calls

    def test_exit_codes_and_json_result_and_reason(self):
        for code, out, expected in (
                (0, '{"result": "PASS", "reason": "opened all"}', "PASS"),
                (1, '{"result": "FAIL", "reason": "one refused"}', "FAIL"),
                (3, '{"result": "SKIP", "reason": "no viewer"}', "SKIP")):
            with self.subTest(code=code):
                rc, out, calls = self.run_with((code, out, False))
                row = self.rows()["openfiles"]
                self.assertEqual(row["status"], expected)
                self.assertEqual(calls[0][0], [str(self.tool), "--json", "--seconds", "220"])
                self.assertEqual(calls[0][1], 240.0)
        self.assertEqual(self.rows()["openfiles"]["reason"], "no viewer")

    def test_bad_json_mismatch_exit_and_timeout_fail_or_time_out(self):
        for result, fragment in (
                ((0, "not json", False), "did not print JSON"),
                ((0, '{"result": "FAIL", "reason": "x"}', False), "JSON result"),
                ((0, '{"result": "PASS"}', False), "result and reason"),
                ((4, '{"result": "PASS", "reason": "x"}', False), "exited 4"),
                ((124, "", True), "timed out")):
            with self.subTest(result=result):
                rc, _out, _calls = self.run_with(result)
                row = self.rows()["openfiles"]
                self.assertIn(fragment, row["reason"])
                self.assertEqual(row["status"], "TIMEOUT" if result[2] else "FAIL")
                self.state_file().unlink()
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_OPEN_TOOL": str(self.root / "missing")}):
            rc, _, err = self.main(["--items", "openfiles", "--request-id", "rid-missing"])
        self.assertEqual(self.rows()["openfiles"]["status"], "SKIP")
        self.assertIn("fz-open-test is not installed", self.rows()["openfiles"]["reason"])


class Keepguard(QueueTest):
    def setUp(self):
        super().setUp()
        self.shm = self.root / "shm"
        self.shm.mkdir()
        self.mounts = self.root / "mounts"
        self.mounts.write_text("/dev/sdb2 /run/fz-persist ext4 rw 0 0\n", encoding="utf-8")
        self.mkfs = self.root / "mkfs.ext4"
        self.losetup = self.root / "losetup"
        self.persist_tool = self.root / "fz-persist"
        for path in (self.mkfs, self.losetup, self.persist_tool):
            path.write_text("#!/bin/sh\n", encoding="utf-8")
        env = {"FZ_TEST_QUEUE_MKFS": str(self.mkfs), "FZ_TEST_QUEUE_LOSETUP": str(self.losetup),
               "FZ_TEST_QUEUE_FZ_PERSIST": str(self.persist_tool)}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for target, value in (("KEEPGUARD_SHM", str(self.shm)), ("PERSIST_MOUNTS", str(self.mounts)),
                              ("KEEPGUARD_IMAGE_BYTES", 4096)):
            p = mock.patch.object(MOD, target, value)
            p.start()
            self.addCleanup(p.stop)

    def folder(self):
        return self.shm / MOD.KEEPGUARD_DIR_NAME

    def run_case(self, mode="pass", mounts=None):
        calls = []
        if mounts is not None:
            self.mounts.write_text(mounts, encoding="utf-8")

        def fake_run(argv, timeout):
            argv = list(argv)
            calls.append(argv)
            name = os.path.basename(argv[0])
            if name == "mkfs.ext4":
                return 0, "", False
            if name == "losetup":
                if argv[1] == "-d":
                    return 0, "", False
                if argv[1] == "--show":
                    return 0, "/dev/loop7\n", False
                return 1, "unexpected losetup", False
            if name == "fz-persist":
                dev = argv[argv.index("--check-device") + 1]
                if dev == "/dev/loop7":
                    if mode == "loop_timeout":
                        return 124, "timed out", True
                    if mode == "accepted":
                        return 0, "fz-persist: device /dev/loop7 would be accepted", False
                    if mode == "wrong_reason":
                        return 1, "fz-persist: not allowed", False
                    return 1, ("fz-persist: found FROODZ_PERSIST on another disk (device /dev/loop7 "
                               "labelled FROODZ_PERSIST is on disk loop7, not on the boot disk sdb); "
                               "refusing, session stays RAM-only"), False
                if mode == "real_refused":
                    return 1, "fz-persist: no partition labelled FROODZ_PERSIST on the boot disk", False
                return 0, "fz-persist: device %s would be accepted (FROODZ_PERSIST on the boot disk sdb)" % dev, False
            return 1, "unexpected command", False
        with mock.patch.object(MOD, "run_command", fake_run):
            rc, out, _ = self.main(["--items", "keepguard", "--request-id", mode])
        return rc, self.rows()["keepguard"], calls

    def test_pass_refuses_private_loop_device_accepts_real_partition_and_cleans_up(self):
        rc, row, calls = self.run_case()
        self.assertEqual(rc, 0)
        self.assertEqual(row["status"], "PASS")
        self.assertIn("refused labelled /dev/loop7 with its normal reason", row["reason"])
        self.assertIn("accepted /dev/sdb2", row["reason"])
        image = os.path.join(str(self.shm), MOD.KEEPGUARD_DIR_NAME, "image")
        mkfs_calls = [argv for argv in calls if os.path.basename(argv[0]) == "mkfs.ext4"]
        self.assertEqual(mkfs_calls, [[str(self.mkfs), "-F", "-L", "FROODZ_PERSIST", image]])
        self.assertFalse(any(argv[-1].startswith("/dev/") for argv in mkfs_calls))
        self.assertIn([str(self.losetup), "--show", "-f", image], calls)
        self.assertIn([str(self.losetup), "-d", "/dev/loop7"], calls)
        self.assertLess(calls.index([str(self.losetup), "--show", "-f", image]),
                        calls.index([str(self.losetup), "-d", "/dev/loop7"]))
        for forbidden in ("mount", "umount", "e2label", "tune2fs"):
            self.assertFalse(any(os.path.basename(argv[0]) == forbidden for argv in calls))
        self.assertFalse(self.folder().exists())

    def test_accepted_image_wrong_reason_broken_control_and_missing_real_mount_fail(self):
        for mode, fragment in (("accepted", "accepted the labelled image"),
                               ("wrong_reason", "without its normal reason"),
                               ("real_refused", "positive control")):
            with self.subTest(mode=mode):
                rc, row, calls = self.run_case(mode)
                self.assertEqual(rc, 1)
                self.assertEqual(row["status"], "FAIL")
                self.assertIn(fragment, row["reason"])
                self.assertIn([str(self.losetup), "-d", "/dev/loop7"], calls)
                self.assertFalse(self.folder().exists())
        rc, row, calls = self.run_case(mode="pass", mounts="/dev/sdb1 / ext4 rw 0 0\n")
        self.assertEqual(rc, 1)
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("no persistent partition is mounted", row["reason"])
        self.assertIn([str(self.losetup), "-d", "/dev/loop7"], calls)
        self.assertFalse(self.folder().exists())

    def test_timeout_detaches_loop_and_deletes_the_private_folder(self):
        rc, row, calls = self.run_case("loop_timeout")
        self.assertEqual(rc, 1)
        self.assertEqual(row["status"], "TIMEOUT")
        self.assertIn("timed out", row["reason"])
        self.assertIn([str(self.losetup), "--show", "-f",
                       os.path.join(str(self.shm), MOD.KEEPGUARD_DIR_NAME, "image")], calls)
        self.assertIn([str(self.losetup), "-d", "/dev/loop7"], calls)
        self.assertFalse(self.folder().exists())

    def test_earlier_leftovers_are_cleaned_first_by_exact_name(self):
        folder = self.folder()
        folder.mkdir()
        (folder / "loop").write_text("/dev/loop9\n", encoding="utf-8")
        (folder / "image").write_bytes(b"x")
        rc, row, calls = self.run_case()
        self.assertEqual(rc, 0)
        self.assertEqual(row["status"], "PASS")
        first_detach = calls.index([str(self.losetup), "-d", "/dev/loop9"])
        mkfs_index = next(index for index, argv in enumerate(calls) if os.path.basename(argv[0]) == "mkfs.ext4")
        self.assertLess(first_detach, mkfs_index)
        self.assertFalse(folder.exists())

    def test_missing_tools_skip_without_running_anything(self):
        with mock.patch.dict(os.environ, {"FZ_TEST_QUEUE_LOSETUP": str(self.root / "missing")}):
            rc, _, _ = self.main(["--items", "keepguard", "--request-id", "missing"])
        self.assertEqual(rc, 0)
        row = self.rows()["keepguard"]
        self.assertEqual(row["status"], "SKIP")
        self.assertIn("losetup is not installed", row["reason"])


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
    def test_image_is_about_32_mb_and_limits_and_unit_timeout_fit(self):
        self.assertEqual(MOD.KEEPGUARD_IMAGE_BYTES, 32 * 1024 * 1024)
        self.assertEqual(MOD.KEEPGUARD_DIR_NAME, "fz-keepguard")
        self.assertEqual(MOD.FIREWALL_NS, "fztqfw")
        limits = {item: info["timeout"] for item, info in MOD.ITEM_TABLE.items()}
        self.assertEqual(limits["firewall"], 40.0)
        self.assertEqual(limits["keepguard"], 40.0)
        self.assertEqual(limits["openfiles"], 240.0)
        unit = (OVERLAY / "etc/systemd/system/fz-04-autorun.service").read_text(encoding="utf-8")
        stop = re.search(r"^TimeoutStopSec=(\d+)$", unit, re.M)
        self.assertIsNotNone(stop)
        self.assertLessEqual(int(stop.group(1)), 90)      # a shutdown never waits for the whole queue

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
