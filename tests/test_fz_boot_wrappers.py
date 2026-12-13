#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-04-boot1/boot2/recovery: child flags, questions, load guard and reports."""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin"


def load(name):
    path = BIN / name
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


BOOT1 = load("fz-04-boot1")
BOOT2 = load("fz-04-boot2")
RECOVERY = load("fz-04-recovery")
LOAD05 = load("fz-05-load")

FAKE_ACCEPT = textwrap.dedent('''\
    #!/usr/bin/env python3
    import argparse, json, os, sys
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage1", action="store_true")
    parser.add_argument("--stage2", action="store_true")
    parser.add_argument("--report-dir", required=True)
    args, _ = parser.parse_known_args()
    marker = os.environ.get("FZ_FAKE_MARKER")
    if marker:
        with open(marker, "a") as fh:
            fh.write("accept " + " ".join(sys.argv[1:]) + "\\n")
    stage = 2 if args.stage2 else 1
    results = [{"id": "accept-stage%d" % stage, "title": "accept", "status": "pass", "detail": "fake"}]
    if stage == 1:
        results += [{"id": "persist", "title": "persist", "status": "pass", "detail": "fake"},
                    {"id": "human-touchpad", "title": "old question", "status": "skip", "detail": "fake"}]
    else:
        results += [{"id": "home-survived", "title": "home", "status": "pass", "detail": "fake"},
                    {"id": "prev-shutdown", "title": "shutdown", "status": "pass", "detail": "fake"}]
    with open(os.path.join(args.report_dir, "accept-stage%d-fake.json" % stage), "w") as fh:
        json.dump({"tool": "fz-accept", "stage": stage, "results": results}, fh)
    sys.exit(0)
''')

FAKE_POWERCHECK = textwrap.dedent('''\
    #!/usr/bin/env python3
    import argparse, json, os, sys
    parser = argparse.ArgumentParser()
    parser.add_argument("--load", action="store_true")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--abort-c", type=float, default=95.0)
    parser.add_argument("--report-dir", required=True)
    args, _ = parser.parse_known_args()
    marker = os.environ.get("FZ_FAKE_MARKER")
    if marker:
        with open(marker, "a") as fh:
            fh.write("powercheck " + " ".join(sys.argv[1:]) + "\\n")
    if args.load:
        seen = os.environ.get("FZ_FAKE_SEEN")
        if seen:  # what the wrapper had already saved to the stick when the load started
            lines = []
            for name in sorted(os.listdir(os.environ["FZ_FAKE_OUT"])):
                if name.endswith(".json"):
                    with open(os.path.join(os.environ["FZ_FAKE_OUT"], name)) as fh:
                        body = json.load(fh)
                    lines.append(name + " " + ",".join(r["id"] for r in body["results"]))
            with open(seen, "w") as fh:
                fh.write("\\n".join(lines))
        status = os.environ.get("FZ_FAKE_LOAD", "pass")
        results = [{"id": "load", "title": "load", "status": status,
                    "detail": "fake load; guard cap: policy0 not capped"}]
        extra = {"load": {"per_zone": [{"zone": "thermal_zone0", "type": "cpu0-0-top-thermal",
                                        "max_mc": 45000}],
                          "minutes": args.minutes, "abort_c": args.abort_c, "max_c": 45.0,
                          "max_zone": "thermal_zone0 cpu0-0-top-thermal", "stopped": "completed"}}
    else:
        results = [{"id": cid, "title": cid, "status": os.environ.get("FZ_FAKE_" + cid.upper().replace("-", "_"), "pass"),
                    "detail": "fake"}
                   for cid in ("battery", "ac", "thermal", "disk", "kernel-backstop", "bluetooth",
                               "volume-keys", "camera", "video-decode")]
        extra = {}
    with open(os.path.join(args.report_dir, "powercheck-fake.json"), "w") as fh:
        json.dump(dict({"tool": "fz-powercheck", "results": results}, **extra), fh)
    sys.exit(0)
''')


