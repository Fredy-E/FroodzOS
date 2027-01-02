#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Disposable QEMU boot of the firmware-free public image (run in the CachyOSBuilder distro; no real media).

A copy of the image is made and ONLY /boot/grub/grub.cfg inside the copy is replaced by a test variant (timeout 1, serial
console added to the kernel lines). Everything else (GRUB binary, UKIs, root squashfs) is the exact image under test.
QEMU virt is not the laptop: this proves the image boots, the identity and the pruning, not any hardware behaviour.

FZ_RECORDER=1 (or full) adds the smartlog-v3 recorder contract test: KESTREL-LOG-TARGET and Logs/ are injected into the
disposable stick, the guest prints one ===REC=== block, and the host asserts the markers. FZ_RECORDER=power sends an HMP
'quit' after the guest prints FZREC_POWER_READY and then reads the logs back from the stick image. The recorder itself is
implemented by another worker; the assertions follow the W4 section 15.3 layout and the FZ_LOG_* environment contract, and
the table below is the one place to adjust a marker.
"""
import hashlib, json, os, re, select, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qemu_login import Login, new_password, own_password  # noqa: E402

C = Path('/mnt/d/FroodzOS-ARM64/maverick-dev-candidate-20261110'); B = Path('/mnt/d/FroodzOS-build')
IMG = B / os.environ.get('FZ_IMG', 'FroodzOS-0.1.0-dev-maverick-arm64-83n3-nofw.img'); TEST = B / 'qemu-public-test.img'
EXPECT_BUILD = os.environ.get('FZ_EXPECT_BUILD', 'maverick-public-dev')
FW = Path('/mnt/d/FroodzOS-ARM64/testing/boot-failure/uefi-package/usr/share/qemu-efi-aarch64/QEMU_EFI.fd')
PERSIST_UUID = '7f3c2a10-4b5d-4e6f-8a9b-0c1d2e3f4a5b'  # fixed test UUID, same as qemu-cycle.py
REC = os.environ.get('FZ_RECORDER', '').strip().lower()
REC = 'full' if REC in ('1', 'full') else (REC if REC in ('power', 'unplug') else '')

ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
REC_BLOCK = re.compile(r'===REC===(.*?)===RECEND===', re.S)
REC_KV = re.compile(r'^([a-z0-9_]+)=(.*)$')


def clean_serial(text):
    return ANSI.sub('', text).replace('\r', '')


def parse_rec_block(text):
    match = REC_BLOCK.search(clean_serial(text))
    if not match:
        return {}
    values = {}
    for line in match.group(1).splitlines():
        hit = REC_KV.match(line.strip())
        if hit:
            values[hit.group(1)] = hit.group(2).strip()
    return values


def rec_int(values, key, default=0):
    try:
        return int(values.get(key, default))
    except (TypeError, ValueError):
        return default


def rec_bool(values, key):
    return str(values.get(key, '')).strip().lower() in ('1', 'true', 'yes', 'ok', 'active')


RECORDER_MARKERS = (
    {'name': 'block_found', 'required': True,
     'check': lambda kv: bool(kv)},
    {'name': 'recorder_service_active', 'required': True,
     'check': lambda kv: str(kv.get('service_active', '')).strip() == 'active'},
    {'name': 'recorder_started_early', 'required': True,
     'check': lambda kv: bool(rec_int(kv, 'userspace_monotonic_us') and rec_int(kv, 'recorder_started_monotonic_us')
                              and 0 <= rec_int(kv, 'recorder_started_monotonic_us') - rec_int(kv, 'userspace_monotonic_us') <= int(os.environ.get('FZ_REC_EARLY_US', '3000000')))},
    {'name': 'first_record_before_userspace', 'required': False,
     'check': lambda kv: bool(rec_int(kv, 'userspace_monotonic_us')
                              and rec_int(kv, 'first_record_uptime_ms') * 1000 <= rec_int(kv, 'userspace_monotonic_us'))},
    {'name': 'handover_gap_ok', 'required': False,
     'check': lambda kv: 0 <= rec_int(kv, 'handover_gap_ms') <= 2000},
    {'name': 'kmsg_stream_has_early_boot', 'required': True,
     'check': lambda kv: rec_bool(kv, 'kmsg_has_boot') and rec_int(kv, 'kmsg_bytes') > 0},
    {'name': 'journal_file_present', 'required': True,
     'check': lambda kv: rec_int(kv, 'journal_bytes') > 0},
    {'name': 'terminal_session_recorded', 'required': True,
     'check': lambda kv: rec_bool(kv, 'term_has_marker')},
    {'name': 'terminal_exit_code_recorded', 'required': True,
     'check': lambda kv: rec_bool(kv, 'term_has_exit')},
    {'name': 'terminal_redaction_applied', 'required': True,
     'check': lambda kv: rec_bool(kv, 'term_has_redacted') and not rec_bool(kv, 'term_has_secret')},
    {'name': 'redaction_marker_seen', 'required': True,
     'check': lambda kv: rec_bool(kv, 'redaction_seen')},
    {'name': 'size_cap_respected', 'required': True,
     'check': lambda kv: (rec_bool(kv, 'cap_ok')
                          and rec_int(kv, 'max_file_bytes') <= rec_int(kv, 'per_file_cap', 8 << 20)
                          and rec_int(kv, 'total_bytes') <= rec_int(kv, 'global_cap', 64 << 20))},
    {'name': 'free_space_guard_respected', 'required': True,
     'check': lambda kv: rec_bool(kv, 'guard_ok')
                         and rec_int(kv, 'free_after_kb') >= rec_int(kv, 'reserve_kb')},
    {'name': 'balanced_record_console_is_quiet', 'required': True,
     'check': lambda kv: (rec_int(kv, 'printk_console', 99) <= 4) if not rec_bool(kv, 'excess')
                         else rec_int(kv, 'printk_console') == 8},
    {'name': 'journald_forwarding_matches_level', 'required': True,
     'check': lambda kv: rec_bool(kv, 'excess') == (rec_int(kv, 'journald_forwards_kmsg') > 0)},
    {'name': 'no_false_oops_or_coredump_events', 'required': True,
     'check': lambda kv: rec_int(kv, 'false_alarm_events', 99) == 0},
    {'name': 'smartlog_started_once', 'required': True,
     'check': lambda kv: rec_int(kv, 'smartlog_starts', 99) == 1},
    {'name': 'ram_fallback_used', 'required': False,
     'check': lambda kv: rec_bool(kv, 'ram_fallback')},
    {'name': 'flood_cap_reached', 'required': False,
     'check': lambda kv: rec_bool(kv, 'flood_cap_reached')},
)


def evaluate_recorder_markers(text, table=RECORDER_MARKERS):
    values = parse_rec_block(text)
    markers = {}
    for row in table:
        try:
            markers[row['name']] = bool(row['check'](values))
        except Exception:
            markers[row['name']] = False
    markers['panic'] = 'Kernel panic' in text
    markers['raw'] = values
    return markers


def recorder_markers_pass(markers, table=RECORDER_MARKERS):
    required = [row['name'] for row in table if row.get('required')]
    return all(markers.get(name) for name in required) and not markers.get('panic')


POWERCUT_MARKERS = (
    {'name': 'powercut_ready_marker', 'required': True,
     'check': lambda text, files: 'FZREC_POWER_READY' in text},
    {'name': 'powercut_stream_files_present', 'required': True,
     'check': lambda text, files: files.get('stream_files', 0) > 0},
    {'name': 'powercut_logs_readable', 'required': True,
     'check': lambda text, files: files.get('complete_records', 0) > 0},
    {'name': 'powercut_alive_marker_present', 'required': False,
     'check': lambda text, files: files.get('alive_marker', False)},
)


def evaluate_powercut(text, files, table=POWERCUT_MARKERS):
    markers = {}
    for row in table:
        try:
            markers[row['name']] = bool(row['check'](text, files))
        except Exception:
            markers[row['name']] = False
    return markers


def powercut_markers_pass(markers, table=POWERCUT_MARKERS):
    return all(markers.get(row['name']) for row in table if row.get('required'))


def recorder_selftest_script():
    return r'''#!/bin/sh
# fz-recorder-selftest.sh <nonce> [target] [mode]
N=$1
T=${2:-/run/archiso/bootmnt}
MODE=${3:-full}
sleep 3
capture() { "$@" 2>/dev/null || true; }
R=$(ls -d "$T"/Logs/boot-* 2>/dev/null | sort | tail -1)
if [ -z "$R" ]; then R="$T"; fi
ACTIVE=$(capture systemctl is-active fz-smartlog)
[ -n "$ACTIVE" ] || ACTIVE=unknown
US=$(capture systemctl show -p UserspaceTimestampMonotonic --value)
ST=$(capture systemctl show -p ActiveEnterTimestampMonotonic --value fz-smartlog)
KBOOT=0
grep -R -q "Booting Linux" "$R/streams/kernel" 2>/dev/null && KBOOT=1
KB=$(find "$R/streams/kernel" -type f -exec du -cb {} + 2>/dev/null | awk 'END{print $1+0}')
JB=$(find "$R/streams/journal" -type f -exec du -cb {} + 2>/dev/null | awk 'END{print $1+0}')
TM=$(grep -R -q "FZREC_MARKER_$N" "$R/streams/terminal" 2>/dev/null && echo 1 || echo 0)
TE=0
grep -R -q -E '"exit"[[:space:]]*:[[:space:]]*[1-9]' "$R/streams/terminal" 2>/dev/null && TE=1
TS=$(grep -R -q "FZREC_SECRET_$N" "$R" 2>/dev/null && echo 1 || echo 0)
TR=$(grep -R -q -E "REDACTED|<redacted" "$R/streams/terminal" 2>/dev/null && echo 1 || echo 0)
FR=0
FIRST=$(head -1 "$R"/streams/kernel/000001.jsonl 2>/dev/null)
MONO=$(printf '%s' "$FIRST" | grep -o '"mono": *[0-9.]*' | grep -o '[0-9.]*$' | head -1)
[ -n "$MONO" ] && FR=$(printf '%s' "$MONO" | awk '{printf "%d", $1*1000}')
GAP=$(grep -o '"handover_gap_ms"[[:space:]]*:[[:space:]]*[0-9]*' "$R"/boot.json 2>/dev/null | grep -o '[0-9]*$' | head -1)
PER=${FZ_LOG_MAX_STREAM_BYTES:-8388608}
GLOBAL=${FZ_LOG_MAX_BOOT_BYTES:-67108864}
RES=${FZ_LOG_MIN_FREE_KB:-16384}
measure() {
  MAXF=$(find "$R" -type f -exec stat -c %s {} + 2>/dev/null | sort -n | tail -1)
  TOTAL=$(du -sb "$R" 2>/dev/null | awk '{print $1+0}')
  MAXF=${MAXF:-0}; TOTAL=${TOTAL:-0}
  if [ "$MAXF" -le "$PER" ] && [ "$TOTAL" -le "$GLOBAL" ]; then CAP_OK=1; else CAP_OK=0; fi
}
measure
FLOOD=0
if command -v fz-recorder >/dev/null 2>&1; then
  fz-recorder selftest flood --mb 200 --stream journal >/tmp/fz-rec-flood 2>&1 && FLOOD=1
elif command -v fz-smartlog >/dev/null 2>&1; then
  fz-smartlog selftest flood --mb 200 --stream journal >/tmp/fz-rec-flood 2>&1 && FLOOD=1
fi
FLOOD_CAP=0
grep -q 'cap_reached=1' /tmp/fz-rec-flood 2>/dev/null && FLOOD_CAP=1
measure
FREE=$(df -Pk "$T" 2>/dev/null | awk 'NR==2{print $4+0}')
FREE=${FREE:-0}
if [ "$FREE" -ge "$RES" ]; then GUARD=1; else GUARD=0; fi
RAMF=0
grep -R -q -E '"dest"[[:space:]]*:[[:space:]]*"ram"|where=ram' "$R" 2>/dev/null && RAMF=1
echo '===REC==='
echo "service_active=${ACTIVE:-unknown}"
echo "userspace_monotonic_us=${US:-0}"
echo "recorder_started_monotonic_us=${ST:-0}"
echo "first_record_uptime_ms=${FR:-0}"
echo "handover_gap_ms=${GAP:-0}"
echo "kmsg_has_boot=${KBOOT}"
echo "kmsg_bytes=${KB:-0}"
echo "journal_bytes=${JB:-0}"
echo "term_has_marker=${TM}"
echo "term_has_exit=${TE}"
echo "term_has_secret=${TS}"
echo "term_has_redacted=${TR}"
echo "max_file_bytes=${MAXF:-0}"
echo "total_bytes=${TOTAL:-0}"
echo "per_file_cap=${PER}"
echo "global_cap=${GLOBAL}"
echo "cap_ok=${CAP_OK:-0}"
echo "flood_supported=${FLOOD}"
echo "flood_cap_reached=${FLOOD_CAP}"
echo "free_after_kb=${FREE}"
echo "reserve_kb=${RES}"
echo "guard_ok=${GUARD:-0}"
echo "redaction_seen=${TR}"
echo "ram_fallback=${RAMF}"
PRC=$(cut -f1 /proc/sys/kernel/printk 2>/dev/null)
EXC=$(grep -qw 'fz_excess=1' /proc/cmdline && echo 1 || echo 0)
FWD=$(fz-record-journald --print 2>/dev/null | grep -c '^ForwardToKMsg=yes')
OOPS=$(ls "$R/events" 2>/dev/null | grep -c -e oops -e coredump)
STARTS=$(grep -c ' start where=' "$R/events.log" 2>/dev/null)
echo "printk_console=${PRC:-0}"
echo "excess=${EXC}"
echo "journald_forwards_kmsg=${FWD:-0}"
echo "false_alarm_events=${OOPS:-0}"
echo "smartlog_starts=${STARTS:-0}"
echo '===RECEND==='
echo '===RECDIAG==='
echo "R=$R"; ls /run/fz-smartlog 2>&1 | head; cat /run/fz-smartlog/env 2>&1 | head -12
find "$R" -maxdepth 3 2>/dev/null | head -40
capture fz-smartlog status | head -30
echo '===RECDIAGEND==='
if [ "$MODE" = power ] || [ "$MODE" = unplug ]; then
  MODE_UP=$(printf '%s' "$MODE" | tr 'a-z' 'A-Z')
  echo "FZREC_${MODE_UP}_READY"
  sleep 300
fi
'''


class HMP:
    def __init__(self, path, timeout=15):
        deadline = time.time() + timeout
        while time.time() < deadline and not os.path.exists(path):
            time.sleep(0.1)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)

    def cmd(self, text):
        self.sock.sendall((text + '\n').encode())
        time.sleep(0.2)
        try:
            return self.sock.recv(65536).decode('utf-8', 'replace')
        except socket.timeout:
            return ''

    def quit(self):
        return self.cmd('quit')

    def device_del(self, device_id):
        return self.cmd('device_del ' + device_id)


def read_recorder_tree(image, offset=True):
    """Read ::/Logs from a FAT image with mtools (no root, no mount)."""
    result = {'stream_files': 0, 'complete_records': 0, 'alive_marker': False, 'files': 0, 'error': ''}
    if not shutil.which('mcopy'):
        result['error'] = 'mtools mcopy not installed'
        return result
    temp = tempfile.mkdtemp(prefix='fzrec-read.')
    try:
        fs = str(image) + ('@@1M' if offset else '')
        proc = subprocess.run(['mcopy', '-s', '-n', '-i', fs, '::/Logs', temp],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            result['error'] = (proc.stdout + proc.stderr).strip()[:300]
            return result
        for path in sorted(Path(temp).rglob('*')):
            if not path.is_file():
                continue
            result['files'] += 1
            if path.name == 'alive.txt' or path.name == 'alive.json':
                result['alive_marker'] = True
            if path.parts and 'streams' in path.parts:
                result['stream_files'] += 1
                data = path.read_bytes()[:1 << 20]
                for line in data.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if path.suffix == '.jsonl':
                        try:
                            json.loads(line.decode('utf-8', 'replace'))
                            result['complete_records'] += 1
                        except ValueError:
                            continue
                    elif path.suffix == '.log':
                        if re.match(rb'^\d+,\d+,\d+,[^;]*;', line) or line.startswith(b'['):
                            result['complete_records'] += 1
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return result


def build_recorder_stick(fs):
    subprocess.run(['mmd', '-i', fs, '::/Logs'], check=False, capture_output=True)
    marker = B / 'KESTREL-LOG-TARGET.qemu-recorder'
    marker.write_text('KESTREL_A64_USB_CAPTURE_V1\n', encoding='ascii', newline='\n')
    subprocess.run(['mcopy', '-i', fs, '-o', str(marker), '::/KESTREL-LOG-TARGET'], check=True)
    script = B / 'fz-recorder-selftest.sh'
    script.write_text(recorder_selftest_script(), encoding='utf-8', newline='\n')
    subprocess.run(['mcopy', '-i', fs, '-o', str(script), '::/fz-recorder-selftest.sh'], check=True)


def build_qemu_command(test_img, nvme, waydroid, recorder, monitor, persist=False):
    drive = ['-drive', 'if=none,id=stick,format=raw' + ('' if recorder else ',snapshot=on') + ',file=' + str(test_img),
             '-device', 'usb-storage,drive=stick']
    cmd = ['qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a53', '-accel', 'tcg', '-m', '3072', '-smp', os.environ.get('FZ_SMP', '2'),
           '-bios', str(FW), '-device', 'qemu-xhci'] + drive + ['-nographic', '-no-reboot']
    if recorder:
        cmd += ['-drive', 'if=none,id=rectest,format=raw,cache=writeback,file=' + str(B / 'qemu-recorder-test-disk.img'),
                '-device', 'usb-storage,drive=rectest,id=rectest',
                '-monitor', 'unix:%s,server=on,wait=off' % monitor]
    else:
        cmd += ['-monitor', 'none']
    if nvme:
        cmd += ['-drive', 'if=none,id=nv,format=raw,snapshot=on,file=' + str(B / 'qemu-nvme-test.img'),
                '-device', 'nvme,drive=nv,serial=fztest']
    if persist:  # a throw-away ext4 disk labelled FROODZ_PERSIST, so fz-persist and fz-app run for real
        cmd += ['-drive', 'if=none,id=pers,format=raw,snapshot=on,file=' + str(B / 'qemu-persist-test.img'),
                '-device', 'usb-storage,drive=pers']
    return cmd


WINE_CMD = (b'echo ===WINE===; /opt/wine/bin/wine --version; echo WEBAPPS=$(fz-webapp --list | wc -l); echo BINFMT:$(ls /proc/sys/fs/binfmt_misc)END; '
            b'fz-wine-run --explain --sandbox none /run/archiso/bootmnt/fz-hello-a64.exe | grep "Compat layer"; '
            b'timeout 1200 fz-wine-run --sandbox bwrap /run/archiso/bootmnt/fz-hello-x64.exe; echo WINEX64RC=$?; '
            b'timeout 1200 fz-wine-run --sandbox bwrap /run/archiso/bootmnt/fz-hello-a64.exe; echo WINERC=$?; '
            b'cat ~/.local/state/fz-wine/logs/*.log | tail -n 4; echo ===WINEEND===\n')

# Chaffee (0.2): Open Anything, persistent apps and tools. Needs FZ_CHAFFEE=1 (adds a FROODZ_PERSIST disk and fz_persist=1).
CHAFFEE_CMD = (b'echo ===CHAFFEE===; fz-open --explain /run/archiso/bootmnt/fz-hello-a64.exe 2>&1 | head -n 6; echo EXPLAINRC=$?; '
               b'printf "x" > /tmp/fz-sample.zip; fz-open --dry-run --json /tmp/fz-sample.zip 2>&1 | head -n 3; '
               b'echo FLATPAK=$(flatpak --version 2>&1); command -v plasma-discover; pacman -Q flatpak flatpak-kcm discover 7zip 2>&1 | wc -l; '
               b'echo RESTOREUNIT=$(systemctl is-enabled fz-app-restore.service 2>&1); '
               b'echo PERSISTSVC=$(systemctl is-active fz-persist.service 2>&1); sudo -n journalctl -u fz-persist.service --no-pager 2>&1 | tail -n 12; '
               b'echo MNTS:; findmnt -rn -o TARGET | grep -E "^(/var/lib/flatpak|/var/cache/pacman/pkg|/var/lib/waydroid|/home/live)$"; '
               b'sudo -n fz-app status 2>&1 | head -n 12; echo STATUSRC=$?; sudo -n fz-app list 2>&1 | head -n 4; '
               b'sudo -n sh -c "FZ_PERSIST_DRY=1 FZ_CMDLINE=/proc/cmdline FZ_PERSIST_DEV=/dev/null FZ_PERSIST_USER=live FZ_PERSIST_HOME=/tmp/h FZ_PERSIST_MNT=/tmp/m fz-persist" > /tmp/fz-dry.txt 2>&1; echo DRYBINDS=$(grep -c "DRY mount --bind" /tmp/fz-dry.txt); '
               b'echo ===CHAFFEEEND===\n')


CHAFFEE_MARKER_KEYS = ('chaffee_open_explains_windows', 'chaffee_open_json', 'chaffee_flatpak_installed', 'chaffee_discover_installed',
                       'chaffee_restore_unit_enabled', 'chaffee_persist_mounted', 'chaffee_app_status_ok', 'chaffee_persist_binds_dry')


def evaluate_chaffee_markers(seg_text):
    """Marker table for the Chaffee (0.2) block; pure text parsing so tests can feed canned guest output."""
    s = seg_text
    return {
        'chaffee_open_explains_windows': 'EXPLAINRC=0' in s and bool(re.search(r'windows|wine', s, re.I)),
        'chaffee_open_json': '"command": "fz-open"' in s,
        'chaffee_flatpak_installed': bool(re.search(r'FLATPAK=Flatpak \d', s)),
        'chaffee_discover_installed': '/usr/bin/plasma-discover' in s and 'was not found' not in s,
        'chaffee_restore_unit_enabled': 'RESTOREUNIT=enabled' in s,
        'chaffee_persist_mounted': 'PERSISTSVC=active' in s and '/var/lib/flatpak' in s.split('MNTS:')[-1] and '/var/cache/pacman/pkg' in s.split('MNTS:')[-1],
        'chaffee_app_status_ok': 'STATUSRC=0' in s,
        'chaffee_persist_binds_dry': bool(re.search(r'DRYBINDS=([5-9]|[1-9][0-9])\b', s)),
    }


# Which menu entry really booted. Typed right after ===ID===: a sudo later in the list can swallow commands typed ahead.
ENTRY_CMD = (b'echo ===ENTRY===; cat /proc/cmdline; echo GETTY_$(systemctl is-active getty@tty1.service)_END; '
             b'echo GRAPHICS_$(systemctl is-active kestrel-graphics.service)_END; echo PERSIST_$(systemctl is-active fz-persist.service)_END; '
             b'echo HOMEMNT_$(findmnt -rn -o FSTYPE /home/live | head -n 1)_END; '
             b'echo SOUNDSKIP_$(grep -c "this is not an 83N3" /run/fz-sound-setup.log 2>/dev/null)_END; echo KREL_$(uname -r)_END; '
             b'pgrep -a agetty; echo ===ENTRYEND===\n')

PROVEN_RELEASE = '7.3.0-rc3'          # previous kernel: the shipped dspN2/tp UKIs
DEFAULT_RELEASE_PREFIX = '7.3.10'     # default kernel: froodzos-next.efi
ENTRY_MARKER_KEYS = ('entry_is_the_chosen_one', 'entry_kernel_ok', 'entry_command_line_seen', 'entry_console_ok', 'entry_persistence_ok',
                     'entry_failed_units_ok')

# Own password and firewall (0.5): what the running system really has, not what the files say.
SECURITY_CMD = (b'echo ===SEC===; sudo -n fz-firewall check; sudo -n nft list tables | head -5; sudo -n fz-password status; '
                b'echo ROOTSHELLS_$(ps -eo tty=,user=,comm= | grep -E "^tty[12] +root " | grep -vc agetty)_END; '
                b'echo OPENRULES_$(sudo -n sh -c "grep -rhE NOPASSWD:[[:space:]]*ALL /etc/sudoers /etc/sudoers.d --exclude=zz-fz-test" | grep -vc "^#")_END; '
                b'sudo -n fz-password test-window close; sudo -k; sudo -n true 2>/dev/null; echo CLOSEDRC_$?_END; echo ===SECEND===\n')


def evaluate_security_markers(text):
    closed = re.search(r'CLOSEDRC_(\d+)_END', text)
    shells = re.search(r'ROOTSHELLS_(\d+)_END', text)   # an automatic login replaces agetty, so processes are counted, not agetty options
    return {'firewall_on': 'firewall: ON' in text, 'password_is_set': 'user live: password set' in text,
            'no_root_shell_without_login': shells is not None and shells.group(1) == '0',
            'root_shell_seen': shells is not None and shells.group(1) != '0', 'no_open_sudo_rule': 'OPENRULES_0_END' in text,
            'window_closes_again': closed is not None and closed.group(1) != '0'}


# The failed units, then how many systemd counted: without that line, or with fewer names than it, nothing is proven.
UNITS_CMD = (b'echo ===UNITS===; systemctl is-enabled fz-touchpad; '
             b'out=$(systemctl --failed --no-legend) && { printf "%s\\n" "$out" | head -8; '
             b'echo FAILEDCOUNT_$(printf %s "$out" | grep -c .)_END; }\n')


def chosen_entry_words(cfg, index):
    """BOOT_IMAGE and options of the linux line of menu entry `index` (0-based); GRUB variables are left out.
    The two words that fz_pick_slot fills in get their copy A values: an untouched image always starts copy A."""
    blocks = re.split(r'(?m)^menuentry ', cfg)[1:]
    block = blocks[index] if index < len(blocks) else ''
    slot = re.search(r'(?ms)^function fz_pick_slot \{\n(.*?)^\}', cfg)
    for name in ('fz_uki_root', 'fz_archisolabel') if slot else ():
        first = re.search(r'(?m)^\s*set %s=(\S*)\s*$' % name, slot.group(1))
        if first:
            block = block.replace('$' + name, first.group(1))
    line = re.search(r'(?m)^\s*linux\s+(\S+)\s+(.*)$', block)
    return ['BOOT_IMAGE=' + line.group(1)] + [w for w in line.group(2).split() if not w.startswith('$')] if line else []


def entry_index_for(cfg, value):
    """0-based menu index for a number or a name: main/cycle, prev/next (previous kernel), recovery."""
    text = str(value)
    if re.fullmatch(r'\d+', text):
        return int(text)
    blocks = re.split(r'(?m)^menuentry ', cfg)[1:]
    if not blocks:
        raise ValueError('the menu has no entries')
    if text in ('main', 'cycle'):
        return 0
    if text == 'recovery':
        for index, block in enumerate(blocks):
            if re.search(r'--id fz_recovery\b', block.split('\n', 1)[0]):
                return index
        raise ValueError('the menu has no recovery entry (--id fz_recovery)')
    if text in ('prev', 'next'):
        for index, block in enumerate(blocks):
            head = block.split('\n', 1)[0]
            title = re.match(r"^'([^']*)'", head)
            if title and 'previous kernel' in title.group(1) and 'self-test' not in title.group(1):
                return index
        for index, block in enumerate(blocks):
            if re.search(r'(?m)^\s*linux\s+\S*/froodzos-next\.efi\s', block):
                if '--id ' not in block.split('\n', 1)[0]:
                    return index
        raise ValueError('the menu has no previous-kernel entry')
    raise ValueError('unknown menu entry name: %s (use a number, main, prev, next, recovery or cycle)' % text)


def evaluate_entry_markers(entry_text, units_text, persist_disk, chosen):
    """Markers for a run of a chosen menu entry: the booted command line must be that entry's and decides what else must
    be true. Pure text parsing."""
    line = re.search(r'(?m)^.*\barchisobasedir=.*$', entry_text)
    words = line.group(0).split() if line else []
    state = {}
    for key in ('GETTY', 'GRAPHICS', 'PERSIST', 'HOMEMNT', 'SOUNDSKIP'):
        hit = re.search(r'(?m)^%s_([a-z0-9-]*)_END' % key, entry_text)
        state[key] = hit.group(1) if hit else None
    seen = bool(words) and all(state[k] is not None for k in ('GETTY', 'GRAPHICS', 'PERSIST', 'HOMEMNT'))
    console = seen and ('kestrel_graphics=0' not in words or (state['GETTY'] == 'active' and state['GRAPHICS'] == 'inactive'))
    if 'fz_persist=1' in words:  # a keep-files entry is only proven with the disk plugged in and the home mounted from it
        persistence = seen and persist_disk and state['PERSIST'] == 'active' and state['HOMEMNT'] == 'ext4'
    else:  # nothing may be kept: no home mount from the persistence disk, even when one is plugged in
        persistence = seen and state['HOMEMNT'] == '' and state['PERSIST'] != 'active'
    failed = set(re.findall(r'(?m)^\W*(\S+\.[a-z]+)\s+(?:loaded|not-found|bad-setting|error|masked)\s+failed', units_text))
    count = re.search(r'(?m)^FAILEDCOUNT_(\d+)_END', units_text)
    listed = count is not None and int(count.group(1)) == len(failed)  # the listing finished and names every counted unit
    # fz_sound=1 on a machine that is not the 83N3 (the emulator): the sound setup refuses and its unit fails, on purpose
    expected = listed and failed == {'fz-sound-setup.service'} and 'fz_sound=1' in words and state['SOUNDSKIP'] == '1'
    release = re.search(r'(?m)^KREL_(\S+)_END', entry_text)
    newer = any(w.startswith('BOOT_IMAGE=') and w.endswith('/froodzos-next.efi') for w in chosen)
    # the default entries (froodzos-next.efi) run 7.3.10; the previous-kernel entries run 7.3.0-rc3
    kernel_ok = release is not None and (release.group(1).startswith(DEFAULT_RELEASE_PREFIX) if newer else release.group(1) == PROVEN_RELEASE)
    ours = lambda items: {w for w in items if w.startswith(('BOOT_IMAGE=', 'fz_', 'kestrel_'))}
    return {'entry_is_the_chosen_one': bool(chosen) and set(chosen) <= set(words) and ours(words) == ours(chosen),
            'entry_kernel_ok': kernel_ok, 'entry_command_line_seen': seen, 'entry_console_ok': console, 'entry_persistence_ok': persistence,
            'entry_failed_units_ok': seen and listed and (not failed or expected), 'entry_only_expected_failure': expected}


def startup_healthy(markers, jobs_text):
    """Good when the target was reached or systemd says running. "degraded" (finished, with a failed unit) counts only
    when that failure is the expected one; a start-up still in progress never does."""
    degraded = bool(re.search(r'(?m)^degraded\s*$', jobs_text))
    return markers['multi_user'] or markers['system_running'] or (degraded and markers.get('entry_only_expected_failure', False))


def main():
    if REC and os.environ.get('FZ_ENTRY'):
        sys.exit('FZ_ENTRY cannot be combined with FZ_RECORDER: a recorder run does not check which entry booted')
    tag = os.environ.get('FZ_TAG', 'public-image-qemu-1')
    log_path = C / 'output' / (tag + '.log')
    res_path = C / 'output' / (tag + '-result.json')
    log_path.parent.mkdir(parents=True, exist_ok=True)
    img_sha = hashlib.file_digest(IMG.open('rb'), 'sha256').hexdigest()
    CHAFFEE = os.environ.get('FZ_CHAFFEE') == '1'
    PERSIST_DISK = CHAFFEE or os.environ.get('FZ_PERSIST_DISK') == '1'  # the disk alone: only the booted entry's own options use it
    raw_cfg = (C / 'output' / os.environ.get('FZ_CFG', 'grub.cfg.public')).read_text(encoding='utf-8')
    entry_value = os.environ.get('FZ_ENTRY')
    try:
        entry_index = entry_index_for(raw_cfg, entry_value) if entry_value else None
    except ValueError as exc:
        sys.exit('FZ_ENTRY: %s' % exc)
    cfg = raw_cfg
    serial_opts = ' console=ttyAMA0,115200'
    if REC:
        serial_opts += ' fz_record=full kestrel_graphics=0'
    if CHAFFEE:
        serial_opts += ' fz_persist=1'
    if PERSIST_DISK:
        serial_opts += ' fz_persist_uuid=' + PERSIST_UUID
    chosen = chosen_entry_words(raw_cfg, entry_index) if entry_index is not None else []
    root_console = 'kestrel_graphics=0' in chosen  # the recovery entry: no question, live is locked, root on tty1 (here: on the serial line)
    if root_console:
        serial_opts += ' systemd.set_credential=agetty.autologin:root'
    if os.environ.get('FZ_EXTRA_CMDLINE'):
        serial_opts += ' ' + os.environ['FZ_EXTRA_CMDLINE']
    cfg = cfg.replace('set timeout=10', 'set timeout=1').replace(' kestrel_efilog=0', ' kestrel_efilog=0' + serial_opts)
    if entry_index is not None:  # boot another menu entry than the first one (0-based or a name)
        if 'set default=0' not in cfg:
            sys.exit('FZ_ENTRY needs a menu with "set default=0"')
        cfg = cfg.replace('set default=0', 'set default=%d' % entry_index)
    tcfg = B / 'grub.cfg.qemu'
    tcfg.write_text(cfg, encoding='utf-8', newline='\n')
    shutil.copyfile(IMG, TEST)
    fs = str(TEST) + '@@1M'
    subprocess.run(['mcopy', '-i', fs, '-o', str(tcfg), '::/boot/grub/grub.cfg'], check=True)
    NVME = os.environ.get('FZ_NVME') == '1'
    WD = os.environ.get('FZ_WAYDROID') == '1'
    WINE = os.environ.get('FZ_WINE') == '1'
    ENTRY = entry_index is not None
    if PERSIST_DISK:
        pimg = B / 'qemu-persist-test.img'
        pimg.unlink(missing_ok=True)
        with pimg.open('wb') as f:
            f.truncate(512 * 1024 * 1024)
        subprocess.run(['mkfs.ext4', '-q', '-F', '-L', 'FROODZ_PERSIST', '-U', PERSIST_UUID, str(pimg)],
                       check=True, capture_output=True)
    if WINE or CHAFFEE:
        for exe in ('fz-hello-a64.exe', 'fz-hello-x64.exe'):
            subprocess.run(['mcopy', '-i', fs, '-o', str(B / 'wine' / exe), '::/' + exe], check=True)
    if NVME:
        NVME_IMG = B / 'qemu-nvme-test.img'
        NVME_IMG.unlink(missing_ok=True)
        with NVME_IMG.open('wb') as f:
            f.truncate(64 * 1024 * 1024)
        subprocess.run(['sfdisk', str(NVME_IMG)], input=b'label: gpt\nstart=2048, size=60000\nstart=64000, size=60000\n',
                       check=True, capture_output=True)
    monitor = Path(os.environ.get('FZ_MONITOR_SOCKET', '/tmp/qemu-recorder-test.mon'))  # unix sockets cannot live on /mnt/d
    if REC:
        monitor.unlink(missing_ok=True)
        build_recorder_stick(fs)
        rec_disk = B / 'qemu-recorder-test-disk.img'
        rec_disk.unlink(missing_ok=True)
        with rec_disk.open('wb') as f:
            f.truncate(64 * 1024 * 1024)
        subprocess.run(['mkfs.vfat', '-F', '32', '-n', 'FZREC_TEST', str(rec_disk)], check=True, capture_output=True)
    cmd = build_qemu_command(TEST, NVME, WD, REC, monitor, PERSIST_DISK)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    start = time.monotonic(); out = b''; reason = 'deadline'; mu_at = None; typed = False; end_at = None; login_at = None
    nonce = 'qemu%06d' % (int(start) % 1000000)
    hmp = None
    typed_word = new_password()

    def write(data):
        proc.stdin.write(data); proc.stdin.flush()
    login = Login(write, typed_word, root_console)
    sent = False
    CMDS = [
            b'echo ===JOBS===; systemctl list-jobs --no-pager 2>&1 | head -20; systemctl is-system-running; echo ===JOBSEND===\n',
            b'echo ===ID===; grep -E "^(PRETTY_NAME|BUILD_ID|ID)=" /etc/os-release; uname -r; pacman -Q linux-froodzos-arm64; pacman -Q | wc -l\n',
            *([ENTRY_CMD] if entry_index is not None else []),
            b'echo ===PRUNED===; ls /usr/lib/firmware/updates 2>&1 | head -2; sudo -n ls -A /etc/pacman.d/gnupg/private-keys-v1.d | wc -l; ls /usr/lib/firmware | wc -l; ls /usr/lib/firmware/ath12k 2>&1 | head -3\n',
            b'echo ===PHASE1===; pacman -Q firefox 2>&1 | head -1; ls /usr/share/pixmaps | grep -c archlinux; grep -E "^(NAME|VERSION_ID|BUILD_ID)=" /usr/lib/os-release; pacman -Q ark okular gwenview vlc kate 2>&1 | wc -l; command -v 7zz unrar bsdtar; echo ===PHASE1END===\n',
            b'echo ===R3===; ls /opt/helium/helium /usr/local/bin/helium; ls /opt/zen 2>&1 | head -1; ls /opt/helium | wc -l; pacman -Q libreoffice-fresh elisa haruna mpv zen 2>&1 | grep -c "was not found"; pacman -Q chromium 2>&1 | head -1; pacman -Q falkon 2>&1 | head -1; ls /usr/lib/vlc/plugins/codec/libavcodec_plugin.so /usr/local/bin/fz-mount-image /etc/sysctl.d/90-froodzos-userns.conf; command -v udisksctl; grep -c chromium /etc/xdg/mimeapps.list; systemctl is-enabled fz-smartlog; ls /run/fz-smartlog | head -4; echo WALLET_$(grep -c "^exec .*--password-store=basic" /usr/local/bin/helium)_$(grep -c "^Enabled=false" /etc/xdg/kwalletrc); echo ===R3END===\n',
            b'echo ===DBCHECK===; pacman -Dk 2>&1 | tail -n 6; echo dbrc=$?\n',
            UNITS_CMD,
            b'echo ===SELFTEST===; sudo -n python3 /usr/local/sbin/fz-touchpad.py --selftest; echo rc=$?\n',
            *([b'echo ===NVME===; ls /dev/nvme0n1*; for d in /dev/nvme0n1*; do echo "$d RO=$(sudo -n blockdev --getro $d)"; done; sudo -n dd if=/dev/zero of=/dev/nvme0n1p1 bs=512 count=1 conv=notrunc >/dev/null 2>&1; echo DDRC=$?; udevadm info -q property -n /dev/nvme0n1p1 | grep UDISKS_; echo ===NVMEEND===\n'] if NVME else []),
            *([b'echo ===WD===; sudo -n fz-waydroid check 2>&1 | tail -n 22; sudo -n lsmod | grep -c binder_linux; sudo -n fz-waydroid init 2>&1 | tail -n 3; echo ===WDEND===\n'] if WD else []),
            *([WINE_CMD] if WINE else []),
            *([CHAFFEE_CMD] if CHAFFEE else []),
            SECURITY_CMD,
            b'echo ===MOUNTS===;findmnt -no SOURCE,FSTYPE / ; ls /run/archiso/bootmnt | head -8; echo ===END===\n']
    rec_cmds = [b'echo FZREC_MARKER_' + nonce.encode() + b'\n',
                b'false\n',
                b'echo "password=FZREC_SECRET_' + nonce.encode() + b'"\n',
                b'exit\n', b'SLEEP:20', b'live\n', typed_word.encode() + b'\n',
                b'sh /run/archiso/bootmnt/fz-recorder-selftest.sh ' + nonce.encode() + b' /run/archiso/bootmnt ' + REC.encode() + b'\n']
    with log_path.open('xb') as log:
        while time.monotonic() - start < (2400 if WINE else 1500) and proc.poll() is None:
            cleanw = re.sub(rb'\x1b\[[0-?]*[ -/]*[@-~]', b'', out)
            if login_at is None and b'login:' in cleanw: login_at = time.monotonic()
            stalled = mu_at is None and login_at is not None and time.monotonic() - login_at > 120
            if (stalled or (mu_at and time.monotonic() - mu_at > 25)) and not typed and b'login:' in cleanw:
                typed = True; login.begin()
            login.step(cleanw)
            if login.ready and not sent:
                sent = True; reason = 'logged-in'
                if REC:
                    if hmp is None:
                        try:
                            hmp = HMP(str(monitor))
                        except OSError as exc:
                            hmp = None
                            reason = 'monitor-connect-failed: %s' % exc
                    for line in rec_cmds:
                        if line.startswith(b'SLEEP:'):
                            time.sleep(int(line[6:])); continue
                        proc.stdin.write(line); proc.stdin.flush()
                        time.sleep(15 if line in (b'live\n', typed_word.encode() + b'\n') else 6)  # TCG guests need time between the login name and the password
                    end_at = time.monotonic() + 300
                else:
                    for line in CMDS:
                        proc.stdin.write(line); proc.stdin.flush(); time.sleep(12)
                    end_at = time.monotonic() + (1700 if WINE else 30)  # the Wine step creates a Wine prefix under TCG: minutes
            if REC and hmp and (b'FZREC_POWER_READY' in out or b'FZREC_UNPLUG_READY' in out) and reason == 'logged-in':
                time.sleep(6)
                if REC == 'power':
                    hmp.quit(); reason = 'power-cut'; end_at = time.monotonic() + 20
                else:
                    hmp.device_del('rectest'); reason = 'unplugged'; time.sleep(5)
                    proc.stdin.write(b'echo FZREC_UNPLUG_DONE\n'); proc.stdin.flush()
                    end_at = time.monotonic() + 30
            if not select.select([proc.stdout], [], [], 1)[0]:
                if end_at and time.monotonic() > end_at: break
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk: reason = 'eof'; break
            out += chunk; log.write(chunk); log.flush()
            clean = re.sub(rb'\x1b\[[0-?]*[ -/]*[@-~]', b'', out)
            if b'Falling back to interactive prompt' in out: reason = 'initramfs-mount-failure'; break
            if b'---[ end Kernel panic' in out: reason = 'kernel-panic'; break
            if WINE and not REC and out.count(b'===END===') >= 2: reason = 'wine-steps-done'; break  # the typed command line echoes the marker once
            if b'===RECDIAGEND===' in out and REC and REC == 'full': reason = 'recorder-selftest'; break
            if mu_at is None and re.search(rb'Reached target [^\r\n]*Multi-User System', clean): mu_at = time.monotonic()
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        out += proc.stdout.read()
    text = out.decode(errors='replace'); clean = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', text).replace('\r', '')
    seg = lambda a, b: clean[clean.rfind(a):clean.rfind(b)] if a in clean else ''
    booted = chosen_entry_words(raw_cfg, entry_index or 0)
    id_seg = seg('===ID===', '===PRUNED===')
    release_hits = re.findall(r'(?m)^(7\.3\.[0-9A-Za-z._-]+)\s*$', id_seg)
    booted_release = release_hits[-1] if release_hits else ''
    booted_new = any(w.startswith('BOOT_IMAGE=') and w.endswith('/froodzos-next.efi') for w in booted)
    markers = {
        'grub_started': 'GNU GRUB' in text or 'Booting' in text or 'EFI stub' in text,
        'multi_user': mu_at is not None,
        'system_running': bool(re.search(r'(?m)^running\s*$', seg('===JOBS===', '===JOBSEND==='))),  # systemd says running: no job left, the target was reached even when the console line was lost
        'logged_in_and_ran': '===END===' in clean,
        'identity_public_build': EXPECT_BUILD in clean and 'firmware-free public build' in clean,
        'no_firefox': "package 'firefox' was not found" in seg('===PHASE1===', '===PHASE1END==='),
        'no_arch_logo': '\n0\n' in seg('===PHASE1===', '===PHASE1END==='),
        'handlers_installed': '\n5\n' in seg('===PHASE1===', '===PHASE1END==='),
        'r3_chromium_no_falkon': ('/opt/helium/helium' in seg('===R3===', '===R3END===')) and ('No such file' in seg('===R3===', '===R3END===')) and ("package 'chromium' was not found" in seg('===R3===', '===R3END===')) and ("package 'falkon' was not found" in seg('===R3===', '===R3END===')),
        'r3_no_wallet': 'WALLET_1_1' in seg('===R3===', '===R3END==='),
        'r3_files': all(x in seg('===R3===', '===R3END===') for x in ('libavcodec_plugin.so', '/usr/local/bin/fz-mount-image', '90-froodzos-userns.conf', 'udisksctl')),
        'smartlog_running': 'enabled' in seg('===R3===', '===R3END===') and ('ready' in seg('===R3===', '===R3END===') or 'events.log' in seg('===R3===', '===R3END===')),
        'kernel_package_renamed': 'linux-froodzos-arm64 7.3.0rc3-1' in clean,
        'kernel_release_default': (booted_release.startswith(DEFAULT_RELEASE_PREFIX) if booted_new else booted_release == PROVEN_RELEASE),
        'no_vendor_firmware_dir': bool(re.search(r'===PRUNED===\s*\n[^\n]*No such file', clean)),
        'no_private_keyring_key': bool(re.search(r'===PRUNED===[^\n]*\n[^\n]*No such file[^\n]*\n[^\n]*\n?\s*0\b', clean)) or '\n0\n' in seg('===PRUNED===', '===DBCHECK==='),
        'selftest_pass': 'fz-touchpad: SELFTEST PASS' in clean,
        'panic': 'Kernel panic' in text,
    }
    if NVME:
        nv = seg('===NVME===', '===NVMEEND===')
        ros = re.findall(r'(/dev/nvme0n1\S*) RO=(\d)', nv)
        markers['nvme_all_read_only'] = len(ros) >= 3 and all(v == '1' for _, v in ros)
        markers['nvme_write_refused'] = bool(re.search(r'DDRC=[1-9]', nv))
        markers['nvme_hidden_from_udisks'] = 'UDISKS_AUTO=0' in nv and 'UDISKS_IGNORE' not in nv and 'ro,nosuid,nodev,noexec' in nv
    if WINE:
        wn = seg('===WINE===', '===WINEEND===')
        markers['wine_installed'] = 'wine-11.' in wn
        markers['webapps_listed'] = 'WEBAPPS=8' in wn
        bf = re.search(r'BINFMT:(.*?)END', wn)
        markers['wine_not_in_binfmt'] = bf is not None and not re.search(r'wine|PE|windows', bf.group(1), re.I)
        markers['wine_routes_arm64_native'] = 'Wine (native ARM64)' in wn
        markers['x64_runs_via_fex'] = 'WINEX64RC=7' in wn
        markers['wine_runs_arm64_pe'] = 'WINERC=7' in wn and 'hello from Windows ARM64 under Wine' in wn
    if CHAFFEE:
        markers.update(evaluate_chaffee_markers(seg('===CHAFFEE===', '===CHAFFEEEND===')))
    if ENTRY:
        markers.update(evaluate_entry_markers(seg('===ENTRY===', '===ENTRYEND==='), seg('===UNITS===', '===SELFTEST==='), PERSIST_DISK,
                                              chosen_entry_words(raw_cfg, entry_index)))
    security = login.markers(persistent=PERSIST_DISK and 'fz_persist=1' in booted)
    if not REC:
        found = evaluate_security_markers(seg('===SEC===', '===SECEND==='))
        security.update({'firewall_on': found['firewall_on'], 'recovery_root_shell_on_tty1': found['root_shell_seen']} if root_console
                        else {k: v for k, v in found.items() if k != 'root_shell_seen'} if own_password()
                        else {k: found[k] for k in ('firewall_on', 'no_root_shell_without_login')})
    markers.update(security)
    if WD:
        wd = seg('===WD===', '===WDEND===')
        markers['waydroid_binder_loads'] = 'binder filesystem: available' in wd
        markers['waydroid_tools_present'] = 'MISSING' not in wd and 'tool waydroid:' in wd
        markers['waydroid_init_needs_persist'] = 'no persistent partition' in wd.split('fz-waydroid init')[-1] or wd.count('no persistent partition') >= 2
    rec_markers = {}
    powercut = {}
    if REC:
        rec_markers = evaluate_recorder_markers(text)
        markers.update({k: v for k, v in rec_markers.items() if k != 'raw'})
        markers['recorder_raw'] = rec_markers.get('raw', {})
        if REC == 'power':
            powercut = evaluate_powercut(text, read_recorder_tree(TEST, offset=True))
            markers.update(powercut)
    if REC:
        passed = (markers['multi_user'] or login_at is not None) and recorder_markers_pass(rec_markers) and not markers['panic']  # TCG can reach the login prompt long before Multi-User (start jobs run for minutes)
        if REC == 'power':
            passed = passed and powercut_markers_pass(powercut)
    else:
        healthy = startup_healthy(markers, seg('===JOBS===', '===JOBSEND==='))
        passed = healthy and all(security.values()) and (not ENTRY or all(markers[k] for k in ENTRY_MARKER_KEYS)) and all(markers[k] for k in ('logged_in_and_ran', 'identity_public_build', 'kernel_package_renamed', 'kernel_release_default', 'selftest_pass', 'no_firefox', 'no_arch_logo', 'handlers_installed', 'r3_chromium_no_falkon', 'r3_files', 'r3_no_wallet', 'smartlog_running')) and not markers['panic'] and (not NVME or all(markers[k] for k in ('nvme_all_read_only', 'nvme_write_refused', 'nvme_hidden_from_udisks'))) and (not WD or all(markers[k] for k in ('waydroid_binder_loads', 'waydroid_tools_present', 'waydroid_init_needs_persist'))) and (not WINE or all(markers[k] for k in ('wine_installed', 'webapps_listed', 'wine_not_in_binfmt', 'wine_routes_arm64_native', 'x64_runs_via_fex', 'wine_runs_arm64_pe'))) and (not CHAFFEE or all(markers[k] for k in CHAFFEE_MARKER_KEYS))
    tail = clean[clean.rfind('===ID==='):] if '===ID===' in clean else clean[-3500:]
    summary = {'tag': tag, 'seconds': round(time.monotonic() - start, 1), 'stop_reason': reason, 'markers': markers, 'passed': passed,
               'image_sha256': img_sha, 'hardware_validated': False, 'recorder_mode': REC or None,
               'scope': 'QEMU TCG virt; the image under test is the real public image except grub.cfg (test variant: timeout 1, serial console). No laptop hardware behaviour is tested.'}
    if REC:
        summary['test_image'] = str(TEST)
        summary['recorder_contract'] = 'W4 section 15.3 streams + FZ_LOG_* environment; marker table in builder/public-image/qemu-public.py'
    res_path.write_text(json.dumps(summary, indent=2)); print(json.dumps(summary, indent=2)); print('--- GUEST OUTPUT:'); print(tail[:5000])
    if not REC:
        TEST.unlink(missing_ok=True)
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
