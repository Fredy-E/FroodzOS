#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-private with real encryption in QEMU: one start of an image, with the image's own kernel and cryptsetup.

A small ext4 file system in a loop device stands in for the keep-files partition at /run/fz-persist.
The passphrase is random, made inside the emulator and typed at cryptsetup's prompt through a pseudo terminal.
FZ_IMG (image name), FZ_TAG and FZ_VERSION select the run.  It proves nothing about the laptop or a real stick.
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / 'rootfs-overlay/usr/local/sbin/fz-private'
CHECKS = ('create', 'wrong_refused', 'open', 'owner_and_mode', 'mount_options', 'busy_close_refused', 'close',
          'not_readable_when_closed', 'content_back', 'piped_refused', 'second_create_refused', 'nothing_left')

GUEST = r'''
import os, pathlib, pty, secrets, subprocess, sys, time
TOOL, P, M = "/usr/local/sbin/fz-private", "/run/fz-persist", "/run/fz-private"
PW, TEXT = secrets.token_hex(8), "private words " + secrets.token_hex(8)

def call(argv, answers):
    pid, fd = pty.fork()
    if pid == 0:
        os.execv(TOOL, [TOOL] + argv)
    out, seen = b"", 0
    while True:
        try:
            block = os.read(fd, 4096)
        except OSError:
            break
        if not block:
            break
        out += block
        low = out[seen:].lower().rstrip()
        if low.endswith(b":") and b"type 'yes'" in low:
            answer = "YES"
        elif low.endswith(b":") and b"passphrase" in low and answers:
            answer = answers.pop(0)
        else:
            continue
        seen = len(out)
        time.sleep(0.5)
        os.write(fd, (answer + "\n").encode())
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    print("CALL", argv[0], code, out.decode(errors="replace").replace(PW, "***")[-300:].replace("\r", " ").replace("\n", " "))
    return code

def check(name, ok):
    print("CHECK_%s=%s_END" % (name, "yes" if ok else "no"), flush=True)

os.makedirs(P, exist_ok=True)
subprocess.run(["truncate", "-s", "900M", "/tmp/keep.img"], check=True)
subprocess.run(["mkfs.ext4", "-q", "/tmp/keep.img"], check=True)
subprocess.run(["mount", "-o", "loop", "/tmp/keep.img", P], check=True)
box = pathlib.Path(P, "private.luks")
check("create", call(["create", "--size-mib", "64"], [PW] * 3) == 0 and box.stat().st_mode & 0o777 == 0o600)
check("wrong_refused", call(["open"], ["wrong"] * 3) != 0 and not os.path.exists("/dev/mapper/fz-private"))
check("open", call(["open"], [PW]) == 0 and os.path.ismount(M))
import pwd
state = os.stat(M)
check("owner_and_mode", state.st_mode & 0o777 == 0o700 and state.st_uid == pwd.getpwnam("live").pw_uid)
row = [line for line in open("/proc/mounts") if line.split()[1] == M]
check("mount_options", bool(row) and {"nosuid", "nodev"} <= set(row[0].split()[3].split(",")))
note = pathlib.Path(M, "note.txt")
note.write_text(TEXT)
os.sync()
with open(note) as held:
    check("busy_close_refused", call(["close"], []) != 0 and os.path.ismount(M))
check("close", call(["close"], []) == 0 and not os.path.ismount(M) and not os.path.exists("/dev/mapper/fz-private"))
check("not_readable_when_closed", TEXT.encode() not in box.read_bytes())
check("content_back", call(["open"], [PW]) == 0 and note.read_text() == TEXT and call(["close"], []) == 0)
piped = subprocess.run([TOOL, "open"], input=PW + "\n", text=True, capture_output=True)
check("piped_refused", piped.returncode != 0 and not os.path.exists("/dev/mapper/fz-private"))
before = box.stat().st_mtime_ns
check("second_create_refused", call(["create", "--size-mib", "64"], [PW] * 3) != 0 and box.stat().st_mtime_ns == before)
loops = subprocess.run(["losetup", "-a"], capture_output=True, text=True).stdout
check("nothing_left", "private.luks" not in loops and not os.path.ismount(M))
'''

COMMANDS = [
    'echo ===S===',
    'M=/run/archiso/bootmnt; sudo -n install -D -m755 $M/private-test/fz-private /usr/local/sbin/fz-private; '
    'sudo -n python3 -B $M/private-test/guest.py 2>&1; echo GUEST_RC=$?_END',
    'uname -r; sudo -n sync; echo ===SEND===',
]


def evaluate(text, reason):
    """Pure: one yes/no per check from the console text."""
    result = {name: re.findall(r'CHECK_%s=(yes|no)_END' % name, text)[-1:] == ['yes'] for name in CHECKS}
    result['guest_finished'] = 'GUEST_RC=0_END' in text
    result['powered_off'] = reason == 'powered-off'
    return result


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    install, cycle = load('qemu_install', HERE / 'qemu-install.py'), load('qemu_cycle', HERE / 'qemu-cycle.py')
    image, tag, version = install.run_settings(os.environ)
    result, log = install.C / (tag + '-result.json'), install.C / (tag + '.log')
    install.refuse_existing(result, log)
    stick = install.B / 'qemu-private-stick.img'
    cycle.qemu_cmd = lambda online: install.qemu_command(cycle, [('stick', stick, install.STICK_SERIAL, '')])
    try:
        with tempfile.TemporaryDirectory(prefix='fz-private-qemu-', dir='/var/tmp') as tmp:
            work = Path(tmp)
            menu = work / 'grub.cfg'
            install.run(sys.executable, '-B', HERE / 'make-menu-release.py', '--version', version,
                        '--next-kernel', '7.3.10', '--out', menu)
            text = menu.read_text(encoding='utf-8')
            menu.write_text(text.replace('set timeout=10', 'set timeout=1').replace(
                ' kestrel_efilog=0', ' kestrel_efilog=0 console=ttyAMA0,115200'), encoding='utf-8', newline='\n')
            shutil.copyfile(image, stick)
            test = work / 'private-test'
            test.mkdir()
            shutil.copyfile(TOOL, test / 'fz-private')
            (test / 'guest.py').write_text(GUEST, encoding='ascii', newline='\n')
            install.run('mcopy', '-s', '-i', str(stick) + '@@1M', test, '::/private-test')
            install.run('mcopy', '-o', '-i', str(stick) + '@@1M', menu, '::/boot/grub/grub.cfg')
            text, reason, seconds, _ = cycle.run_boot('p1', COMMANDS, '===SEND===', False, log, cycle.new_password(), 1500)
    finally:
        stick.unlink(missing_ok=True)
    markers = evaluate(text, reason)
    summary = {'tag': tag, 'passed': all(markers.values()), 'markers': markers, 'stop_reason': reason,
               'seconds': seconds, 'hardware_validated': False}
    result.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
