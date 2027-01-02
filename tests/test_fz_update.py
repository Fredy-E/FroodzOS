#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-update (0.6 signed updates): verification, slot writes, fallback state, doc and unit."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-update"
UNIT = ROOT / "builder/public-image/rootfs-overlay/etc/systemd/system/fz-update-mark-good.service"
PLACEHOLDER = ROOT / "builder/public-image/rootfs-overlay/etc/froodzos/update.pub"
BUILD = ROOT / "builder/public-image/build-root.sh"
DOC = ROOT / "docs/UPDATES-0.6.md"
DIAG = ROOT / "builder/public-image/rootfs-overlay/usr/local/lib/fz-diag"
if str(DIAG) not in sys.path:
    sys.path.insert(0, str(DIAG))
import fz_diag  # noqa: E402

OPENSSL = shutil.which("openssl")
VERSION = "0.5.0"
OLD_A = {"EFI/Linux/froodzos-next.efi": b"old-a-uki", "froodzos/aarch64/airootfs.sfs": b"old-a-root"}
OLD_B = {"EFI/Linux/froodzos-next.efi": b"old-b-uki", "froodzos/aarch64/airootfs.sfs": b"old-b-root"}
NEW_FILES = {"EFI/Linux/froodzos-next.efi": b"new-uki-data", "froodzos/aarch64/airootfs.sfs": b"new-root-data"}
DEFAULT_ROWS = (
    ("/dev/sdb", "", "", ""),
    ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
    ("/dev/sdb2", "/dev/sdb", "FROODZ_B", ""),
    ("/dev/sdb3", "/dev/sdb", "FROODZ_PERSIST", ""),
)


def lsblk_rows(rows):
    return "\n".join('NAME="%s" PKNAME="%s" LABEL="%s" UUID="%s"' % row for row in rows) + "\n"


def write_tree(root, files):
    for target, data in files.items():
        path = Path(root).joinpath(*target.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class SlotFixture:
    def __init__(self, root, active="a"):
        self.root = Path(root)
        self.slot_a = self.root / "slot_a"
        self.slot_b = self.root / "slot_b"
        self.active = active
        write_tree(self.slot_a, OLD_A)
        write_tree(self.slot_b, OLD_B)
        self.grubenv = self.slot_a / "boot" / "grub" / "grubenv"

    def env(self, pub=None, lsblk=None, version=VERSION, **extra):
        env = {key: value for key, value in os.environ.items() if not key.startswith("FZ_UPDATE_")}
        boot_dir = self.slot_a if self.active == "a" else self.slot_b
        boot_dev = "/dev/sdb1" if self.active == "a" else "/dev/sdb2"
        env.update({
            "PYTHONDONTWRITEBYTECODE": "1",
            "FZ_UPDATE_BOOTMNT": str(boot_dir),
            "FZ_UPDATE_LOCK": str(self.slot_a.parent / "update.lock"),
            "FZ_UPDATE_SLOT_A": str(self.slot_a),
            "FZ_UPDATE_SLOT_B": str(self.slot_b),
            "FZ_UPDATE_BOOT_DEV": boot_dev,
            "FZ_UPDATE_LSBLK_OUTPUT": lsblk if lsblk is not None else lsblk_rows(DEFAULT_ROWS),
            "FZ_UPDATE_VERSION": version,
            "FZ_UPDATE_PUB": str(pub if pub is not None else PLACEHOLDER),
        })
        env.update({key: str(value) for key, value in extra.items()})
        return env

    def set_grubenv(self, variables):
        self.grubenv.parent.mkdir(parents=True, exist_ok=True)
        self.grubenv.write_bytes(fz_diag.grubenv_encode(variables))

    def grubenv_vars(self):
        raw = self.grubenv.read_bytes()
        assert len(raw) == 1024
        result = fz_diag.grubenv_decode(raw)
        assert result is not None
        return result

    def old_files(self, slot):
        return OLD_A if slot == "a" else OLD_B

    def assert_slot_files(self, slot, expected):
        base = self.slot_a if slot == "a" else self.slot_b
        for target, data in expected.items():
            path = base.joinpath(*target.split("/"))
            assert path.read_bytes() == data, "slot %s file changed: %s" % (slot, target)

    def selected_slot(self):
        if not self.grubenv.exists():
            return "a"
        variables = self.grubenv_vars()
        trial = variables.get("fz_try", "")
        if trial in ("a", "b"):
            return trial
        good = variables.get("fz_slot", "")
        return good if good in ("a", "b") else "a"


def run_tool(env, *args):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *args], capture_output=True, text=True,
                          timeout=90, env=env)


