#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The emulator's login helper against a pretend guest, and the markers for the own password and the firewall."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "builder/public-image"
sys.path.insert(0, str(PUBLIC))
import qemu_login  # noqa: E402
from qemu_login import Login  # noqa: E402

SPEC = importlib.util.spec_from_file_location("fz_qemu_public_login", PUBLIC / "qemu-public.py")
QP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QP)
DESK = importlib.util.spec_from_file_location("fz_qemu_desktop", PUBLIC / "qemu-desktop.py")
QD = importlib.util.module_from_spec(DESK)
DESK.loader.exec_module(QD)


def new_password():
    return "0123456789abcdef01234567"   # as long as the random one


class Guest:
    """Prints what FroodzOS prints; hidden input is not echoed, just like the real console."""

    def __init__(self, stored=None, persistent=True, open_rights=False):
        self.password, self.persistent, self.open_rights = stored, persistent, open_rights
        self.out, self.state, self.typed, self.first = b"boot messages\r\n", "question", [], None
        if stored is None:
            self.out += b"Choose a password for FroodzOS (administrator user live).\r\nPassword: "
        else:
            self.to_login()

    def to_login(self):
        self.state = "login"
        self.out += b"\r\nfroodzos login: "

    def write(self, data):
        self.typed.append(data)
        line = data.decode().rstrip("\n")
        if self.state == "question" and self.first is None:
            self.first = line
            self.out += b"\r\nEnter the same password again: "
        elif self.state == "question":
            assert line == self.first
            self.password = line
            self.out += b"\r\nPassword saved. x" if self.persistent else b"\r\nPassword set for this session. x"
            self.to_login()
        elif self.state == "login":
            self.out += data + b"Password: "
            self.state = "password"
        elif self.state == "password":
            assert line == self.password, "wrong password"
            self.out += b"\r\n[live@froodzos ~]$ "
            self.state = "shell"
        elif "sudo -k" in line:
            self.out += data + (b"RIGHTS_OPEN" if self.open_rights else b"RIGHTS_CLOSED") + b"\r\n[live@froodzos ~]$ "
        elif "test-window open" in line:
            self.out += data + b"[sudo] password for live: "
            self.state = "sudo"
        elif self.state == "sudo":
            self.out += b"\r\nWINDOW_%d_END\r\n$ " % (0 if line == self.password else 1)


def drive(guest, login, steps=30):
    for _ in range(steps):
        if b"login:" in guest.out and guest.state == "login" and not login.plan:
            login.begin()
        login.step(guest.out)
        if login.ready:
            break
    return login


class LoginDialog(unittest.TestCase):
    def test_first_start_answers_the_question_and_proves_closed_rights(self):
        typed_word = new_password()
        guest = Guest()
        login = drive(guest, Login(guest.write, typed_word, own=True))
        self.assertEqual(login.markers(persistent=True), {
            "password_rights_closed_before": True, "password_window_opens_with_it": True, "password_question_answered": True})
        self.assertNotIn(typed_word.encode(), guest.out)

    def test_without_persistence_a_saved_claim_is_wrong(self):
        guest = Guest(persistent=False)
        login = drive(guest, Login(guest.write, new_password(), own=True))
        self.assertTrue(login.markers()["password_question_answered"])
        self.assertFalse(login.markers(persistent=True)["password_question_answered"])

    def test_second_start_uses_the_stored_password_and_is_not_asked(self):
        typed_word = new_password()
        guest = Guest(stored=typed_word)
        login = drive(guest, Login(guest.write, typed_word, own=True))
        self.assertTrue(all(login.markers(first_start=False).values()))

    def test_asked_again_in_the_second_start_fails(self):
        guest = Guest()
        login = drive(guest, Login(guest.write, new_password(), own=True))
        self.assertFalse(login.markers(first_start=False)["password_kept_and_not_asked_again"])

    def test_open_administrator_rights_are_reported(self):
        guest = Guest(open_rights=True)
        login = drive(guest, Login(guest.write, new_password(), own=True))
        self.assertFalse(login.markers()["password_rights_closed_before"])

    def test_nothing_happens_before_the_question_or_the_login_prompt(self):
        sent = []
        login = Login(sent.append, new_password(), own=True)
        for _ in range(5):
            login.step(b"boot messages only")
        self.assertEqual(sent, [])
        self.assertFalse(login.ready)


