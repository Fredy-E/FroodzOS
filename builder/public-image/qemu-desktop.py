#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Start the image in QEMU with a screen and a keyboard, as on the laptop, and photograph what a person sees.

    FZ_IMG=<image> FZ_CFG=<grub.cfg name> FZ_TAG=<name> qemu-desktop.py plain|set|skip

plain: no question may appear, the desktop starts by itself and the documented account logs in on the serial line.
set and skip need an image built with FZ_OWN_PASSWORD=1 and the same variable here (the own password is parked until 0.9).
set:  the password question appears on the screen, a random password is typed on the USB keyboard (twice), the desktop starts, and the
      same password logs in on the serial line.
skip: Enter is pressed at the question; the desktop must start with the account still locked.
The image's own desktop service refuses to run here, and must: it wants the laptop's temperature sensors.  So the test hands systemd one
extra unit, for this start only, that runs the same SDDM command with the same environment and reports the state on the serial line.
FZ_ENTRY=<n or main|prev|next|recovery|cycle> starts another menu entry (0-based or by name).  FZ_TRY=<folder of the overlay's sbin>/fz-password tries a changed password program
without a new image: it is copied over the image's own for this start only, and the result says so.  FZ_OPEN_TRY=<path of fz-open-test> runs that file-opening
test in the desktop (FZ_OPEN_ONLY=<sample ids>, default png,txt,pdf) and requires PASS.  Pictures: output/<tag>-{question,answered,desktop}.png.  The pictures have to be
looked at: the script only checks that the programs run.  Emulator only: a firmware framebuffer and software rendering.
"""
import base64
import json
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qemu_login import Login, new_password, own_password  # noqa: E402

C = Path('/mnt/d/FroodzOS-ARM64/maverick-dev-candidate-20261110')
B = Path('/mnt/d/FroodzOS-build')
FW = Path('/mnt/d/FroodzOS-ARM64/testing/boot-failure/uefi-package/usr/share/qemu-efi-aarch64/QEMU_EFI.fd')
# tty1 comes last, so /dev/console (and the question) is the screen as on the laptop; systemd reports its steps on the serial line
SERIAL_OPTS = ' console=ttyAMA0,115200 console=tty1 loglevel=7 printk.devkmsg=on systemd.log_target=kmsg'
QUESTION_UNIT = rb"Starting [^\r\n]*(choose the live user's password|fz-password\.service)"
# without the default dependencies multi-user.target does not wait for this unit, which waits for the image's own desktop service
DESKTOP_UNIT = r"""[Unit]
DefaultDependencies=no
After=kestrel-graphics.service fz-password.service systemd-user-sessions.service
Conflicts=getty@tty1.service
[Service]
Nice=10
EnvironmentFile=/etc/kestrel-graphics-env
ExecStart=/usr/bin/sddm
TimeoutStartSec=infinity
ExecStartPost=/bin/sh -c 'sleep 240;echo KWIN_$$(pgrep -c kwin_wayland)_END PLASMA_$$(pgrep -c plasmashell)_END ACCOUNT_$$(passwd -S live|cut -d" " -f2)_END LOCKRULE_$$(grep -c NO-PASSWORD-BEGIN /etc/xdg/kscreenlockerrc)_END DESKEND >/dev/ttyAMA0'
"""


OPEN_SECONDS = 1200   # the emulator is many times slower than the laptop
TRY_UNIT = """[Unit]
Before=fz-password-apply.service fz-password.service
[Service]
Type=oneshot
ExecStart=install -m755 /run/archiso/bootmnt/fz-try /usr/local/sbin/fz-password
"""


def desktop_unit(open_only=''):
    """The desktop unit; with sample ids it also runs the file-opening test before it reports the end."""
    if not open_only:
        return DESKTOP_UNIT
    if not re.fullmatch(r'[a-z]+(,[a-z]+)*', open_only):
        raise SystemExit('FZ_OPEN_ONLY: sample ids separated by commas')
    run = ('install -m755 /run/archiso/bootmnt/fz-open-try /usr/local/bin/fz-open-test; '
           'install -m755 /run/archiso/bootmnt/fz-screen-try /usr/local/sbin/fz-screen; '
           '/usr/local/bin/fz-open-test --json --seconds %d --wait 150 --only %s >/run/fz-open-test.json 2>&1; '
           'echo OPENRC_$$?_END >/dev/ttyAMA0; cat /run/fz-open-test.json >/dev/ttyAMA0; echo DESKEND' % (OPEN_SECONDS, open_only))
    return DESKTOP_UNIT.replace("_END DESKEND >/dev/ttyAMA0'", "_END >/dev/ttyAMA0; %s >/dev/ttyAMA0'" % run)


def unit_option(trying=False, open_only=''):
    units = {'fz-emu-desktop.service': desktop_unit(open_only)}
    if trying:
        units['fz-emu-try.service'] = TRY_UNIT
    return ''.join(' systemd.set_credential_binary=systemd.extra-unit.%s:%s systemd.wants=%s'
                   % (name, base64.b64encode(text.encode()).decode(), name) for name, text in units.items())


def entry_index(cfg, value):
    """0-based menu index for a number or a name: main/cycle, prev/next (previous kernel), recovery."""
    text = str(value)
    if re.fullmatch(r'\d+', text):
        return int(text)
    blocks = re.split(r'(?m)^menuentry ', cfg)[1:]
    if text in ('main', 'cycle'):
        return 0
    if text == 'recovery':
        for index, block in enumerate(blocks):
            if re.search(r'--id fz_recovery\b', block.split('\n', 1)[0]):
                return index
        raise SystemExit('FZ_ENTRY: the menu has no recovery entry (--id fz_recovery)')
    if text in ('prev', 'next'):
        for index, block in enumerate(blocks):
            title = re.match(r"^'([^']*)'", block.split('\n', 1)[0])
            if title and 'previous kernel' in title.group(1) and 'self-test' not in title.group(1):
                return index
        for index, block in enumerate(blocks):
            if re.search(r'(?m)^\s*linux\s+\S*/froodzos-next\.efi\s', block) and '--id ' not in block.split('\n', 1)[0]:
                return index
        raise SystemExit('FZ_ENTRY: the menu has no previous-kernel entry')
    raise SystemExit('FZ_ENTRY: unknown menu entry name: %s' % text)


def test_menu(cfg, entry, trying=False, open_only=''):
    out = cfg.replace('set timeout=10', 'set timeout=1').replace(' kestrel_efilog=0', ' kestrel_efilog=0' + SERIAL_OPTS + unit_option(trying, open_only))
    if SERIAL_OPTS not in out or 'set default=0' not in out:
        raise SystemExit('the menu does not look like a release menu')
    return out.replace('set default=0', 'set default=%d' % entry)


def key_names(text):
    """QEMU sendkey names for lower-case letters and digits, then Enter."""
    if not re.fullmatch(r'[a-z0-9]*', text):
        raise ValueError('only lower-case letters and digits can be typed')
    return list(text) + ['ret']


def desktop_markers(text, mode):
    def last(name):
        return (re.findall(r'%s_(\w*?)_END' % name, text) or [''])[-1]
    return {'kwin_runs': last('KWIN') not in ('', '0'), 'plasma_runs': last('PLASMA') not in ('', '0'),
            'account_as_expected': last('ACCOUNT') == ('L' if mode == 'skip' else 'P'),
            'screen_lock_as_expected': (last('LOCKRULE') in ('', '0')) == (mode != 'skip')}


def ppm_to_png(ppm, png):
    data = Path(ppm).read_bytes()
    w, h = (int(x) for x in data.split(None, 4)[1:3])
    pix = data[-w * h * 3:]
    rows = b''.join(b'\0' + pix[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    png.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                    + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))


class Monitor:
    def __init__(self, path):
        self.path = path

    def cmd(self, text, wait=0.3):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(5)
            s.connect(self.path)
            s.recv(4096)
            s.sendall(text.encode() + b'\n')
            time.sleep(wait)
            s.recv(65536)

    def type(self, text):
        for key in key_names(text):
            self.cmd('sendkey ' + key, 0.15)

    def picture(self, png):
        ppm = '/tmp/fz-desktop-%d.ppm' % os.getpid()
        self.cmd('screendump ' + ppm, 2)
        ppm_to_png(ppm, png)
        os.unlink(ppm)


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else ''
    if mode not in ('plain', 'set', 'skip') or (mode != 'plain') != own_password():
        raise SystemExit(__doc__)
    img, tag = B / os.environ['FZ_IMG'], os.environ['FZ_TAG']
    out_dir = C / 'output'
    result, log_path = out_dir / (tag + '-result.json'), out_dir / (tag + '.log')
    if result.exists() or log_path.exists():
        raise SystemExit('refusing to overwrite %s' % result)
    tried = os.environ.get('FZ_TRY')
    open_try = os.environ.get('FZ_OPEN_TRY')
    open_only = (os.environ.get('FZ_OPEN_ONLY') or 'png,txt,pdf') if open_try else ''
    test, menu = B / 'qemu-desktop-test.img', B / 'grub.cfg.qemu-desktop'
    raw_cfg = (out_dir / os.environ['FZ_CFG']).read_text(encoding='utf-8')
    menu.write_text(test_menu(raw_cfg, entry_index(raw_cfg, os.environ.get('FZ_ENTRY') or 0), bool(tried), open_only),
                    encoding='utf-8', newline='\n')
    shutil.copyfile(img, test)
    subprocess.run(['mcopy', '-i', str(test) + '@@1M', '-o', str(menu), '::/boot/grub/grub.cfg'], check=True)
    if tried:
        subprocess.run(['mcopy', '-i', str(test) + '@@1M', '-o', tried, '::/fz-try'], check=True)
    if open_try:
        subprocess.run(['mcopy', '-i', str(test) + '@@1M', '-o', open_try, '::/fz-open-try'], check=True)
        screen = str(Path(open_try).resolve().parents[1] / 'sbin/fz-screen')   # the file-opening test takes its pictures with it
        subprocess.run(['mcopy', '-i', str(test) + '@@1M', '-o', screen, '::/fz-screen-try'], check=True)
    sock = '/tmp/fz-desktop-%d.sock' % os.getpid()
    proc = subprocess.Popen(
        ['qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a53', '-accel', 'tcg', '-m', '3072',
         '-smp', os.environ.get('FZ_SMP', '4'), '-bios', str(FW), '-device', 'ramfb', '-device', 'qemu-xhci', '-device', 'usb-kbd',
         '-drive', 'if=none,id=stick,format=raw,snapshot=on,file=' + str(test), '-device', 'usb-storage,drive=stick', '-nic', 'none',
         '-display', 'none', '-serial', 'stdio', '-no-reboot', '-monitor', 'unix:%s,server,nowait' % sock],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    mon = Monitor(sock)
    word = new_password()

    def write(data):
        proc.stdin.write(data)
        proc.stdin.flush()
    login = Login(write, word)
    start, out, stage, due = time.monotonic(), b'', 'start' if mode == 'plain' else 'question', None
    reason, seen_question = 'deadline', False
    with log_path.open('xb') as log:
        while time.monotonic() - start < 900 + (OPEN_SECONDS if open_try else 0) and proc.poll() is None:
            now, clean = time.monotonic(), re.sub(rb'\x1b\[[0-?]*[ -/]*[@-~]', b'', out)
            if stage == 'question' and due is None and re.search(QUESTION_UNIT, clean):
                due, seen_question = now + 20, True
            elif stage == 'question' and due and now > due:
                mon.picture(out_dir / (tag + '-question.png'))
                if mode == 'set':
                    mon.type(word)
                    time.sleep(3)
                    mon.type(word)
                else:
                    mon.type('')
                time.sleep(3)
                mon.picture(out_dir / (tag + '-answered.png'))
                stage, due = 'start', None
            elif stage == 'start' and b'DESKEND' in clean:
                stage, due = 'picture', now
                if mode != 'skip':
                    login.begin()
                    stage, due = 'login', now + 120
            elif stage == 'login':
                login.step(clean)
                if login.ready or now > due:
                    stage, due = 'picture', now
            elif stage == 'picture' and now > due:
                mon.picture(out_dir / (tag + '-desktop.png'))
                reason = 'finished'
                break
            if not select.select([proc.stdout], [], [], 1)[0]:
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                reason = 'eof'
                break
            out += chunk
            log.write(chunk)
            log.flush()
            if b'fz-emu-desktop.service/start deleted' in out:
                reason = 'desktop-unit-dropped'
                break
            if b'---[ end Kernel panic' in out or b'Falling back to interactive prompt' in out:
                reason = 'panic-or-no-root'
                break
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    test.unlink(missing_ok=True)
    text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', out.decode(errors='replace')).replace('\r', '')
    if mode == 'plain':
        seen_question = bool(re.search(QUESTION_UNIT, text.encode()))
    markers = {('no_question_unit' if mode == 'plain' else 'question_unit_started'): seen_question != (mode == 'plain'), 'finished': reason == 'finished'}
    if mode == 'set':
        markers.update({'typed_word_logs_in': login.ready, 'rights_closed_before': login.rights_closed is True})
    if mode == 'plain':
        markers.update({'documented_account_logs_in': login.ready, **login.markers()})
    markers.update(desktop_markers(text, mode))
    if open_try:
        markers['files_shown'] = 'OPENRC_0_END' in text
    summary = {'tag': tag, 'mode': mode, 'changed_program_tried': bool(tried), 'stage': stage, 'stop_reason': reason, 'seconds': round(time.monotonic() - start), 'markers': markers,
               'passed': all(markers.values()), 'look_at': [p.name for p in sorted(out_dir.glob(tag + '-*.png'))], 'hardware_validated': False}
    result.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
