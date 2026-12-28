"""Tests for fz-wine-probe; they need neither Wine nor bubblewrap."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
PROBE = OVERLAY / "usr/local/bin/fz-wine-probe"
TABLE = OVERLAY / "usr/share/fz-wine-probe/programs.tsv"
DOC = ROOT / "docs/WINE-PROBE.md"
COLUMNS = ("id", "name", "arch", "version", "filename", "url", "licence", "sha256",
           "install_args", "start", "check")


def load():
    loader = importlib.machinery.SourceFileLoader("fz_wine_probe", str(PROBE))
    spec = importlib.util.spec_from_loader("fz_wine_probe", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


FAKE = r'''
import json, os, sys, time

argv = sys.argv[1:]
with open(os.environ["FZ_FAKE_LOG"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(argv) + "\n")
if os.environ.get("FZ_FAKE_MARKER"):
    with open(os.environ["FZ_FAKE_MARKER"], "a", encoding="utf-8") as fh:
        fh.write("called\n")
if "--dry-run" in argv:
    print(json.dumps({"prefix": os.environ["FZ_FAKE_PREFIX"]}))
    sys.exit(0)

prefix = os.environ["FZ_FAKE_PREFIX"]
home = os.environ.get("HOME", "")
install_dir = os.path.realpath(os.environ["FZ_FAKE_INSTALL_DIR"])
file_arg = None
is_install = False
for arg in argv:
    real = os.path.abspath(arg)
    if real == install_dir or real.startswith(install_dir + os.sep):
        file_arg, is_install = real, True
        break
if file_arg is None:
    for arg in argv:
        real = os.path.abspath(arg)
        if real == prefix or real.startswith(prefix + os.sep):
            file_arg = real
            break
if file_arg is None:
    file_arg = argv[-1] if argv else ""
logdir = os.path.join(home, ".local", "state", "fz-wine", "logs")
os.makedirs(logdir, exist_ok=True)
wine_log = os.path.join(logdir, "fake-%d.log" % time.time_ns())

def write_log(text):
    with open(wine_log, "w", encoding="utf-8") as fh:
        fh.write(text)

def record(code):
    runs = os.path.join(home, ".local", "state", "fz-wine", "runs.jsonl")
    os.makedirs(os.path.dirname(runs), exist_ok=True)
    with open(runs, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": "fake", "file": file_arg, "argv": argv, "prefix": prefix,
                             "wine": "fake", "sandbox": "fake", "exit": code, "seconds": 0.01,
                             "log": wine_log}) + "\n")

base = os.path.basename(file_arg).lower()
if is_install:
    if "hang" in base:
        time.sleep(30)
        sys.exit(0)
    if "crash" in base:
        write_log("installer crashed\n")
        record(139)
        sys.exit(139)
    if "badrc" in base:
        code = int(os.environ.get("FZ_FAKE_INSTALL_EXIT", "1"))
        write_log("installer bad exit\n")
        record(code)
        sys.exit(code)
    write_log("installer ok\n")
    create = os.environ.get("FZ_FAKE_CREATE", "")
    if create:
        target = os.path.join(prefix, "drive_c", *create.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as fh:
            fh.write(b"MZ")
    record(0)
    sys.exit(0)

mode = os.environ.get("FZ_FAKE_RUN_MODE", "version_ok")
if "hang" in base:
    time.sleep(30)
    sys.exit(0)
if mode == "crash":
    write_log("program crashed\n")
    record(139)
    sys.exit(139)
if mode == "version_ok":
    write_log(os.environ.get("FZ_FAKE_RUN_OUTPUT", "Tool version 1\n"))
    record(0)
    sys.exit(0)
if mode == "version_fail":
    write_log("no version text here\n")
    record(0)
    sys.exit(0)
if mode == "window_exit":
    write_log("closed early\n")
    record(0)
    sys.exit(0)
if mode == "window_nodrv":
    write_log("wine: nodrv_CreateWindow failed\n")
    record(0)
    time.sleep(30)
    sys.exit(0)
if mode == "window_stay":
    write_log("window stayed open\n")
    record(0)
    time.sleep(30)
    sys.exit(0)
sys.exit(0)
'''


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.bindir = root / "bin"
        self.installers = root / "installers"
        for path in (self.home, self.bindir, self.installers):
            path.mkdir()
        self.prefix = self.home / ".local/share/fz-wine/prefixes/tool-0123456789ab"
        script = self.bindir / "fz-wine-run"
        script.write_text("#!%s\n%s" % (sys.executable, FAKE), encoding="utf-8")
        script.chmod(0o755)
        self.fakelog = root / "fake.log"
        self.marker = root / "marker"
        self.table = root / "programs.tsv"
        self.out = root / "out"
        self.env = dict(os.environ)
        self.env.pop("DISPLAY", None)
        self.env.pop("WAYLAND_DISPLAY", None)
        self.env.update({
            "HOME": str(self.home), "PATH": str(self.bindir) + os.pathsep + "/usr/bin:/bin",
            "FZ_FAKE_LOG": str(self.fakelog), "FZ_FAKE_PREFIX": str(self.prefix),
            "FZ_FAKE_INSTALL_DIR": str(self.installers), "FZ_FAKE_MARKER": str(self.marker),
            "FZ_WINE_PROBE_TABLE": str(self.table), "FZ_FAKE_CREATE": "Program Files/Tool/tool.exe",
        })

    def tearDown(self):
        self.tmp.cleanup()

    def row(self, **overrides):
        base = {
            "id": "tool", "name": "Tool", "arch": "x64", "version": "1", "filename": "tool.exe",
            "url": "https://example.invalid/tool.exe", "licence": "MIT", "sha256": "-",
            "install_args": "-", "start": r"C:\Program Files\Tool\tool.exe",
            "check": "version:--version:Tool",
        }
        base.update(overrides)
        return tuple(base[key] for key in COLUMNS)

    def write_table(self, *rows):
        lines = ["# test table"] + ["\t".join(row) for row in rows]
        self.table.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    def installer(self, name, data=b"installer bytes"):
        path = self.installers / name
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def run_probe(self, *args, env=None, timeout=30):
        return subprocess.run([sys.executable, str(PROBE), *args], env=env or self.env,
                              capture_output=True, text=True, timeout=timeout)

    def results(self):
        return json.loads((self.out / "results.json").read_text(encoding="utf-8"))["results"]

    def called(self):
        return self.marker.exists() and self.marker.read_text(encoding="utf-8").strip() != ""


class TableRules(unittest.TestCase):
    def test_programs_tsv_has_15_free_probes_with_required_columns(self):
        raw = TABLE.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.endswith(b"\n"))
        programs = load().load_programs(str(TABLE))
        self.assertEqual(len(programs), 15)
        self.assertEqual(len({p["id"] for p in programs}), 15)
        by_id = {p["id"]: p for p in programs}
        required = {
            "7zip-arm64": "arm64", "7zip-x64": "x64", "7zip-x86": "x86",
            "sumatra-arm64": "arm64", "putty-arm64": "arm64", "notepadpp-arm64": "arm64",
            "python-arm64": "arm64", "vlc-arm64": "arm64", "libreoffice-arm64": "arm64",
        }
        for pid, arch in required.items():
            self.assertIn(pid, by_id)
            self.assertEqual(by_id[pid]["arch"], arch)
        self.assertIn("keepass2", by_id)
        for p in programs:
            for key in ("name", "arch", "version", "filename", "url", "licence", "install_args", "start"):
                self.assertTrue(p[key], (p["id"], key))
            self.assertTrue(p["url"].startswith("https://"), p["id"])
            self.assertRegex(p["sha256"], r"^([0-9a-f]{64}|-)$")
            self.assertTrue(p["start"].startswith("C:\\"), p["id"])
            self.assertTrue(p["check"].startswith(("window:", "version:")), p["id"])
        # hashes pinned by fz-accept stay the same; 7zip-x86 is the deliberate unpinned row
        self.assertEqual(by_id["7zip-arm64"]["sha256"],
                         "036a00d478ef81f4b4b85fb37b0f934d558341f3f51aa7d36d2a26454740e625")
        self.assertEqual(by_id["7zip-x64"]["sha256"],
                         "9b697f65ecc2d9b0152f5ee96d72dde522a7827690349d9307935dacf40f42ec")
        self.assertEqual(by_id["sumatra-arm64"]["sha256"],
                         "758e6e870ffeb87ea44f4424f47043578ca35462cf026f43f6ff9fd334b3d0fa")
        self.assertEqual(by_id["7zip-arm64"]["install_args"], "/S")
        self.assertEqual(by_id["sumatra-arm64"]["install_args"], "-install -silent")
        self.assertEqual(by_id["7zip-x86"]["sha256"], "-")

    def test_script_docs_and_table_rules(self):
        text = PROBE.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n# SPDX-License-Identifier: GPL-2.0-or-later\n"))
        self.assertNotIn("\r", text)
        self.assertNotIn("urllib", text)
        self.assertNotIn("requests", text)
        self.assertNotIn("curl", text)
        self.assertNotIn("wget", text)
        doc = DOC.read_text(encoding="utf-8")
        self.assertNotIn("\r", doc)
        self.assertLessEqual(len(doc.splitlines()), 80)
        self.assertIn("not yet run on the laptop", doc)
        self.assertIn("STARTED never claims", doc)

    def test_list_shows_all_15_ids_and_usage_is_two(self):
        r = subprocess.run([sys.executable, str(PROBE), "--list"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        for pid in ("7zip-arm64", "libreoffice-arm64", "winscp-x86"):
            self.assertIn(pid, r.stdout)
        self.assertEqual(len([ln for ln in r.stdout.splitlines() if ln.startswith("id\t")]), 1)
        r = subprocess.run([sys.executable, str(PROBE)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class Compare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def compare(self, old_statuses, new_statuses):
        old = Path(self.tmp.name) / "old.json"
        new = Path(self.tmp.name) / "new.json"
        old.write_text(json.dumps({"results": [{"id": k, "status": v} for k, v in old_statuses.items()]}))
        new.write_text(json.dumps([{"id": k, "status": v} for k, v in new_statuses.items()]))
        return subprocess.run([sys.executable, str(PROBE), "--compare", str(old), str(new)],
                              capture_output=True, text=True)

    def test_a_worse_status_exits_one_and_names_the_program(self):
        r = self.compare({"7zip-arm64": "ANSWERED"}, {"7zip-arm64": "FAIL"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("WORSE 7zip-arm64: ANSWERED -> FAIL", r.stdout)

    def test_the_same_table_exits_zero(self):
        r = self.compare({"a": "ANSWERED", "b": "STARTED", "c": "SKIP"},
                         {"a": "ANSWERED", "b": "STARTED", "c": "SKIP"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("0 worse", r.stdout)
        self.assertIn("3 same", r.stdout)

    def test_a_better_status_is_reported_and_exits_zero(self):
        r = self.compare({"a": "INSTALLED", "b": "FAIL"}, {"a": "ANSWERED", "b": "STARTED"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("BETTER a: INSTALLED -> ANSWERED", r.stdout)
        self.assertIn("BETTER b: FAIL -> STARTED", r.stdout)

    def test_a_program_missing_from_the_new_table_is_worse(self):
        r = self.compare({"a": "ANSWERED"}, {})
        self.assertEqual(r.returncode, 1)
        self.assertIn("WORSE a: ANSWERED -> missing", r.stdout)

    def test_compare_bad_file_is_reported_without_traceback(self):
        old = Path(self.tmp.name) / "old.json"
        old.write_text("not json")
        r = subprocess.run([sys.executable, str(PROBE), "--compare", str(old), str(old)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 5)
        self.assertIn("cannot read results", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


@unittest.skipIf(sys.platform == "win32", "the probe refuses root through geteuid")
class RootRefusal(unittest.TestCase):
    def test_root_is_refused_even_for_list(self):
        mod = load()
        with mock.patch.object(mod.os, "geteuid", lambda: 0):
            with self.assertRaises(SystemExit) as cm:
                mod.main(["--list"])
        self.assertEqual(cm.exception.code, 4)


@unittest.skipIf(sys.platform == "win32", "needs a POSIX fake fz-wine-run")
class ProbeCli(Fixture):
    def test_missing_file_is_skip_and_writes_both_tables(self):
        self.write_table(self.row(filename="missing.exe"))
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x["status"] for x in self.results()], ["SKIP"])
        self.assertIn("installer not found", self.results()[0]["detail"])
        self.assertFalse(self.called())
        tsv = (self.out / "results.tsv").read_text(encoding="utf-8")
        self.assertNotIn("\r", tsv)
        self.assertTrue(tsv.startswith("id\tname\tarch\tversion\tstatus\tseconds\texit_code\tlog\tdetail\n"))
        self.assertIn("\tSKIP\t", tsv)

    def test_wrong_hash_is_fail_and_the_installer_is_not_started(self):
        self.write_table(self.row(sha256="0" * 64))
        self.installer("tool.exe")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out))
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("sha256 mismatch", res["detail"])
        self.assertIn("not started", res["detail"])
        self.assertFalse(self.called())

    def test_unpinned_is_skipped_unless_allowed(self):
        self.write_table(self.row(sha256="-"))
        self.installer("tool.exe")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out))
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "SKIP")
        self.assertIn("hash not pinned", res["detail"])
        self.assertFalse(self.called())
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), "--allow-unpinned")
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "ANSWERED")
        self.assertIn("hash not pinned", res["detail"])
        self.assertTrue(self.called())

    def test_version_output_is_verified_and_log_is_kept(self):
        sha = self.installer("tool.exe")
        self.write_table(self.row(sha256=sha))
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out))
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "ANSWERED")
        self.assertEqual(res["exit_code"], 0)
        self.assertGreaterEqual(res["seconds"], 0)
        self.assertTrue(os.path.isfile(res["log"]))
        self.assertIn("Tool version 1", Path(res["log"]).read_text(encoding="utf-8"))
        self.assertIn("[ANSWERED]", r.stdout)
        tsv = (self.out / "results.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(tsv), 2)
        fields = tsv[1].split("\t")
        self.assertEqual(len(fields), 9)
        self.assertEqual(fields[0], "tool")
        self.assertEqual(fields[4], "ANSWERED")

    def test_started_is_reported_when_output_does_not_confirm(self):
        sha = self.installer("tool.exe")
        self.write_table(self.row(sha256=sha))
        env = dict(self.env, FZ_FAKE_RUN_MODE="version_fail")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "STARTED")
        self.assertIn("did not contain", res["detail"])

    def test_window_check_needs_a_display_and_can_see_a_window(self):
        sha = self.installer("tool.exe")
        self.write_table(self.row(sha256=sha, check="window:1"))
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out))
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "INSTALLED")
        self.assertIn("window not checked", res["detail"])
        env = dict(self.env, WAYLAND_DISPLAY="wayland-1", FZ_FAKE_RUN_MODE="window_stay")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "STAYED OPEN")
        self.assertEqual(res["exit_code"], 124)
        self.assertIn("stayed open 1 s", res["detail"])

    def test_window_check_fails_when_wine_reports_no_display_driver(self):
        sha = self.installer("tool.exe")
        self.write_table(self.row(sha256=sha, check="window:1"))
        env = dict(self.env, WAYLAND_DISPLAY="wayland-1", FZ_FAKE_RUN_MODE="window_nodrv")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()[0]
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("no usable display", res["detail"])

    def test_hang_and_crash_do_not_stop_the_following_programs(self):
        sha_hang = self.installer("a-hang.exe")
        sha_crash = self.installer("b-crash.exe")
        sha_ok = self.installer("c-ok.exe")
        self.write_table(
            self.row(id="hang", name="Hang", filename="a-hang.exe", sha256=sha_hang,
                     start=r"C:\Program Files\Hang\hang.exe"),
            self.row(id="crash", name="Crash", filename="b-crash.exe", sha256=sha_crash,
                     start=r"C:\Program Files\Crash\crash.exe"),
            self.row(id="ok", name="Okay", filename="c-ok.exe", sha256=sha_ok),
        )
        env = dict(self.env, FZ_WINE_PROBE_INSTALL_TIMEOUT="1")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), env=env, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()
        self.assertEqual([x["id"] for x in res], ["hang", "crash", "ok"])
        self.assertEqual([x["status"] for x in res], ["FAIL", "FAIL", "ANSWERED"])
        self.assertIn("timed out", res[0]["detail"])
        self.assertEqual(res[0]["exit_code"], 124)
        self.assertEqual(res[1]["exit_code"], 139)
        self.assertIn("installer exited 139", res[1]["detail"])

    def test_run_crash_is_fail_and_only_filters_rows(self):
        sha = self.installer("tool.exe")
        self.write_table(
            self.row(id="one", filename="one.exe", sha256=sha),
            self.row(id="two", filename="tool.exe", sha256=sha),
        )
        env = dict(self.env, FZ_FAKE_RUN_MODE="crash")
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out),
                           "--only", "two", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = self.results()
        self.assertEqual([x["id"] for x in res], ["two"])
        self.assertEqual(res[0]["status"], "FAIL")
        self.assertEqual(res[0]["exit_code"], 139)

    def test_unknown_only_id_and_missing_dir_are_usage_errors(self):
        self.write_table(self.row())
        r = self.run_probe("--dir", str(self.installers), "--out", str(self.out), "--only", "nope")
        self.assertEqual(r.returncode, 2)
        r = self.run_probe("--dir", str(self.installers / "nope"), "--out", str(self.out))
        self.assertEqual(r.returncode, 2)