class ParkedPassword(unittest.TestCase):
    """The own password is parked until 0.9: the documented account logs in and nothing may ask."""

    def test_the_switch(self):
        before = os.environ.pop("FZ_OWN_PASSWORD", None)
        try:
            self.assertFalse(qemu_login.own_password())
            self.assertEqual(qemu_login.new_password(), "live")
            os.environ["FZ_OWN_PASSWORD"] = "1"
            self.assertRegex(qemu_login.new_password(), r"^[0-9a-f]{24}$")
        finally:
            os.environ.pop("FZ_OWN_PASSWORD", None)
            if before is not None:
                os.environ["FZ_OWN_PASSWORD"] = before

    def test_logs_in_without_a_question(self):
        guest = Guest(stored="live", open_rights=True)
        login = drive(guest, Login(guest.write, "live", own=False))
        self.assertTrue(login.ready)
        self.assertEqual(login.markers(first_start=False), {"password_question_not_asked": True, "administrator_rights_open": True})

    def test_a_question_or_closed_rights_fail(self):
        guest = Guest()
        login = drive(guest, Login(guest.write, "live", own=False))
        self.assertFalse(login.markers()["password_question_not_asked"])
        self.assertEqual(guest.typed, [])
        guest = Guest(stored="live")
        self.assertFalse(drive(guest, Login(guest.write, "live", own=False)).markers()["administrator_rights_open"])


class SecurityMarkers(unittest.TestCase):
    GOOD = ("firewall: ON (table inet froodzos loaded, input policy drop)\nfz-password status:\n  user live: password set\n"
            "ROOTSHELLS_0_END\nOPENRULES_0_END\nCLOSEDRC_1_END\n")

    def test_all_good(self):
        found = QP.evaluate_security_markers(self.GOOD)
        self.assertFalse(found.pop("root_shell_seen"))
        self.assertTrue(all(found.values()))

    def test_each_fault_is_seen(self):
        for good, bad, key in (("firewall: ON", "firewall: OFF", "firewall_on"), ("password set", "password not set", "password_is_set"),
                               ("ROOTSHELLS_0", "ROOTSHELLS_1", "no_root_shell_without_login"),
                               ("OPENRULES_0", "OPENRULES_1", "no_open_sudo_rule"), ("CLOSEDRC_1", "CLOSEDRC_0", "window_closes_again")):
            found = QP.evaluate_security_markers(self.GOOD.replace(good, bad))
            self.assertEqual(found.pop("root_shell_seen"), key == "no_root_shell_without_login")
            self.assertEqual([k for k, v in found.items() if not v], [key])
        self.assertFalse(any(QP.evaluate_security_markers("").values()))


class Desktop(unittest.TestCase):
    MENU = "set default=0\nset timeout=10\nlinux /x kestrel_efilog=0 quiet\n"

    def test_the_screen_is_the_console_as_on_the_laptop(self):
        text = QD.test_menu(self.MENU, 6)
        self.assertLess(text.index("console=ttyAMA0"), text.index("console=tty1"))
        self.assertIn("set default=6\n", text)
        self.assertIn("DefaultDependencies=no", QD.DESKTOP_UNIT)   # otherwise systemd finds a loop and drops the unit
        self.assertLess(len(QD.SERIAL_OPTS + QD.unit_option(True)), 1400)   # the kernel takes 2048 characters in all
        with self.assertRaises(SystemExit):
            QD.test_menu("nothing", 0)

    def test_typing(self):
        self.assertEqual(QD.key_names("a1"), ["a", "1", "ret"])
        self.assertEqual(QD.key_names(""), ["ret"])
        self.assertEqual(len(QD.key_names(new_password())), 25)
        with self.assertRaises(ValueError):
            QD.key_names("A b")

    def test_markers(self):
        good = "KWIN_2_END PLASMA_1_END ACCOUNT_P_END LOCKRULE__END DESKEND"
        skipped = "KWIN_2_END PLASMA_1_END ACCOUNT_L_END LOCKRULE_1_END DESKEND"
        self.assertTrue(all(QD.desktop_markers(good, "set").values()))
        self.assertTrue(all(QD.desktop_markers(good, "plain").values()))
        self.assertTrue(all(QD.desktop_markers(skipped, "skip").values()))
        self.assertFalse(QD.desktop_markers(good, "skip")["account_as_expected"])
        self.assertFalse(QD.desktop_markers(skipped, "set")["screen_lock_as_expected"])
        self.assertFalse(QD.desktop_markers("KWIN_0_END PLASMA__END", "set")["kwin_runs"])
        self.assertFalse(QD.desktop_markers("", "set")["plasma_runs"])


if __name__ == "__main__":
    unittest.main()
