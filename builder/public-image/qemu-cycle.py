#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Install - power off - boot again - restore cycle for fz-app (0.2 Chaffee), in QEMU. Run in the CachyOSBuilder distro.

Two boots of the SAME image with the SAME FROODZ_PERSIST disk (the disk is not a snapshot, the stick image is):
  boot 1 (online):  `fz-app install pacman:<app>` as the live user, check the record is readable by the user, power off;
  boot 2 (offline): a fresh copy of the stick image (so the app is gone from the root), no network card at all, so the
                    fz-app-restore service can only use the package cache kept on the persistent partition.
It proves the install -> power-off -> boot -> restore path of the persistence design under emulation. It does not prove
anything about the laptop, the USB stick speed or Flatpak (needs hundreds of MB over the network).
FZ_IMG, FZ_CFG, FZ_EXPECT_BUILD, FZ_TAG, FZ_SMP, FZ_CYCLE_APP (default htop) select the run.
FZ_WINDOWS_DIR (a folder with the pinned Windows test installers) puts them on the test stick, so that fz-accept installs
and re-checks them; the Windows markers are then required too. It needs FZ_PERSIST_MB of about 3072 (default 512).
"""
import hashlib, json, os, re, select, shutil, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qemu_login import Login, new_password  # noqa: E402

C = Path('/mnt/d/FroodzOS-ARM64/maverick-dev-candidate-20261110'); B = Path('/mnt/d/FroodzOS-build')
IMG = B / os.environ.get('FZ_IMG', 'FroodzOS-0.1.0-dev-maverick-arm64-83n3-nofw.img')
FW = Path('/mnt/d/FroodzOS-ARM64/testing/boot-failure/uefi-package/usr/share/qemu-efi-aarch64/QEMU_EFI.fd')
TEST = B / 'qemu-cycle-test.img'
PERSIST = B / 'qemu-cycle-persist.img'
PERSIST_UUID = '7f3c2a10-4b5d-4e6f-8a9b-0c1d2e3f4a5b'  # fixed test UUID shared with qemu-public.py
APP = os.environ.get('FZ_CYCLE_APP', 'htop')
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
ANSI_B = re.compile(rb'\x1b\[[0-?]*[ -/]*[@-~]')

BOOT1 = [
    'echo ===B1===',
    'echo PERSISTED=$(sudo -n fz-app status 2>&1 | grep -c "persistent: yes")',
    'pacman -Q %s >/dev/null 2>&1; echo BEFORERC=$?' % APP,
    'echo DEFROUTES=$(ip route | grep -c default)',
    'sudo -n fz-app install pacman:%s > /tmp/inst.log 2>&1; echo INSTALLRC=$?; tail -n 4 /tmp/inst.log' % APP,
    'pacman -Q %s; %s --version | head -n 1' % (APP, APP),
    'echo USERLIST:; fz-app list 2>&1; echo :USERLISTEND',
    'echo MODE=$(stat -c %a /run/fz-persist/apps/pacman.list)',
    'echo PKGCACHED=$(ls /run/fz-persist/pacman-pkg | grep -c "^%s-")' % APP,
    # the real acceptance tool, stage 1 (no questions, no Flatpak); it must finish and leave a state file for stage 2
    'fz-accept --no-prompts --no-flatpak --app %s --report-dir /tmp/acc1 2>&1 | tee /tmp/acc1.log | cut -c1-170; echo ACCEPT1RC=${PIPESTATUS[0]}; grep -E "^ACCEPT_STAGE|^\\[(PASS|FAIL)\\] (Install an Arch|The record)" /tmp/acc1.log; ls /tmp/acc1 | wc -l' % APP,
    'sudo -n sync; echo ===B1END===',
]
BOOT2 = [
    'echo ===B2===',
    'for i in $(seq 1 120); do s=$(systemctl is-active fz-app-restore.service); [ "$s" = activating ] || break; sleep 5; done; echo RESTORESTATE=$s',
    'echo PERSISTED=$(sudo -n fz-app status 2>&1 | grep -c "persistent: yes")',
    'echo DEFROUTES=$(ip route | grep -c default)',
    'echo NICS=$(ls /sys/class/net | grep -vc "^lo$")',
    'echo RESTORELOG:; sudo -n tail -n 8 /run/fz-persist/apps/restore.log; echo :RESTORELOGEND',
    'pacman -Q %s; %s --version | head -n 1; echo AFTERRC=$?' % (APP, APP),
    'echo USERLIST:; fz-app list 2>&1; echo :USERLISTEND',
    'fz-accept --no-prompts --report-dir /tmp/acc2 2>&1 | tee /tmp/acc2.log | cut -c1-170; echo ACCEPT2RC=${PIPESTATUS[0]}; grep -E "^ACCEPT_STAGE|^\\[(PASS|FAIL)\\] (Home folder|Arch package|fz-app-restore|fz-app list)" /tmp/acc2.log; ls /tmp/acc2 | wc -l',
    'sudo -n sync; echo ===B2END===',
]


def seg(text, a, b):
    return text[text.rfind(a):text.rfind(b)] if a in text else ''


def evaluate_cycle_markers(b1, b2, app='htop'):
    """Pure text parsing so the unit tests can feed canned guest output."""
    s1 = seg(b1, '===B1===', '===B1END===')
    s2 = seg(b2, '===B2===', '===B2END===')
    l1 = seg(s1, 'USERLIST:', ':USERLISTEND')
    l2 = seg(s2, 'USERLIST:', ':USERLISTEND')
    ver = r'%s \d' % re.escape(app)
    mode = re.search(r'MODE=(\d+)', s1)
    return {
        'cycle_b1_persistent': 'PERSISTED=1' in s1,
        'cycle_b1_app_absent_before': 'BEFORERC=1' in s1,
        'cycle_b1_online': bool(re.search(r'DEFROUTES=[1-9]', s1)),
        'cycle_b1_install_ok': 'INSTALLRC=0' in s1,
        'cycle_b1_app_runs': bool(re.search(ver, s1)),
        'cycle_b1_user_can_list': ('pacman:%s' % app) in l1 and 'Permission denied' not in l1,
        'cycle_b1_record_world_readable': bool(mode) and int(mode.group(1)[-1]) >= 4,
        'cycle_b1_package_cached': bool(re.search(r'PKGCACHED=[1-9]', s1)),
        'cycle_b2_persistent': 'PERSISTED=1' in s2,
        'cycle_b2_offline': 'DEFROUTES=0' in s2 and 'NICS=0' in s2,
        'cycle_b2_restore_finished': 'RESTORESTATE=inactive' in s2,
        'cycle_b2_restore_offline_from_cache': 'cached packages installed offline' in s2 and ('pacman:%s present' % app) in s2,
        'cycle_b2_restore_unit_ok': '[PASS] fz-app-restore.service finished without error' in s2,
        'cycle_b2_app_runs_after_reboot': bool(re.search(ver, s2)) and 'AFTERRC=0' in s2,
        'cycle_b2_user_can_list': ('pacman:%s' % app) in l2 and 'Permission denied' not in l2,
        # fz-accept itself: stage 1 ran and installed, stage 2 found stage 1 by itself and saw the app, the home marker and the restore unit
        'cycle_accept_stage1_ran': 'ACCEPT_STAGE=1' in s1 and '[PASS] Install an Arch package' in s1,
        'cycle_accept_stage2_detected': 'ACCEPT_STAGE=2' in s2,
        'cycle_accept_stage2_checks': all(('[PASS] ' + t) in s2 for t in ('Home folder survived', 'Arch package', 'fz-app-restore.service finished')),
        # an added tool (0.2): the test AppImage is installed in boot 1 and must be there, run and be removed again in boot 2
        'cycle_accept_appimage_installed': all(('[PASS] ' + t) in s1 for t in (
            'Install a test AppImage', 'The test AppImage copy is executable', 'The test AppImage menu entry exists')),
        'cycle_accept_appimage_survived': all(('[PASS] ' + t) in s2 for t in (
            'The test AppImage and its menu entry survived', 'The test AppImage still runs', 'Removed the test AppImage copy')),
    }


CYCLE_MARKER_KEYS = tuple(evaluate_cycle_markers('', '').keys())


def evaluate_windows_markers(b1, b2, require_sumatra=False):
    """Only the ARM64 installer is required: emulating the x64 one too (FEX on TCG) takes very long.
    SumatraPDF is optional on the stick; when it is there, its markers are required too."""
    s1 = seg(b1, '===B1===', '===B1END===')
    s2 = seg(b2, '===B2===', '===B2END===')
    markers = {
        'cycle_windows_installed': all(('[PASS] ' + t) in s1 for t in (
            'Install the pinned 7-Zip arm64', 'The installed 7-Zip arm64 starts')),
        # nothing was set up in the guest: the program runs on the shared base the image carries
        'cycle_windows_image_base': bool(re.search(
            r'\[PASS\] Install the pinned 7-Zip arm64[^\n]*shared Windows files: in the image', s1)),
        'cycle_windows_survived': '[PASS] The installed 7-Zip arm64 still starts after the reboot' in s2,
        'cycle_windows_removed': '[PASS] Removed the test Windows prefixes' in s2,
    }
    if require_sumatra:
        markers['cycle_windows_sumatra_installed'] = all(('[PASS] ' + t) in s1 for t in (
            'Install the pinned SumatraPDF arm64', 'The installed SumatraPDF arm64 starts'))
        markers['cycle_windows_sumatra_survived'] = \
            '[PASS] The installed SumatraPDF arm64 still starts after the reboot' in s2
    return markers


def has_sumatra_installer(directory):
    """Whether the FZ_WINDOWS_DIR folder carries the optional SumatraPDF ARM64 installer."""
    return any('sumatrapdf' in f.name.lower() for f in Path(directory).glob('*.exe'))


def add_windows_files(image, directory):
    """Copy the installers to where fz-accept looks for them on the stick."""
    files = sorted(Path(directory).glob('*.exe'))
    if not files:
        raise SystemExit('FZ_WINDOWS_DIR has no .exe file: %s' % directory)
    fs = str(image) + '@@1M'
    subprocess.run(['mmd', '-i', fs, '-D', 's', '::/FroodzOS-addons', '::/FroodzOS-addons/windows-tests'], check=True)
    for f in files:
        subprocess.run(['mcopy', '-i', fs, '-o', str(f), '::/FroodzOS-addons/windows-tests/' + f.name], check=True)


def qemu_cmd(online):
    cmd = ['qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a53', '-accel', 'tcg', '-m', '3072',
           '-smp', os.environ.get('FZ_SMP', '2'), '-bios', str(FW), '-device', 'qemu-xhci',
           '-drive', 'if=none,id=stick,format=raw,snapshot=on,file=' + str(TEST), '-device', 'usb-storage,drive=stick',
           '-drive', 'if=none,id=pers,format=raw,cache=writeback,file=' + str(PERSIST), '-device', 'usb-storage,drive=pers',
           '-nographic', '-no-reboot', '-monitor', 'none']
    cmd += ['-nic', 'user,model=virtio-net-pci'] if online else ['-nic', 'none']
    return cmd


def run_boot(label, cmds, end_marker, online, log_path, password, deadline=2700):
    """Boot the test image, log in on the serial console, type cmds, wait for end_marker twice (echo + output), power off."""
    proc = subprocess.Popen(qemu_cmd(online), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    start = time.monotonic(); out = b''; login_at = None; typed = False; nxt = 0; waiting = None; reason = 'deadline'; off_sent = False

    def write(data):
        proc.stdin.write(data); proc.stdin.flush()
    login = Login(write, password)
    with open(log_path, 'ab') as log:
        while time.monotonic() - start < deadline and proc.poll() is None:
            clean = ANSI_B.sub(b'', out)
            if login_at is None and b'login:' in clean:
                login_at = time.monotonic()
            if login_at and not typed and time.monotonic() - login_at > 90:
                typed = True
                login.begin(); nxt = 0; waiting = None
            login.step(clean)
            # One command at a time: lines typed ahead while a slow command runs reach bash as one bracketed
            # paste and are never executed. Each command is followed by a marker whose text differs from its echo.
            if login.ready and nxt < len(cmds) and (waiting is None or ('CMDDONE_%d' % waiting).encode() in clean):
                proc.stdin.write(('%s; echo "CMDDONE""_%d"\n' % (cmds[nxt], nxt)).encode()); proc.stdin.flush()
                waiting = nxt; nxt += 1
            if typed and not off_sent and clean.count(end_marker.encode()) >= 2:
                time.sleep(5)
                proc.stdin.write(b'sudo -n systemctl poweroff\n'); proc.stdin.flush(); off_sent = True; reason = 'powered-off'
                off_at = time.monotonic()
            if off_sent and time.monotonic() - off_at > 240:
                reason = 'poweroff-timeout'; break
            if not select.select([proc.stdout], [], [], 1)[0]:
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                reason = 'eof' if not off_sent else reason; break
            out += chunk; log.write(chunk); log.flush()
            if b'---[ end Kernel panic' in out:
                reason = 'kernel-panic'; break
            if b'Falling back to interactive prompt' in out:
                reason = 'initramfs-mount-failure'; break
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=15)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        out += proc.stdout.read()
    text = ANSI.sub('', out.decode(errors='replace')).replace('\r', '')
    return text, reason, round(time.monotonic() - start, 1), login


def main():
    tag = os.environ.get('FZ_TAG', 'public-image-qemu-cycle')
    log_path = C / 'output' / (tag + '.log'); res_path = C / 'output' / (tag + '-result.json')
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if res_path.exists() or log_path.exists():
        print('refusing to overwrite', res_path); return 2
    img_sha = hashlib.file_digest(IMG.open('rb'), 'sha256').hexdigest()
    cfg = (C / 'output' / os.environ.get('FZ_CFG', 'grub.cfg.public')).read_text(encoding='utf-8')
    boot_opts = ' console=ttyAMA0,115200 fz_persist=1 fz_persist_uuid=' + PERSIST_UUID
    cfg = cfg.replace('set timeout=10', 'set timeout=1').replace(' kestrel_efilog=0', ' kestrel_efilog=0' + boot_opts)
    tcfg = B / 'grub.cfg.qemu-cycle'
    tcfg.write_text(cfg, encoding='utf-8', newline='\n')
    windows = os.environ.get('FZ_WINDOWS_DIR', '')
    with PERSIST.open('wb') as f:
        f.truncate(int(os.environ.get('FZ_PERSIST_MB', '512')) * 1024 * 1024)
    subprocess.run(['mkfs.ext4', '-q', '-F', '-L', 'FROODZ_PERSIST', '-U', PERSIST_UUID, str(PERSIST)],
                   check=True, capture_output=True)
    results = {}
    typed_word = new_password()  # chosen in the first start, stored as a hash on the persistence disk, needed again in the second
    for label, cmds, end, online in (('b1', BOOT1, '===B1END===', True), ('b2', BOOT2, '===B2END===', False)):
        shutil.copyfile(IMG, TEST)  # a fresh root every boot: only the persistence disk carries state
        subprocess.run(['mcopy', '-i', str(TEST) + '@@1M', '-o', str(tcfg), '::/boot/grub/grub.cfg'], check=True)
        if windows:
            add_windows_files(TEST, windows)
        results[label] = run_boot(label, cmds, end, online, log_path, typed_word)
        print(label, 'reason', results[label][1], 'seconds', results[label][2], flush=True)
    TEST.unlink(missing_ok=True)
    markers = evaluate_cycle_markers(results['b1'][0], results['b2'][0], APP)
    required = list(CYCLE_MARKER_KEYS)
    if windows:
        extra = evaluate_windows_markers(results['b1'][0], results['b2'][0], has_sumatra_installer(windows))
        markers.update(extra)
        required += list(extra)
    for label in results:
        extra = results[label][3].markers(first_start=label == 'b1', persistent=True)
        markers.update({'cycle_%s_%s' % (label, k): v for k, v in extra.items()})
        required += ['cycle_%s_%s' % (label, k) for k in extra]
    markers['panic'] = any('Kernel panic' in results[k][0] for k in results)
    passed = all(markers[k] for k in required) and not markers['panic'] and results['b1'][1] == 'powered-off' and results['b2'][1] == 'powered-off'
    summary = {'tag': tag, 'app': APP, 'seconds': {k: results[k][2] for k in results}, 'stop_reason': {k: results[k][1] for k in results},
               'markers': markers, 'passed': passed, 'image_sha256': img_sha,
               'ntsync_device': '[PASS] Windows synchronisation device' in results['b1'][0], 'hardware_validated': False,
               'scope': 'QEMU TCG virt, two boots of the real public image (grub.cfg test variant) with one persistent ext4 disk; boot 2 has no network card. No laptop behaviour is tested.'}
    res_path.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    print('--- BOOT 1 TAIL:'); print(seg(results['b1'][0], '===B1===', '===B1END===')[-2500:])
    print('--- BOOT 2 TAIL:'); print(seg(results['b2'][0], '===B2===', '===B2END===')[-2500:])
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
