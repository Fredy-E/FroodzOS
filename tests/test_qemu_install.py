#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""qemu-install.py: markers and disk arguments from canned text (no emulator, no disks)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "builder/public-image/qemu-install.py"
spec = importlib.util.spec_from_file_location("qemu_install", SCRIPT)
MOD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MOD)

S1 = (
    "login: \n"
    "LIST_BEGIN\n"
    "REFUSED /dev/sda: disk the system runs from\n"
    "ALLOWED /dev/sdb QEMU HARDDISK 25769803776 bytes\n"
    "LIST_END\n"
    "LIST_RC=0_END\n"
    "WRONG_RC=1_END\n"
    "WRONGMSG_RC=0_END\n"
    "ZERO_RC=0_END\n"
    "PLAN_RC=0_END\n"
    "INSTALL_RC=0_END\n"
    "MACHINEID_SAVED=0_END\n"
    "===SEND===\n"
)
S2 = (
    "login: \n"
    "BOOTARCH=archisolabel=KESTREL_A64_END\n"
    "PARTS_COUNT=3_END\n"
    "LABEL_KESTREL_A64=1_END\n"
    "LABEL_FROODZ_B=1_END\n"
    "LABEL_FROODZ_PERSIST=1_END\n"
    "MACHINEID_RESULT=different_END\n"
    "===S2END===\n"
)
S3 = "EFI stub: no boot loader\n"
GOOD = {"s1": S1, "s2": S2, "s3": S3}
REASONS = {"s1": "powered-off", "s2": "powered-off", "s3": "deadline"}


class MarkerTests(unittest.TestCase):
    def test_a_good_run_passes_every_marker(self):
        markers = MOD.evaluate(GOOD, REASONS)
        self.assertEqual([k for k, v in markers.items() if not v], [])
        self.assertEqual(MOD.machine_id_result(S2), "different")

    def test_each_marker_fails_on_a_wrong_transcript(self):
        cases = (
            ("s1_stick_refused", "s1", S1.replace(
                "REFUSED /dev/sda: disk the system runs from",
                "ALLOWED /dev/sda QEMU HARDDISK 1 bytes")),
            ("s1_ssd_allowed", "s1", S1.replace("ALLOWED /dev/sdb", "REFUSED /dev/sdb: internal disk")),
            ("s1_list_ok", "s1", S1.replace("LIST_RC=0_END", "LIST_RC=1_END")),
            ("s1_wrong_confirm_refused", "s1", S1.replace("WRONG_RC=1_END", "WRONG_RC=0_END")),
            ("s1_wrong_confirm_refused", "s1", S1.replace("WRONGMSG_RC=0_END", "WRONGMSG_RC=1_END")),
            ("s1_ssd_still_zero", "s1", S1.replace("ZERO_RC=0_END", "ZERO_RC=1_END")),
            ("s1_plan_ok", "s1", S1.replace("PLAN_RC=0_END", "PLAN_RC=1_END")),
            ("s1_install_ok", "s1", S1.replace("INSTALL_RC=0_END", "INSTALL_RC=1_END")),
            ("s1_machine_id_saved", "s1", S1.replace("MACHINEID_SAVED=0_END", "MACHINEID_SAVED=1_END")),
            ("s2_reached_login", "s2", S2.replace("login: \n", "")),
            ("s2_archisolabel_kestrel", "s2", S2.replace("KESTREL_A64_END", "FROODZ_B_END", 1)),
            ("s2_three_partitions", "s2", S2.replace("PARTS_COUNT=3_END", "PARTS_COUNT=2_END")),
            ("s2_right_labels", "s2", S2.replace("LABEL_FROODZ_PERSIST=1_END", "LABEL_FROODZ_PERSIST=0_END")),
            ("s2_machine_id_different", "s2", S2.replace("MACHINEID_RESULT=different_END",
                                                         "MACHINEID_RESULT=same_END")),
            ("s3_no_login", "s3", "login: \n"),
        )
        for key, label, text in cases:
            with self.subTest(key=key, label=label):
                texts = dict(GOOD, **{label: text})
                self.assertFalse(MOD.evaluate(texts, REASONS)[key])

    def test_stopped_runs_cannot_pass_as_powered_off_or_no_login(self):
        self.assertFalse(MOD.evaluate(GOOD, dict(REASONS, s1="deadline"))["s1_powered_off"])
        self.assertFalse(MOD.evaluate(GOOD, dict(REASONS, s2="deadline"))["s2_reached_login"])
        self.assertFalse(MOD.evaluate(GOOD, dict(REASONS, s3="powered-off"))["s3_no_login"])

    def test_typed_commands_are_not_mistaken_for_results(self):
        typed = {label: "\n".join(commands) for label, commands in MOD.STARTS.items()}
        self.assertEqual(MOD.machine_id_result(typed["s2"]), "same")
        markers = MOD.evaluate(typed, REASONS)
        for key in ("s1_stick_refused", "s1_ssd_allowed", "s1_list_ok",
                    "s1_wrong_confirm_refused", "s1_ssd_still_zero", "s1_plan_ok",
                    "s1_install_ok", "s1_machine_id_saved", "s2_reached_login",
                    "s2_archisolabel_kestrel", "s2_three_partitions",
                    "s2_right_labels", "s2_machine_id_different"):
            with self.subTest(key=key):
                self.assertFalse(markers[key])
        self.assertFalse(all(markers.values()))

    def test_summary_is_json_with_only_different_or_same_for_machine_id(self):
        summary = MOD.build_summary("tag1", GOOD, REASONS, {"s1": 1, "s2": 2, "s3": 3})
        self.assertTrue(summary["passed"])
        self.assertEqual(summary["machine_id"], "different")
        self.assertFalse(summary["hardware_validated"])
        self.assertEqual(json.loads(json.dumps(summary))["tag"], "tag1")
        same = dict(GOOD, s2=S2.replace("MACHINEID_RESULT=different_END",
                                        "MACHINEID_RESULT=same_END"))
        bad = MOD.build_summary("tag2", same, REASONS, {})
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["machine_id"], "same")