def generate_keypair(directory, stem):
    key = Path(directory) / (stem + ".key")
    pub = Path(directory) / (stem + ".pub")
    subprocess.run([OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                   check=True, capture_output=True, timeout=60)
    subprocess.run([OPENSSL, "pkey", "-in", str(key), "-pubout", "-out", str(pub)],
                   check=True, capture_output=True, timeout=60)
    return key, pub


def sign_manifest(key, manifest_path, sig_path):
    subprocess.run([OPENSSL, "pkeyutl", "-sign", "-inkey", str(key), "-rawin",
                    "-in", str(manifest_path), "-out", str(sig_path)],
                   check=True, capture_output=True, timeout=60)


def build_update(folder, files=None, version="0.6.0", build_id="build-2", min_version="0.4.0",
                 key=None, manifest_doc=None, sign=True):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = NEW_FILES if files is None else files
    if manifest_doc is None:
        entries = [{"target": target, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                   for target, data in files.items()]
        manifest_doc = {"version": version, "build_id": build_id, "min_version": min_version,
                        "files": entries}
    manifest = folder / "manifest.json"
    manifest.write_bytes((json.dumps(manifest_doc, sort_keys=True, indent=1) + "\n").encode("ascii"))
    write_tree(folder, files)
    if sign:
        assert key is not None
        sign_manifest(key, manifest, folder / "manifest.sig")
    return folder


class SpaceCheck(unittest.TestCase):
    def test_room_of_the_old_copy_counts_and_a_too_small_slot_is_refused_before_any_change(self):
        from importlib.machinery import SourceFileLoader
        from importlib.util import module_from_spec, spec_from_loader
        loader = SourceFileLoader("fz_update_space", str(SCRIPT))
        module = module_from_spec(spec_from_loader("fz_update_space", loader))
        loader.exec_module(module)
        with tempfile.TemporaryDirectory(prefix="fz-update-space-") as tmp:
            write_tree(Path(tmp), {"froodzos/aarch64/airootfs.sfs": b"x" * 1000})
            manifest = {"files": [{"size": 900}, {"size": 100}]}
            usage = module.shutil.disk_usage(tmp)
            real, module.shutil.disk_usage = module.shutil.disk_usage, lambda _p: usage._replace(free=module.SPACE_MARGIN)
            try:
                module.check_space(tmp, manifest)
                manifest["files"].append({"size": 1})
                with self.assertRaises(module.UpdateError):
                    module.check_space(tmp, manifest)
            finally:
                module.shutil.disk_usage = real
            self.assertTrue((Path(tmp) / "froodzos/aarch64/airootfs.sfs").is_file())


class DocAndUnit(unittest.TestCase):
    def test_doc_is_short_ascii_lf_and_documents_the_power_cut_table(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode("ascii")
        self.assertLessEqual(len(text.splitlines()), 150)
        for needle in ("fz_slot", "fz_try", "FROODZ_B", "KESTREL_A64", "manifest.sig",
                       "Ed25519", "/etc/froodzos/update.pub", "no update key in this image",
                       "FROODZ_PERSIST", "slot record", "mark-good", "power fails", "| 1 |"):
            self.assertIn(needle, text)

    def test_unit_runs_after_desktop_plus_60s_and_is_not_enabled_by_build(self):
        unit = UNIT.read_text(encoding="ascii")
        self.assertIn("Type=exec\n", unit)
        self.assertNotRegex(unit, r"(?m)^After=")        # After=graphical.target would be a loop
        self.assertIn("ExecStart=/usr/local/sbin/fz-update mark-good --wait-desktop 900\n", unit)
        build = BUILD.read_text(encoding="utf-8")
        self.assertIn("etc/froodzos/update.pub usr/local/sbin/fz-update "
                      "etc/systemd/system/fz-update-mark-good.service", build)
        self.assertIn("usr/local/sbin/fz-update|", build)
        self.assertNotIn("multi-user.target.wants/fz-update-mark-good.service", build)

    def test_placeholder_key_is_marked_and_refuses_before_openssl(self):
        text = PLACEHOLDER.read_text(encoding="ascii")
        self.assertIn("no update key in this image", text)
        with tempfile.TemporaryDirectory(prefix="fz-update-key-") as tmp:
            fixture = SlotFixture(tmp)
            update = Path(tmp) / "upd"
            update.mkdir()
            (update / "manifest.json").write_bytes(b"{}\n")
            result = run_tool(fixture.env(), "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("no update key in this image", result.stderr)

    def test_status_works_on_a_single_slot_stick_and_shows_missing_b(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-status-") as tmp:
            fixture = SlotFixture(tmp)
            rows = (("/dev/sdb", "", "", ""), ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""))
            result = run_tool(fixture.env(lsblk=lsblk_rows(rows)), "status")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("running slot: a", result.stdout)
            self.assertIn("known-good slot (fz_slot): a", result.stdout)
            self.assertIn("one-shot slot (fz_try): none", result.stdout)
            self.assertIn("slot b: missing", result.stdout)
            self.assertIn("no update key in this image", result.stdout)


class MarkGoodAndRollback(unittest.TestCase):
    def test_mark_good_only_marks_a_tried_running_slot(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-good-") as tmp:
            fixture = SlotFixture(tmp, active="a")
            fixture.set_grubenv({"fz_slot": "a", "next_entry": "fz_windows"})
            before = fixture.grubenv.read_bytes()
            result = run_tool(fixture.env(), "mark-good")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(before, fixture.grubenv.read_bytes())
            self.assertEqual("a", fixture.selected_slot())

        with tempfile.TemporaryDirectory(prefix="fz-update-good-b-") as tmp:
            fixture = SlotFixture(tmp, active="b")
            fixture.set_grubenv({"fz_slot": "a", "next_entry": "fz_windows"})
            result = run_tool(fixture.env(), "mark-good")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(1024, fixture.grubenv.stat().st_size)
            variables = fixture.grubenv_vars()
            self.assertEqual("b", variables.get("fz_slot"))
            self.assertEqual("fz_windows", variables.get("next_entry"))

    def test_mark_good_marks_running_tried_slot_a_when_b_was_known_good(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-good-a-") as tmp:
            fixture = SlotFixture(tmp, active="a")
            fixture.set_grubenv({"fz_slot": "b", "fz_try": ""})
            result = run_tool(fixture.env(), "mark-good")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(1024, fixture.grubenv.stat().st_size)
            self.assertEqual("a", fixture.grubenv_vars().get("fz_slot"))

    def test_mark_good_does_not_mark_a_different_slot_in_fz_try(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-good-try-") as tmp:
            fixture = SlotFixture(tmp, active="a")
            fixture.set_grubenv({"fz_slot": "a", "fz_try": "b"})
            before = fixture.grubenv.read_bytes()
            result = run_tool(fixture.env(), "mark-good")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(before, fixture.grubenv.read_bytes())

    def test_rollback_needs_yes_and_stages_the_other_slot(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-rollback-") as tmp:
            fixture = SlotFixture(tmp, active="a")
            fixture.set_grubenv({"fz_slot": "a", "next_entry": "fz_windows"})
            before = fixture.grubenv.read_bytes()
            result = run_tool(fixture.env(), "rollback")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("--yes", result.stderr)
            self.assertEqual(before, fixture.grubenv.read_bytes())
            result = run_tool(fixture.env(), "rollback", "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(1024, fixture.grubenv.stat().st_size)
            variables = fixture.grubenv_vars()
            self.assertEqual("b", variables.get("fz_try"))
            self.assertEqual("a", variables.get("fz_slot"))
            self.assertEqual("fz_windows", variables.get("next_entry"))

    def test_rollback_refuses_when_the_other_slot_has_no_system(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-rollback-empty-") as tmp:
            fixture = SlotFixture(tmp, active="a")
            shutil.rmtree(fixture.slot_b)
            (fixture.slot_b / "EFI/Linux").mkdir(parents=True)
            result = run_tool(fixture.env(), "rollback", "--yes")
            self.assertNotEqual(0, result.returncode)
            self.assertFalse(fixture.grubenv.exists())


@unittest.skipUnless(OPENSSL, "openssl not installed; signature tests skipped")
class UpdateHistory(unittest.TestCase):
    """mark-good and rollback need no signing key; apply is covered in the signed tests and the emulator check."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-update-history-")
        self.addCleanup(self.tmp.cleanup)
        self.fx = SlotFixture(self.tmp.name)
        self.path = self.fx.slot_a / "Logs" / "update-history.jsonl"

    def call(self, active, boot, *args):
        self.fx.active = active
        return run_tool(self.fx.env(FZ_UPDATE_BOOT_ID=boot, FZ_UPDATE_KERNEL="7.3.10-" + active), *args)

    def lines(self):
        return [json.loads(line) for line in self.path.read_text(encoding="ascii").splitlines()] if self.path.exists() else []

    def test_one_history_on_slot_a_whichever_copy_runs(self):
        self.fx.set_grubenv({"fz_slot": "a"})
        self.assertEqual(0, self.call("b", "boot2", "mark-good").returncode)
        self.assertEqual(0, self.call("b", "boot2", "rollback", "--yes").returncode)
        self.assertEqual(0, self.call("a", "boot3", "mark-good").returncode)
        self.assertEqual([("mark-good", "b", "b", "boot2"), ("rollback", "b", "a", "boot2"), ("mark-good", "a", "a", "boot3")],
                         [(x["action"], x["running_slot"], x["target_slot"], x["boot_id"]) for x in self.lines()])
        self.assertFalse((self.fx.slot_b / "Logs").exists())
        self.assertEqual({"format", "utc", "action", "result", "boot_id", "running_slot", "target_slot", "running_kernel"},
                         set(self.lines()[0]))

    def test_an_ordinary_start_writes_nothing(self):
        self.fx.set_grubenv({"fz_slot": "a"})
        self.assertEqual(0, self.call("a", "boot1", "mark-good").returncode)
        self.assertFalse(self.path.exists())

    def test_the_start_after_a_staged_copy_is_noted_once_even_when_the_old_copy_came_up(self):
        self.fx.set_grubenv({"fz_slot": "a"})
        self.assertEqual(0, self.call("a", "boot1", "rollback", "--yes").returncode)
        for boot in ("boot2", "boot3"):
            self.assertEqual(0, self.call("a", boot, "mark-good").returncode)
        self.assertEqual([("rollback", "b"), ("mark-good", "a")], [(x["action"], x["target_slot"]) for x in self.lines()])

    def test_a_failed_rollback_is_noted_and_still_fails(self):
        self.fx.set_grubenv({"fz_slot": "a"})
        shutil.rmtree(self.fx.slot_b)
        self.fx.slot_b.mkdir()
        self.assertNotEqual(0, self.call("a", "boot1", "rollback", "--yes").returncode)
        self.assertEqual(["failed"], [x["result"] for x in self.lines()])

    def test_a_history_that_cannot_be_written_warns_and_changes_nothing_else(self):
        for block in ("full", "folder", "file instead of Logs", "link"):
            with self.subTest(block):
                shutil.rmtree(self.fx.slot_a / "Logs", ignore_errors=True)
                (self.fx.slot_a / "Logs").unlink(missing_ok=True)
                outside = self.fx.root / "outside"
                outside.write_bytes(b"keep")
                if block == "file instead of Logs":
                    (self.fx.slot_a / "Logs").write_bytes(b"x")
                else:
                    self.path.parent.mkdir()
                if block == "full":
                    self.path.write_bytes(b"y\n" * (512 * 1024))
                elif block == "folder":
                    self.path.mkdir()
                elif block == "link":
                    try:
                        os.symlink(outside, self.path)
                    except (OSError, NotImplementedError):
                        continue
                self.fx.set_grubenv({"fz_slot": "a"})
                result = self.call("b", "boot2", "mark-good")
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("b", self.fx.grubenv_vars()["fz_slot"])
                self.assertEqual(1, result.stderr.count("history not written"))
                self.assertEqual(b"keep", outside.read_bytes())


class WaitForDesktop(unittest.TestCase):
    def setUp(self):
        loader = importlib.machinery.SourceFileLoader("fz_update_tool", str(SCRIPT))
        spec = importlib.util.spec_from_loader("fz_update_tool", loader)
        self.tool = importlib.util.module_from_spec(spec)
        loader.exec_module(self.tool)
        self.clock = 0

    def wait(self, running, limit=300):
        self.clock = 0

        def sleep(seconds):
            self.clock += seconds
        return self.tool.wait_for_desktop(limit, 60, lambda: running(self.clock), lambda: self.clock, sleep)

    def test_only_a_minute_without_a_gap_counts(self):
        self.assertTrue(self.wait(lambda t: t >= 40))
        self.assertGreaterEqual(self.clock, 100)
        self.assertFalse(self.wait(lambda t: False))
        self.assertFalse(self.wait(lambda t: t % 50 != 0))        # a desktop that crashes every 50 seconds
        self.assertFalse(self.wait(lambda t: t >= 270))

    def test_both_programs_must_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            for pid, name in (("10", "kwin_wayland"), ("11", "sddm")):
                Path(tmp, pid).mkdir()
                Path(tmp, pid, "comm").write_text(name + "\n")
            self.assertFalse(self.tool.desktop_running(tmp))
            Path(tmp, "12").mkdir()
            Path(tmp, "12", "comm").write_text("plasmashell\n")
            self.assertTrue(self.tool.desktop_running(tmp))


class OneChangeAtATime(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "file locks need Linux")
    def test_a_second_change_waits_and_gives_up_only_after_the_limit(self):
        import fcntl
        with tempfile.TemporaryDirectory(prefix="fz-update-lock-") as tmp:
            fx = SlotFixture(tmp)
            fx.set_grubenv({"fz_slot": "a"})
            fx.active = "b"
            env = fx.env()
            with open(env["FZ_UPDATE_LOCK"], "a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                waiting = subprocess.Popen([sys.executable, "-B", str(SCRIPT), "mark-good"], env=env,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                with self.assertRaises(subprocess.TimeoutExpired):
                    waiting.wait(timeout=3)
                self.assertEqual("a", fx.grubenv_vars()["fz_slot"])
            out, _ = waiting.communicate(timeout=30)
            self.assertEqual(0, waiting.returncode, out)
            self.assertEqual("b", fx.grubenv_vars()["fz_slot"])


class OpensslUpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._keys = tempfile.TemporaryDirectory(prefix="fz-update-keys-")
        cls.addClassCleanup(cls._keys.cleanup)
        cls.key, cls.pub = generate_keypair(cls._keys.name, "good")
        cls.bad_key, cls.bad_pub = generate_keypair(cls._keys.name, "bad")

    def test_good_update_verifies_applies_to_unused_slot_and_keeps_old_slot(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-good-") as tmp:
            fixture = SlotFixture(tmp)
            fixture.set_grubenv({"fz_slot": "a", "next_entry": "fz_windows"})
            update = build_update(Path(tmp) / "upd", key=self.key)
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("verified", result.stdout)
            fixture.assert_slot_files("a", OLD_A)
            fixture.assert_slot_files("b", OLD_B)
            self.assertFalse(fixture.grubenv.read_bytes().endswith(b"fz_try=b\n"))
            result = run_tool(env, "apply", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("--yes", result.stderr)
            fixture.assert_slot_files("b", OLD_B)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            fixture.assert_slot_files("a", OLD_A)
            fixture.assert_slot_files("b", NEW_FILES)
            record = json.loads((fixture.slot_b / "fz-slot.json").read_text(encoding="ascii"))
            self.assertEqual("b", record["slot"])
            self.assertEqual("0.6.0", record["version"])
            self.assertEqual("build-2", record["build_id"])
            self.assertEqual(1024, fixture.grubenv.stat().st_size)
            variables = fixture.grubenv_vars()
            self.assertEqual("a", variables.get("fz_slot"))
            self.assertEqual("b", variables.get("fz_try"))
            self.assertEqual("fz_windows", variables.get("next_entry"))
            history = (fixture.slot_a / "Logs/update-history.jsonl").read_text(encoding="ascii").splitlines()
            self.assertEqual([("apply", "ok", "a", "b", "0.6.0", "build-2")],
                             [tuple(json.loads(x)[k] for k in ("action", "result", "running_slot", "target_slot", "version", "build_id"))
                              for x in history])

    def test_apply_replaces_the_unused_copy_and_touches_nothing_else_there(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-replace-") as tmp:
            fixture = SlotFixture(tmp)
            write_tree(fixture.slot_b, {"EFI/Linux/froodzos-old-kernel.efi": b"old", "froodzos/aarch64/airootfs.sfs.fz-tmp": b"cut",
                                        "EFI/BOOT/BOOTAA64.EFI": b"loader", "boot/grub/grub.cfg": b"menu"})
            update = build_update(Path(tmp) / "upd", key=self.key)
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            fixture.assert_slot_files("b", dict(NEW_FILES, **{"EFI/BOOT/BOOTAA64.EFI": b"loader", "boot/grub/grub.cfg": b"menu"}))
            left = sorted(p.relative_to(fixture.slot_b).as_posix() for folder in ("EFI/Linux", "froodzos")
                          for p in (fixture.slot_b / folder).rglob("*") if p.is_file())
            self.assertEqual(sorted(NEW_FILES), left)
            fixture.assert_slot_files("a", OLD_A)

    def test_update_folder_inside_the_replaced_copy_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-inside-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(fixture.slot_b / "froodzos" / "upd", key=self.key)
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("copy it elsewhere", result.stderr)
            fixture.assert_slot_files("b", OLD_B)

    def test_wrong_key_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-wrongkey-") as tmp:
            fixture = SlotFixture(tmp)
            fixture.set_grubenv({"fz_slot": "a"})
            before = fixture.grubenv.read_bytes()
            update = build_update(Path(tmp) / "upd", key=self.bad_key)
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("signature", result.stderr)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            fixture.assert_slot_files("b", OLD_B)
            self.assertEqual(before, fixture.grubenv.read_bytes())

    def test_changed_manifest_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-manifest-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", key=self.key)
            with open(update / "manifest.json", "ab") as handle:
                handle.write(b" ")
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("signature", result.stderr)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            fixture.assert_slot_files("b", OLD_B)
            self.assertFalse(fixture.grubenv.exists())

    def test_changed_file_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-changed-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", key=self.key)
            target = update / "EFI" / "Linux" / "froodzos-next.efi"
            target.write_bytes(b"new-uki-datX")
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("SHA-256", result.stderr)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            fixture.assert_slot_files("b", OLD_B)
            self.assertFalse(fixture.grubenv.exists())

    def test_missing_file_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-missing-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", key=self.key)
            (update / "froodzos" / "aarch64" / "airootfs.sfs").unlink()
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("missing", result.stderr)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            fixture.assert_slot_files("b", OLD_B)
            self.assertFalse(fixture.grubenv.exists())

    def test_unsigned_update_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-unsigned-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", key=self.key, sign=False)
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("unsigned", result.stderr)
            fixture.assert_slot_files("b", OLD_B)

    def test_older_version_refused_unless_allow_older(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-older-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", version="0.4.0", min_version="0.3.0", key=self.key)
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update))
            self.assertNotEqual(0, result.returncode)
            self.assertIn("older", result.stderr)
            result = run_tool(env, "verify", str(update), "--allow-older")
            self.assertEqual(0, result.returncode, result.stderr)
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            fixture.assert_slot_files("b", OLD_B)
            result = run_tool(env, "apply", str(update), "--yes", "--allow-older")
            self.assertEqual(0, result.returncode, result.stderr)
            fixture.assert_slot_files("b", NEW_FILES)
            self.assertEqual("b", fixture.grubenv_vars().get("fz_try"))

    def test_minimum_allowed_version_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-min-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", version="0.6.0", min_version="0.6.0", key=self.key)
            env = fixture.env(pub=self.pub)
            result = run_tool(env, "verify", str(update), "--allow-older")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("minimum", result.stderr)
            fixture.assert_slot_files("b", OLD_B)

    def test_manifest_path_tricks_duplicates_and_size_limits_refused(self):
        cases = [
            ("parent", {"target": "../escape"}),
            ("absolute", {"target": "/etc/passwd"}),
            ("deep-sum", {"target": "EFI/Linux/../../boot/grub/grub.cfg"}),
            ("dotdot", {"target": "EFI/Linux/../boot/grub/grub.cfg"}),
            ("boot-folder", {"target": "boot/grub/grub.cfg"}),
            ("escape-folder", {"target": "froodzos/../boot/grub/grub.cfg"}),
            ("backslash", {"target": "EFI\\Linux\\x.efi"}),
            ("drive", {"target": "C:/x.efi"}),
            ("trailing", {"target": "EFI/Linux/"}),
            ("huge-size", {"target": "EFI/Linux/x.efi", "size": 4294967296,
                           "sha256": "0" * 64}),
        ]
        with tempfile.TemporaryDirectory(prefix="fz-update-paths-") as tmp:
            for name, entry in cases:
                with self.subTest(case=name):
                    root = Path(tmp) / name
                    fixture = SlotFixture(root)
                    entry = dict(entry)
                    entry.setdefault("size", 1)
                    entry.setdefault("sha256", "0" * 64)
                    doc = {"version": "0.6.0", "build_id": "b2", "min_version": "0.4.0",
                           "files": [entry]}
                    update = build_update(root / "upd", files={}, key=self.key, manifest_doc=doc)
                    result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
                    self.assertNotEqual(0, result.returncode, name)
                    fixture.assert_slot_files("b", OLD_B)
                    self.assertFalse(fixture.grubenv.exists())
                    self.assertFalse((fixture.root / "escape").exists())
                    self.assertFalse((fixture.root / "boot").exists())
            for name, targets in (("duplicate", ["EFI/Linux/x.efi", "EFI/Linux/x.efi"]),
                                  ("case-duplicate", ["EFI/Linux/x.efi", "EFI/Linux/X.EFI"])):
                with self.subTest(case=name):
                    root = Path(tmp) / name
                    fixture = SlotFixture(root)
                    files = [{"target": target, "size": 1, "sha256": "0" * 64} for target in targets]
                    doc = {"version": "0.6.0", "build_id": "b2", "min_version": "0.4.0", "files": files}
                    update = build_update(root / "upd", files={}, key=self.key, manifest_doc=doc)
                    result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
                    self.assertNotEqual(0, result.returncode, name)
                    self.assertIn("duplicate", result.stderr)
                    fixture.assert_slot_files("b", OLD_B)

    def test_wrong_disk_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-wrongdisk-") as tmp:
            fixture = SlotFixture(tmp)
            fixture.set_grubenv({"fz_slot": "a"})
            before = fixture.grubenv.read_bytes()
            update = build_update(Path(tmp) / "upd", key=self.key)
            rows = (
                ("/dev/sdb", "", "", ""),
                ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
                ("/dev/sdc", "", "", ""),
                ("/dev/sdc1", "/dev/sdc", "FROODZ_B", ""),
            )
            result = run_tool(fixture.env(pub=self.pub, lsblk=lsblk_rows(rows)),
                              "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("another disk", result.stderr)
            fixture.assert_slot_files("b", OLD_B)
            self.assertEqual(before, fixture.grubenv.read_bytes())

    def test_wrong_label_refused(self):
        for bogus in ("FROODZ_BX", "froodz_b", "FROODZ_B "):
            with self.subTest(label=bogus):
                with tempfile.TemporaryDirectory(prefix="fz-update-wronglabel-") as tmp:
                    fixture = SlotFixture(tmp)
                    update = build_update(Path(tmp) / "upd", key=self.key)
                    rows = (
                        ("/dev/sdb", "", "", ""),
                        ("/dev/sdb1", "/dev/sdb", "KESTREL_A64", ""),
                        ("/dev/sdb2", "/dev/sdb", bogus, ""),
                    )
                    result = run_tool(fixture.env(pub=self.pub, lsblk=lsblk_rows(rows)),
                                      "apply", str(update), "--yes")
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn("exact label FROODZ_B", result.stderr)
                    fixture.assert_slot_files("b", OLD_B)
                    self.assertFalse(fixture.grubenv.exists())

    def test_internal_disk_refused_even_with_exact_label(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-internal-") as tmp:
            fixture = SlotFixture(tmp)
            update = build_update(Path(tmp) / "upd", key=self.key)
            rows = (
                ("/dev/nvme0n1", "", "", ""),
                ("/dev/nvme0n1p1", "/dev/nvme0n1", "KESTREL_A64", ""),
                ("/dev/nvme0n1p2", "/dev/nvme0n1", "FROODZ_B", ""),
            )
            env = fixture.env(pub=self.pub, lsblk=lsblk_rows(rows),
                              FZ_UPDATE_BOOT_DEV="/dev/nvme0n1p1")
            result = run_tool(env, "apply", str(update), "--yes")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("internal disk", result.stderr)
            fixture.assert_slot_files("b", OLD_B)
            self.assertFalse(fixture.grubenv.exists())

    def test_slot_in_use_is_never_written(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-inuse-") as tmp:
            fixture = SlotFixture(tmp, active="b")
            fixture.set_grubenv({"fz_slot": "b"})
            update = build_update(Path(tmp) / "upd", key=self.key)
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            fixture.assert_slot_files("b", OLD_B)
            fixture.assert_slot_files("a", NEW_FILES)
            self.assertEqual(1024, fixture.grubenv.stat().st_size)
            variables = fixture.grubenv_vars()
            self.assertEqual("b", variables.get("fz_slot"))
            self.assertEqual("a", variables.get("fz_try"))

    def test_a_running_trial_never_overwrites_the_known_good_copy(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-trial-") as tmp:
            fixture = SlotFixture(tmp, active="b")
            fixture.set_grubenv({"fz_slot": "a"})
            update = build_update(Path(tmp) / "upd", key=self.key)
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertEqual(1, result.returncode)
            self.assertIn("still on trial", result.stderr)
            fixture.assert_slot_files("a", OLD_A)
            self.assertEqual({"fz_slot": "a"}, fixture.grubenv_vars())
            fixture.set_grubenv({"fz_slot": "b"})
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            fixture.assert_slot_files("a", NEW_FILES)
            fixture.assert_slot_files("b", OLD_B)

    def test_half_a_system_is_refused(self):
        for left_out in NEW_FILES:
            with self.subTest(left_out=left_out), tempfile.TemporaryDirectory(prefix="fz-update-half-") as tmp:
                fixture = SlotFixture(tmp)
                files = {target: data for target, data in NEW_FILES.items() if target != left_out}
                update = build_update(Path(tmp) / "upd", files=files, key=self.key)
                result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
                self.assertEqual(1, result.returncode)
                self.assertIn("not a complete system", result.stderr)
                fixture.assert_slot_files("b", OLD_B)

    def test_unmarked_trial_falls_back_to_the_old_slot_when_try_is_cleared(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-fallback-") as tmp:
            fixture = SlotFixture(tmp)
            fixture.set_grubenv({"fz_slot": "a"})
            update = build_update(Path(tmp) / "upd", key=self.key)
            result = run_tool(fixture.env(pub=self.pub), "apply", str(update), "--yes")
            self.assertEqual(0, result.returncode, result.stderr)
            variables = fixture.grubenv_vars()
            self.assertEqual("b", variables.get("fz_try"))
            fixture.set_grubenv({"fz_slot": variables["fz_slot"], "fz_try": ""})
            self.assertEqual("a", fixture.selected_slot())
            fixture.assert_slot_files("a", OLD_A)
            result = run_tool(fixture.env(pub=self.pub), "mark-good")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("a", fixture.grubenv_vars().get("fz_slot"))

    def test_power_cut_at_every_write_step_keeps_old_slot_selected_and_intact(self):
        with tempfile.TemporaryDirectory(prefix="fz-update-crash-") as keys_tmp:
            update = build_update(Path(keys_tmp) / "upd", key=self.key)
            for start in ({"fz_slot": "a"}, {"fz_slot": "a", "fz_try": "b"}, {}):   # also with a leftover trial
                with self.subTest(start=start):
                    self.cut_everywhere(update, start)

    def cut_everywhere(self, update, start):
            stopped = 0
            succeeded = False
            for step in range(1, 80):
                with tempfile.TemporaryDirectory(prefix="fz-update-crash-case-") as tmp:
                    fixture = SlotFixture(tmp)
                    fixture.set_grubenv(dict(start, next_entry="fz_windows"))
                    (fixture.slot_b / "fz-slot.json").write_text("{}")
                    env = fixture.env(pub=self.pub, FZ_UPDATE_STOP_AFTER=step)
                    result = run_tool(env, "apply", str(update), "--yes")
                    fixture.assert_slot_files("a", OLD_A)
                    if result.returncode == 97:
                        stopped += 1
                        self.assertEqual("fz_windows", fixture.grubenv_vars().get("next_entry"))
                        if fixture.selected_slot() == "b":          # only ever a complete copy: the old or the new one
                            whole = NEW_FILES if (fixture.slot_b / "fz-slot.json").exists() and \
                                (fixture.slot_b / "fz-slot.json").stat().st_size > 2 else OLD_B
                            fixture.assert_slot_files("b", whole)
                    elif result.returncode == 0:
                        succeeded = True
                        self.assertGreater(step, 1)
                        self.assertEqual("b", fixture.selected_slot())
                        fixture.assert_slot_files("b", NEW_FILES)
                        break
                    else:
                        self.fail("step %d unexpected exit %d: %s" % (step, result.returncode, result.stderr))
            self.assertTrue(succeeded, "apply never completed after the stop steps")
            self.assertGreaterEqual(stopped, 8)


if __name__ == "__main__":
    unittest.main()