@unittest.skipIf(sys.platform == "win32", "fake child scripts need a POSIX host")
class BootWrappers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fz-boot-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.accept = self.write_script("fake-accept", FAKE_ACCEPT)
        self.power = self.write_script("fake-powercheck", FAKE_POWERCHECK)
        self.marker = self.base / "marker.txt"
        self.out = self.base / "out"
        self.out.mkdir()
        self.bootmnt = self.base / "bootmnt"
        self.bootmnt.mkdir()
        self.fakebin = self.base / "bin"
        self.fakebin.mkdir()
        systemctl = self.fakebin / "systemctl"
        systemctl.write_text("#!/bin/sh\ncase \"$2\" in graphical.target) echo inactive;; "
                             "getty@tty1.service) echo active;; *) echo inactive;; esac\n",
                             encoding="utf-8")
        systemctl.chmod(0o755)
        findmnt = self.fakebin / "findmnt"
        findmnt.write_text("#!/bin/sh\n[ -z \"$FZ_FAKE_UNMOUNTED\" ] || exit 1\necho rw,relatime\n", encoding="utf-8")
        findmnt.chmod(0o755)

    def write_script(self, name, body):
        path = self.base / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return path

    def env(self, **extra):
        values = dict(os.environ, FZ_ACCEPT_TOOL=str(self.accept), FZ_POWERCHECK_TOOL=str(self.power),
                      FZ_FAKE_MARKER=str(self.marker), FZ_DIAG_BOOTMNT=str(self.bootmnt), TERM="xterm",
                      PATH=str(self.fakebin) + os.pathsep + os.environ.get("PATH", ""))
        values.update(extra)
        return values

    def run_wrapper(self, script, args, **extra):
        return subprocess.run([sys.executable, str(script)] + args, capture_output=True, text=True,
                              env=self.env(**extra), timeout=120)

    def report(self, tool):
        found = sorted(self.out.glob(tool + "-*.json"))
        self.assertEqual(len(found), 1, [str(p) for p in found])
        body = json.loads(found[0].read_text(encoding="utf-8"))
        self.assertTrue((self.out / (found[0].stem + ".txt")).is_file())
        return body

    def test_boot1_runs_stage1_readonly_checks_and_writes_one_report(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1",
                                ["--no-prompts", "--no-load", "--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8")
        self.assertIn("accept --stage1 --no-flatpak --no-prompts", calls)
        self.assertIn("powercheck --battery --ac --cpu --thermal --disk --expect-disk --bluetooth --keys "
                      "--camera --video --expect-kernel-backstop", calls)
        self.assertNotIn("--load", calls)
        body = self.report("fz-04-boot1")
        self.assertEqual(body["boot_entry"], "B1")
        self.assertEqual(body["verdict"], "INCOMPLETE")
        ids = {result["id"] for result in body["results"]}
        for want in ("accept-stage1", "persist", "battery", "ac", "thermal", "disk",
                     "kernel-backstop", "bluetooth", "volume-keys", "camera", "video-decode", "load"):
            self.assertIn(want, ids)
        for want in ("human-bluetooth", "human-camera", "human-video", "human-volume"):
            self.assertIn(want, {result["id"] for result in body["results"]})
        load = [r for r in body["results"] if r["id"] == "load"][0]
        self.assertEqual((load["status"], load["required"]), ("skip", True))

    def test_boot1_runs_the_load_last_with_the_planned_limits(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1",
                                ["--no-prompts", "--minutes", "0.01", "--abort-c", "95",
                                 "--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8").splitlines()
        self.assertIn("--load", calls[-1])
        self.assertIn("--minutes 0.01", calls[-1])
        self.assertIn("--abort-c 95", calls[-1])
        body = self.report("fz-04-boot1")
        self.assertEqual([r for r in body["results"] if r["id"] == "load"][0]["status"], "pass")
        self.assertEqual(body["load"]["per_zone"][0]["zone"], "thermal_zone0")
        short = [r for r in body["results"] if r["id"] == "load-duration"][0]
        self.assertTrue(short["required"])

    def test_boot1_uses_the_powercheck_thermal_and_ac_results_for_the_load(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1",
                                ["--no-prompts", "--report-dir", str(self.out)],
                                FZ_FAKE_THERMAL="fail")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8")
        self.assertNotIn("--load", calls)
        body = self.report("fz-04-boot1")
        load = [r for r in body["results"] if r["id"] == "load"][0]
        self.assertEqual(load["status"], "fail")
        self.assertIn("not started", load["detail"])

    def test_boot1_does_not_start_the_load_when_ac_is_not_a_precondition_pass(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1", ["--no-prompts", "--report-dir", str(self.out)],
                                FZ_FAKE_AC="info")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8")
        self.assertNotIn("--load", calls)
        body = self.report("fz-04-boot1")
        load = [r for r in body["results"] if r["id"] == "load"][0]
        self.assertEqual(load["status"], "fail")
        self.assertIn("not started", load["detail"])

    def test_boot1_skips_the_load_inside_the_desktop_and_says_why(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1", ["--no-prompts", "--report-dir", str(self.out)],
                                FZ_DIAG_DESKTOP_STOP="1")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("--load", self.marker.read_text(encoding="utf-8"))
        body = self.report("fz-04-boot1")
        load = [r for r in body["results"] if r["id"] == "load"][0]
        self.assertEqual((load["status"], load["required"]), ("skip", True))
        self.assertIn("80 C", load["detail"])
        self.assertEqual(body["verdict"], "INCOMPLETE")
        self.assertIn("sudo fz-04-boot1 --load-only", proc.stdout)

    def test_boot1_load_only_runs_just_the_precheck_and_the_load(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1",
                                ["--load-only", "--minutes", "0.01", "--report-dir", str(self.out)],
                                FZ_DIAG_DESKTOP_STOP="0")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(calls[0].startswith("powercheck --ac --thermal "), calls[0])
        self.assertIn("--expect-kernel-backstop", calls[0])
        self.assertNotIn("--battery", calls[0])
        self.assertIn("--load --minutes 0.01 --abort-c 95", calls[1])
        body = self.report("fz-04-boot1")
        self.assertEqual(body["boot_entry"], "B1-load")
        self.assertEqual([r for r in body["results"] if r["id"] == "load"][0]["status"], "pass")
        self.assertNotIn("accept-stage1", {r["id"] for r in body["results"]})
        self.assertIn("B1-load verdict", proc.stdout)

    def test_boot1_load_only_inside_the_desktop_fails_without_starting_the_load(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1",
                                ["--load-only", "--report-dir", str(self.out)], FZ_DIAG_DESKTOP_STOP="1")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("--load", self.marker.read_text(encoding="utf-8"))
        load = [r for r in self.report("fz-04-boot1")["results"] if r["id"] == "load"][0]
        self.assertEqual(load["status"], "fail")
        self.assertIn("not started", load["detail"])

    def test_boot1_load_only_and_no_load_cannot_be_combined(self):
        proc = self.run_wrapper(BIN / "fz-04-boot1", ["--load-only", "--no-load", "--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("cannot be used together", proc.stderr)
        self.assertFalse(self.marker.exists())

    def test_boot1_saves_a_partial_report_before_the_load_and_the_final_one_replaces_it(self):
        seen = self.base / "seen.txt"
        proc = self.run_wrapper(BIN / "fz-04-boot1", ["--no-prompts", "--report-dir", str(self.out)],
                                FZ_DIAG_DESKTOP_STOP="0", FZ_FAKE_SEEN=str(seen), FZ_FAKE_OUT=str(self.out))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        before = seen.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(before), 1, before)
        name, ids = before[0].split(" ", 1)
        saved = ids.split(",")
        for want in ("accept-stage1", "disk", "load-pending"):
            self.assertIn(want, saved)
        self.assertNotIn("load", saved)  # the load itself had not run yet
        body = self.report("fz-04-boot1")  # exactly one report left: the final one took the same name
        self.assertEqual(name, "fz-04-boot1-%s.json" % body["utc"])
        final_ids = {r["id"] for r in body["results"]}
        self.assertIn("load", final_ids)
        self.assertNotIn("load-pending", final_ids)

    def test_boot1_interrupt_keeps_collected_results_and_writes_the_report(self):
        calls = []

        def fake_collect(tool, args, directory, timeout, results, child_id):
            calls.append(child_id)
            results.append({"id": child_id + "-collected", "title": "collected",
                            "status": "pass", "detail": "fake", "source": child_id})
            if len(calls) == 2:
                raise KeyboardInterrupt
            return {"tool": "fake", "results": []}

        with mock.patch.object(BOOT1.fz_diag, "run_and_collect", side_effect=fake_collect):
            rc = BOOT1.main(["--no-prompts", "--report-dir", str(self.out)])
        self.assertEqual(rc, 1)
        body = self.report("fz-04-boot1")
        ids = {result["id"] for result in body["results"]}
        self.assertIn("fz-accept-stage1-collected", ids)
        self.assertIn("interrupt", ids)
        self.assertEqual(body["verdict"], "FAIL")

    def test_boot1_sigterm_interrupt_also_writes_the_report(self):
        calls = []

        def fake_collect(tool, args, directory, timeout, results, child_id):
            calls.append(child_id)
            results.append({"id": child_id + "-collected", "title": "collected",
                            "status": "pass", "detail": "fake", "source": child_id})
            if len(calls) == 2:
                raise BOOT1.Interrupted("signal 15")
            return {"tool": "fake", "results": []}

        with mock.patch.object(BOOT1.fz_diag, "run_and_collect", side_effect=fake_collect):
            rc = BOOT1.main(["--no-prompts", "--report-dir", str(self.out)])
        self.assertEqual(rc, 1)
        body = self.report("fz-04-boot1")
        interrupt = [r for r in body["results"] if r["id"] == "interrupt"][0]
        self.assertEqual(interrupt["status"], "fail")
        self.assertIn("signal 15", interrupt["detail"])

    def test_boot2_and_recovery_write_a_report_when_interrupted(self):
        for module, tool in ((BOOT2, "fz-04-boot2"), (RECOVERY, "fz-04-recovery")):
            for error in (KeyboardInterrupt(), module.fz_diag.Interrupted("signal 15"), RuntimeError("boom")):
                def collect(tool_path, args, directory, timeout, results, child_id, error=error):
                    results.append({"id": "partial", "title": "partial", "status": "pass", "source": child_id})
                    raise error

                for old in self.out.glob(tool + "-*"):
                    old.unlink()
                with mock.patch.object(module.fz_diag, "run_and_collect", side_effect=collect), \
                        mock.patch.object(module.fz_diag, "BOOTMNT", str(self.bootmnt)), \
                        mock.patch("builtins.print"), mock.patch.object(sys, "stderr", io.StringIO()):
                    self.assertEqual(module.main(["--report-dir", str(self.out)]), 1)
                body = self.report(tool)
                ids = {result["id"] for result in body["results"]}
                self.assertIn("partial", ids)
                self.assertIn("crash" if isinstance(error, RuntimeError) else "interrupt", ids)
                self.assertEqual(body["verdict"], "FAIL")

    def test_boot1_keeps_the_staged_reports_when_there_is_nowhere_to_write(self):
        kept = []

        def collect(tool, args, directory, timeout, results, child_id):
            kept.append(Path(directory).parent)
            (Path(directory) / "child.json").write_text("{}", encoding="utf-8")
            return {"results": []}

        with mock.patch.object(BOOT1.fz_diag, "run_and_collect", side_effect=collect), \
                mock.patch.object(BOOT1.fz_diag, "write_reports", return_value=[]), \
                mock.patch("builtins.print"):
            BOOT1.main(["--no-prompts", "--no-load"])
        self.addCleanup(shutil.rmtree, str(kept[0]), True)
        self.assertTrue((kept[0] / "accept/child.json").is_file())

    def test_boot1_questions_only_cover_the_plan_and_never_audio_output(self):
        results, asked = [], []
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        with mock.patch.object(BOOT1.sys, "stdin", fake_stdin), \
                mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "y"):
            BOOT1.ask_humans(results, True)
        prompts = " ".join(asked).lower()
        for want in ("touchpad", "brightness", "volume", "microphone", "headphone",
                     "bluetooth", "camera", "video"):
            self.assertIn(want, prompts)
        self.assertNotIn("sound", prompts)
        self.assertNotIn("speaker", prompts)
        self.assertEqual(len(asked), 8)
        self.assertEqual({result["status"] for result in results}, {"pass"})

    def test_boot1_no_prompts_marks_every_human_check_as_skipped(self):
        results = []
        BOOT1.ask_humans(results, False)
        self.assertEqual(len(results), 8)
        self.assertEqual({result["status"] for result in results}, {"skip"})
        self.assertEqual(BOOT1.fz_diag.verdict(results)[0], "INCOMPLETE")

    def test_boot1_load_uses_the_powercheck_source_not_the_first_thermal_result(self):
        results = [{"id": "thermal", "status": "pass", "source": "fz-accept-stage1"},
                   {"id": "thermal", "status": "fail", "source": "fz-powercheck"},
                   {"id": "ac", "status": "pass", "source": "fz-powercheck"}]
        self.assertFalse(BOOT1.load_allowed(results))
        results[1]["status"] = "pass"
        results.append({"id": "ac", "status": "fail", "source": "fz-accept-stage1"})
        self.assertTrue(BOOT1.load_allowed(results))

    def test_05_load_defaults_to_45_minutes_95_c_and_its_own_report(self):
        proc = self.run_wrapper(BIN / "fz-05-load", ["--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(calls[0].startswith("powercheck --ac --thermal "), calls[0])
        self.assertIn("--expect-kernel-backstop", calls[0])
        self.assertIn("--load --minutes 45.0 --abort-c 95.0", calls[1])
        body = self.report("fz-05-load")
        self.assertEqual(body["tool"], "fz-05-load")
        self.assertEqual(body["boot_entry"], "B5-load")
        self.assertEqual([r for r in body["results"] if r["id"] == "load"][0]["status"], "pass")
        self.assertEqual(body["load"]["max_zone"], "thermal_zone0 cpu0-0-top-thermal")
        self.assertIn("B5-load PASS", proc.stdout)
        self.assertIn("45 min, max 45.0 C at thermal_zone0 cpu0-0-top-thermal, "
                      "guard cap: policy0 not capped", proc.stdout)
        self.assertEqual(list(self.out.glob("fz-04-boot1-*")), [])  # never overwrites a B1-load report

    def test_05_load_clamps_the_abort_temperature_to_95_c(self):
        proc = self.run_wrapper(BIN / "fz-05-load",
                                ["--abort-c", "100", "--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("clamped to 95.0 C", proc.stdout)
        self.assertIn("--abort-c 95.0", self.marker.read_text(encoding="utf-8").splitlines()[-1])

    def test_05_load_minutes_are_limited_to_the_gate_range(self):
        for minutes in ("0.5", "0", "61"):
            proc = self.run_wrapper(BIN / "fz-05-load",
                                    ["--minutes", minutes, "--report-dir", str(self.out)])
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("between 1 and 60", proc.stderr)
        self.assertFalse(self.marker.exists())

    def test_05_load_fails_without_an_online_charger(self):
        proc = self.run_wrapper(BIN / "fz-05-load", ["--report-dir", str(self.out)], FZ_FAKE_AC="info")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("--load", self.marker.read_text(encoding="utf-8"))
        body = self.report("fz-05-load")
        load = [r for r in body["results"] if r["id"] == "load"][0]
        self.assertEqual(load["status"], "fail")
        self.assertIn("charger", load["detail"])
        self.assertEqual(body["verdict"], "FAIL")
        self.assertIn("B5-load FAIL", proc.stdout)
        self.assertIn("no charger is online", proc.stdout)

    def test_05_load_refuses_inside_the_desktop(self):
        proc = self.run_wrapper(BIN / "fz-05-load", ["--report-dir", str(self.out)],
                                FZ_DIAG_DESKTOP_STOP="1")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertNotIn("--load", self.marker.read_text(encoding="utf-8"))
        load = [r for r in self.report("fz-05-load")["results"] if r["id"] == "load"][0]
        self.assertEqual(load["status"], "fail")
        self.assertIn("not started", load["detail"])
        self.assertIn("80 C", load["detail"])
        self.assertIn("B5-load FAIL", proc.stdout)

    def test_05_load_precheck_needs_the_powercheck_sources(self):
        results = [{"id": "ac", "status": "pass", "source": "fz-accept"},
                   {"id": "thermal", "status": "pass", "source": "fz-powercheck"}]
        self.assertIn("charger", LOAD05.precheck_problem(results))
        results.append({"id": "ac", "status": "pass", "source": "fz-powercheck"})
        self.assertIsNone(LOAD05.precheck_problem(results))
        results[1]["status"] = "fail"
        self.assertIn("thermal", LOAD05.precheck_problem(results))

    def test_boot2_runs_stage2_and_asks_brightness_restore(self):
        proc = self.run_wrapper(BIN / "fz-04-boot2", ["--no-prompts", "--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8")
        self.assertIn("accept --stage2 --no-prompts", calls)
        self.assertIn("powercheck --battery --ac --cpu --thermal --disk --expect-disk", calls)
        body = self.report("fz-04-boot2")
        self.assertEqual(body["boot_entry"], "B2")
        self.assertEqual(body["verdict"], "INCOMPLETE")
        ids = {result["id"] for result in body["results"]}
        self.assertIn("home-survived", ids)
        self.assertIn("prev-shutdown", ids)
        self.assertIn("human-brightness-restore", ids)

    def test_boot2_does_not_fail_on_an_offline_ac_supply(self):
        proc = self.run_wrapper(BIN / "fz-04-boot2", ["--no-prompts", "--report-dir", str(self.out)],
                                FZ_FAKE_AC="info")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        body = self.report("fz-04-boot2")
        self.assertNotIn("fail", {result["status"] for result in body["results"]})
        self.assertEqual(body["verdict"], "INCOMPLETE")

    def test_boot2_brightness_question_is_yes_no_and_not_audio(self):
        results, asked = [], []
        fake_stdin = mock.Mock()
        fake_stdin.isatty.return_value = True
        with mock.patch.object(BOOT2.sys, "stdin", fake_stdin), \
                mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "n"):
            BOOT2.fz_diag.ask_yes_no(results, "human-brightness-restore", "Brightness restore",
                                     "Is the brightness restored?", prompts=True)
        self.assertEqual(results[0]["status"], "fail")
        self.assertIn("brightness", " ".join(asked).lower())

    def test_boot1_and_boot2_exit_zero_when_the_verdict_is_pass(self):
        def collect(tool, args, directory, timeout, results, child_id):
            for cid in ("thermal", "ac"):
                results.append({"id": cid, "title": cid, "status": "pass", "source": child_id})
            return {"results": []}

        def yes(results, cid, title, question, prompts=True, source=None):
            results.append({"id": cid, "title": title, "status": "pass", "required": True})

        for module in (BOOT1, BOOT2):
            with mock.patch.object(module.fz_diag, "run_and_collect", side_effect=collect),                     mock.patch.object(module.fz_diag, "ask_yes_no", side_effect=yes),                     mock.patch("builtins.print"):
                self.assertEqual(module.main(["--report-dir", str(self.out)]), 0, module.TOOL)

    def test_recovery_checks_console_usb_disk_and_writes_one_report(self):
        proc = self.run_wrapper(BIN / "fz-04-recovery", ["--report-dir", str(self.out)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        calls = self.marker.read_text(encoding="utf-8")
        self.assertIn("powercheck --disk --expect-disk", calls)
        self.assertNotIn("--thermal", calls)
        body = self.report("fz-04-recovery")
        self.assertEqual(body["boot_entry"], "B3")
        ids = {result["id"] for result in body["results"]}
        for want in ("recovery-console", "recovery-usb", "disk", "recovery-poweroff"):
            self.assertIn(want, ids)
        usb = [r for r in body["results"] if r["id"] == "recovery-usb"][0]
        self.assertEqual(usb["status"], "pass")

    def test_recovery_fails_when_the_stick_is_not_mounted(self):
        proc = self.run_wrapper(BIN / "fz-04-recovery", ["--report-dir", str(self.out)], FZ_FAKE_UNMOUNTED="1")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        usb = [r for r in self.report("fz-04-recovery")["results"] if r["id"] == "recovery-usb"][0]
        self.assertEqual(usb["status"], "fail")
        self.assertIn("nothing is mounted", usb["detail"])


class LoadGate05Wiring(unittest.TestCase):
    def test_the_image_installs_the_gate_with_mode_755(self):
        build = (ROOT / "builder/public-image/build-root.sh").read_text()
        install = next(line for line in build.splitlines() if line.startswith("for f in "))
        modes = next(line for line in build.splitlines() if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/bin/fz-05-load ", install)
        self.assertRegex(modes, r"usr/local/bin/fz-05-load[|)]")
        self.assertTrue((BIN / "fz-05-load").is_file())

    def test_fz_help_lists_the_gate(self):
        self.assertIn("have fz-05-load ", (BIN / "fz-help").read_text())

    def test_04_all_keeps_its_abort_100_thermal_guard_test(self):
        all_tool = (BIN / "fz-04-all").read_text(encoding="utf-8")
        self.assertIn("DEFAULT_ABORT_C = 100.0", all_tool)
        self.assertIn("DEFAULT_MINUTES = 10.0", all_tool)
        # the 0.5 gate is opt-in only: the plain load still uses the 0.4 wrapper and its 100 C abort
        self.assertIn('parser.add_argument("--gate05"', all_tool)
        self.assertIn("implies --load", all_tool)
        self.assertIn('elif state.get("gate05"):', all_tool)


if __name__ == "__main__":
    unittest.main()
