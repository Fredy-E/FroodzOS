#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Log in to a FroodzOS image over the emulator's serial console, the way a person does since 0.5.

The image has no password of its own.  Before the desktop the first-boot question asks for one; this helper answers it with a
random password that exists only in this process, logs in with it, proves that administrator rights are closed, and then opens the
test window with it.  The password is typed only where the guest hides it, so it never reaches the log.
"""
import re
import secrets

QUESTION = b'Choose a password for FroodzOS'
CLOSED_CMD = b'sudo -k; sudo -n true 2>/dev/null && echo RIGHTS""_OPEN || echo RIGHTS""_CLOSED\n'
WINDOW_CMD = b'sudo fz-password test-window open; echo WINDOW""_$?_END\n'


def new_password():
    return secrets.token_hex(12)


class Login:
    """Feed step() with everything the console printed so far (no escape codes); it types what is due.

    ready becomes True when the shell is open and the test window too.  With root_console the entry offers a root shell by itself
    (recovery entry) and nothing has to be typed.
    """

    def __init__(self, write, password, root_console=False):
        self.write, self.password, self.root_console = write, password.encode('ascii') + b'\n', root_console
        self.asked = self.saved = self.for_session = False
        self.rights_closed = None
        self.window = False
        self.ready = False
        self.pos = 0
        self.plan = []
        self.started = False

    def _question(self, clean):
        if self.asked or QUESTION not in clean:
            return
        self.asked = True
        self.plan = [(rb'Password: ', self.password, None), (rb'again: ', self.password, None),
                     (rb'Password (saved|set for this session)', None, 'answered')]
        self.pos = clean.index(QUESTION)

    def begin(self):
        """The login prompt has been there for a while: log in."""
        self.started = True

    def _login(self, clean):
        self.pos = clean.rindex(b'login:')
        if self.root_console:
            self.plan = [(rb'', b'echo SHELL""_OK\n', None), (rb'SHELL_OK', None, 'done')]
        else:
            self.plan = [(rb'', b'live\n', None), (rb'[Pp]assword: ?', self.password, None), (rb'\$ ', CLOSED_CMD, None),
                         (rb'RIGHTS_(OPEN|CLOSED)', WINDOW_CMD, 'rights'), (rb'password for live: ?', self.password, None),
                         (rb'WINDOW_(\d+)_END', None, 'window')]
        self.started = False

    def step(self, clean):
        if not self.plan:
            self._question(clean)
        if not self.plan and self.started and b'login:' in clean:
            self._login(clean)
        while self.plan:
            pattern, text, event = self.plan[0]
            hit = re.compile(pattern).search(clean, self.pos)
            if not hit:
                return
            self.pos = hit.end()
            self.plan.pop(0)
            if event == 'answered':
                self.saved, self.for_session = hit.group(1) == b'saved', hit.group(1) != b'saved'
            elif event == 'rights':
                self.rights_closed = hit.group(1) == b'CLOSED'
            elif event == 'window':
                self.window = hit.group(1) == b'0'
                self.ready = True
            elif event == 'done':
                self.ready = True
            if text:
                self.write(text)
                return

    def markers(self, first_start=True, persistent=False):
        """What must hold after a desktop start: asked (or not asked again), rights closed until the password was given."""
        if self.root_console:
            return {'login_root_console': self.ready, 'password_question_not_asked': not self.asked}
        out = {'password_rights_closed_before': self.rights_closed is True, 'password_window_opens_with_it': self.window}
        if first_start:
            out['password_question_answered'] = self.saved if persistent else self.for_session
        else:
            out['password_kept_and_not_asked_again'] = not self.asked and self.ready
        return out