class RunConfigTests(unittest.TestCase):
    def test_environment_selects_image_tag_and_version(self):
        image, tag, version = MOD.run_settings(
            {"FZ_IMG": "test.img", "FZ_TAG": "0.7-run", "FZ_VERSION": "0.7.0-alpha.1"})
        self.assertEqual(image, MOD.B / "test.img")
        self.assertEqual((tag, version), ("0.7-run", "0.7.0-alpha.1"))

    def test_existing_tag_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result, log = root / "tag-result.json", root / "tag.log"
            self.assertIsNone(MOD.refuse_existing(result, log))
            result.write_text("{}")
            with self.assertRaises(SystemExit):
                MOD.refuse_existing(result, log)
            result.unlink()
            log.write_text("x")
            with self.assertRaises(SystemExit):
                MOD.refuse_existing(result, log)

    def test_disk_arguments_give_different_serials_and_ssd_removable_off(self):
        cycle = SimpleNamespace(FW=Path("/fw"))
        both = [("stick", "stick.img", MOD.STICK_SERIAL, ""),
                ("ssd", "ssd.img", MOD.SSD_SERIAL, "removable=off")]
        cmd = MOD.qemu_command(cycle, both)
        devices = [cmd[i + 1] for i, arg in enumerate(cmd)
                   if arg == "-device" and cmd[i + 1].startswith("usb-storage")]
        self.assertEqual(len(devices), 2)
        self.assertNotEqual(MOD.STICK_SERIAL, MOD.SSD_SERIAL)
        stick = [d for d in devices if "drive=stick" in d][0]
        ssd = [d for d in devices if "drive=ssd" in d][0]
        self.assertIn("serial=" + MOD.STICK_SERIAL, stick)
        self.assertIn("serial=" + MOD.SSD_SERIAL, ssd)
        self.assertNotIn("removable=off", stick)
        self.assertIn("removable=off", ssd)
        self.assertIn("-nic", cmd)
        self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
        only_ssd = MOD.qemu_command(cycle, [both[1]])
        self.assertNotIn("drive=stick", " ".join(only_ssd))
        self.assertNotIn(MOD.STICK_SERIAL, " ".join(only_ssd))
        self.assertIn("serial=" + MOD.SSD_SERIAL, " ".join(only_ssd))

    def test_script_uses_mcopy_mdel_and_cleans_up_disks(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("run('mcopy'", source)
        self.assertIn("run('mdel'", source)
        self.assertIn("unlink(missing_ok=True)", source)
        self.assertIn("stdout=subprocess.PIPE", source)
        self.assertIn("MACHINEID_RESULT=${R}_END", source)
        self.assertNotIn("MACHINEID_RESULT=different_END", MOD.TEST_SCRIPT)
        self.assertEqual(MOD.STARTS["s3"], [])
        self.assertIn("cmp -n 4194304", MOD.TEST_SCRIPT)
        self.assertIn("wrong confirm text", MOD.TEST_SCRIPT)


if __name__ == "__main__":
    unittest.main()
