#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The emulator's login helper against a pretend guest, and the markers for the own password and the firewall."""
import importlib.util
import sys
import unittest
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "builder/public-image"
sys.path.insert(0, str(PUBLIC))
from qemu_login import Login, new_password  # noqa: E402

SPEC = importlib.util.spec_from_file_location("fz_qemu_public_login", PUBLIC / "qemu-public.py")
QP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QP)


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
        login = drive(guest, Login(guest.write, typed_word))
        self.assertEqual(login.markers(persistent=True), {
            "password_rights_closed_before": True, "password_window_opens_with_it": True, "password_question_answered": True})
        self.assertNotIn(typed_word.encode(), guest.out)

    def test_without_persistence_a_saved_claim_is_wrong(self):
        guest = Guest(persistent=False)
        login = drive(guest, Login(guest.write, new_password()))
        self.assertTrue(login.markers()["password_question_answered"])
        self.assertFalse(login.markers(persistent=True)["password_question_answered"])

    def test_second_start_uses_the_stored_password_and_is_not_asked(self):
        typed_word = new_password()
        guest = Guest(stored=typed_word)
        login = drive(guest, Login(guest.write, typed_word))
        self.assertTrue(all(login.markers(first_start=False).values()))

    def test_asked_again_in_the_second_start_fails(self):
        guest = Guest()
        login = drive(guest, Login(guest.write, new_password()))
        self.assertFalse(login.markers(first_start=False)["password_kept_and_not_asked_again"])

    def test_open_administrator_rights_are_reported(self):
        guest = Guest(open_rights=True)
        login = drive(guest, Login(guest.write, new_password()))
        self.assertFalse(login.markers()["password_rights_closed_before"])

    def test_nothing_happens_before_the_question_or_the_login_prompt(self):
        sent = []
        login = Login(sent.append, new_password())
        for _ in range(5):
            login.step(b"boot messages only")
        self.assertEqual(sent, [])
        self.assertFalse(login.ready)


class SecurityMarkers(unittest.TestCase):
    GOOD = ("firewall: ON (table inet froodzos loaded, input policy drop)\nfz-password status:\n  user live: password set\n"
            "ROOTSHELLS_0_END\nOPENRULES_0_END\nCLOSEDRC_1_END\n")

    def test_all_good(self):
        self.assertTrue(all(QP.evaluate_security_markers(self.GOOD).values()))

    def test_each_fault_is_seen(self):
        for good, bad, key in (("firewall: ON", "firewall: OFF", "firewall_on"), ("password set", "password not set", "password_is_set"),
                               ("ROOTSHELLS_0", "ROOTSHELLS_1", "no_root_shell_without_login"),
                               ("OPENRULES_0", "OPENRULES_1", "no_open_sudo_rule"), ("CLOSEDRC_1", "CLOSEDRC_0", "window_closes_again")):
            found = QP.evaluate_security_markers(self.GOOD.replace(good, bad))
            self.assertEqual([k for k, v in found.items() if not v], [key])
        self.assertFalse(any(QP.evaluate_security_markers("").values()))


if __name__ == "__main__":
    unittest.main()
