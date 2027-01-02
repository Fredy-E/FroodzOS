#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared helpers for the FroodzOS 0.4 diagnostics: results, reports and human prompts.

The reports mirror fz-accept: one JSON and one text file in the boot's Logs folder on the
stick (and a copy below the persistent partition).  Files are written through a temporary
file, fsync()ed and renamed, so a sudden power-off cannot leave a half-written report.
"""
import contextlib
import datetime
import glob
import json
import os
import re
import shlex
import signal
import struct
import subprocess
import sys
import time
import traceback

try:
    import fcntl
except ImportError:   # only the tests on Windows
    fcntl = None

PASS, FAIL, SKIP, INFO, INCOMPLETE = "pass", "fail", "skip", "info", "incomplete"
BOOTMNT = os.environ.get("FZ_DIAG_BOOTMNT", os.environ.get("FZ_ACCEPT_BOOTMNT", "/run/archiso/bootmnt"))
PERSIST = os.environ.get("FZ_DIAG_PERSIST", os.environ.get("FZ_PERSIST_MNT", "/run/fz-persist"))


class Interrupted(BaseException):
    """SIGTERM or SIGHUP: stop the steps, but still write the report."""


def catch_stop_signals():
    """Raise Interrupted for the first stop signal only.

    At a shutdown systemd signals every process of the unit and each wrapper then also stops its child, so the same
    process gets the signal twice; the second one must not cut off the report that the first one caused.
    """
    seen = []

    def stop(signum, _frame):
        if seen:
            return
        seen.append(signum)
        raise Interrupted("signal %d" % signum)

    for name in ("SIGTERM", "SIGHUP"):
        signum = getattr(signal, name, None)
        if signum is not None:
            try:
                signal.signal(signum, stop)
            except (ValueError, OSError):
                pass


@contextlib.contextmanager
def report_even_if_stopped(results, source, label):
    """Turn an interrupt or a crash in the steps into a failed result, so the caller still writes its report."""
    try:
        yield
    except (KeyboardInterrupt, Interrupted) as exc:
        add(results, "interrupt", label + " interrupted", FAIL,
            "interrupted (%s)" % (str(exc) or "Ctrl-C"), source=source)
    except Exception:  # noqa: BLE001 - a crash must still leave a report
        text = traceback.format_exc()
        print(text, file=sys.stderr, flush=True)
        add(results, "crash", label + " stopped on an internal error", FAIL,
            text.strip().splitlines()[-1], source=source)


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return default


def boot_id():
    return read("/proc/sys/kernel/random/boot_id").replace("-", "") or "unknown"


def board_name():
    for path in ("/sys/class/dmi/id/product_name", "/sys/firmware/devicetree/base/model"):
        text = read(path).replace("\x00", "").strip()
        if text:
            return text
    return "unknown"


def add(results, cid, title, status, detail="", source=None):
    item = {"id": cid, "title": title, "status": status, "detail": str(detail).strip()}
    if source:
        item["source"] = source
    results.append(item)
    mark = {PASS: "PASS", FAIL: "FAIL", SKIP: "skip", INFO: "info"}[status]
    line = "[%s] %s" % (mark, title)
    if detail:
        line += ": " + str(detail).strip().replace("\n", " | ")[:300]
    print(line, flush=True)
    return item


def verdict(results):
    counts = {PASS: 0, FAIL: 0, SKIP: 0, INFO: 0, INCOMPLETE: 0}
    required_skips = 0
    for result in results:
        if result.get("status") in counts:
            counts[result["status"]] += 1
        if result.get("required") and result.get("status") == SKIP:
            required_skips += 1
    counts[INCOMPLETE] = required_skips
    if counts[FAIL]:
        return "FAIL", counts
    if required_skips:
        return "INCOMPLETE", counts
    return "PASS", counts


def result_status(results, cid, source=None):
    for result in results:
        if result.get("id") == cid and (source is None or result.get("source") == source):
            return result.get("status")
    return None


def utc_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


GRAPHICS_STOP_UNIT = "kestrel-graphics.service"
DESKTOP_STOP_TEXT = ("the desktop's 80 C safety stop (%s) would close this whole session when the processor "
                     "passes 80 C, and the load heats it past that within about a minute" % GRAPHICS_STOP_UNIT)


def desktop_thermal_stop_active():
    """True while the desktop's 80 C graphics safety stop is watching this session.

    That stop ends the whole desktop session at 80 C, and the test shell with it, so the
    all-core load must not run inside the desktop.  FZ_DIAG_DESKTOP_STOP=1/0 forces the answer
    (tests).  If systemctl cannot answer, the stop is treated as not active.
    """
    forced = os.environ.get("FZ_DIAG_DESKTOP_STOP")
    if forced in ("0", "1"):
        return forced == "1"
    try:
        proc = subprocess.run(["systemctl", "is-active", GRAPHICS_STOP_UNIT], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return (proc.stdout or "").strip() in ("active", "activating")


def run(argv, timeout=30):
    """Run one command read-only and return (exit code, combined output)."""
    try:
        proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              errors="replace", timeout=timeout)
        return proc.returncode, (proc.stdout or "").strip()
    except OSError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, "timed out after %s s" % timeout


def tool_path(name, here=None):
    """The installed tool: PATH first (so a live image and a test harness agree), else next to the caller."""
    import shutil
    found = shutil.which(name)
    if found:
        return found
    if here:
        candidate = os.path.join(here, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return name


# -- the stick's one-shot "next menu entry" (GRUB environment block) --------------------------------
# The stick's menu reads boot/grub/grubenv; when it holds next_entry=<menu id>, GRUB boots that entry
# once and clears the value (see the head of grub.cfg).  Only the stick is written, never the firmware.
GRUBENV_SIZE = 1024
GRUBENV_HEADER = "# GRUB Environment Block\n"
WINDOWS_ENTRY_ID = "fz_windows"   # the menu entry that hands over to the internal disk's Windows Boot Manager
SELFTEST_ENTRY_ID = "fz_selftest"   # the release menu's 0.4 self-test entry (kernel line with fz_test_autorun=1)
PREV_SELFTEST_ENTRY_ID = "fz_selftest_prev"   # the same test on the previous kernel (its kernel line carries fz_entry=fz_selftest_prev)
NEXT_SELFTEST_ENTRY_ID = "fz_selftest_next"   # older test sticks: the same test on the then-newer kernel (fz_entry=fz_selftest_next)
RECOVERY_ENTRY_ID = "fz_recovery"   # the release menu's text-console recovery entry (kernel line with fz_recovery_autorun=1)

# -- copy A while copy B runs -------------------------------------------------------------------------
# Copy A (label KESTREL_A64) holds the menu, grubenv, FroodzOS-autorun and add-ons; copy B (FROODZ_B)
# holds only the system files.  Tests and Windows requests always live on copy A.  When B runs, copy A
# is found by exact label on the SAME disk and mounted at this root-only folder only inside copy_a().
COPY_A_LABEL = "KESTREL_A64"
COPY_B_LABEL = "FROODZ_B"
COPY_A_DIR = "/run/froodzos/copy-a"
COPY_A_MODE = 0o700
COPY_A_TIMEOUT = 60
_COPY_A_OPEN = {"path": None, "device": None, "write": False, "depth": 0}
_STICK_LOCK = {"path": None, "handle": None, "depth": 0}


class CopyARefused(Exception):
    """Copy A cannot be located safely; the message says why."""


class StickLockError(CopyARefused):
    """The stick-wide change lock could not be taken; the message says why."""


@contextlib.contextmanager
def stick_lock(timeout=1800, sleep=time.sleep, clock=time.monotonic):
    """One exclusive stick change lock (FZ_UPDATE_LOCK), re-entrant within this process."""
    if fcntl is None:
        yield
        return
    path = os.environ.get("FZ_UPDATE_LOCK", "/run/fz-update.lock")
    state = _STICK_LOCK
    if state["depth"] > 0:
        if state["path"] != path:
            raise StickLockError("another stick lock is already held in this process (%s); refused" % state["path"])
        state["depth"] += 1
        try:
            yield
        finally:
            state["depth"] -= 1
        return
    try:
        handle = open(path, "a")
    except OSError as exc:
        raise StickLockError("cannot open the update lock: %s" % exc)
    end = clock() + timeout
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if clock() >= end:
                    raise StickLockError("another fz-update command is still changing the stick; try again later")
                sleep(1)
    except BaseException:
        handle.close()
        raise
    state.update(path=path, handle=handle, depth=1)
    try:
        yield
    finally:
        state.update(path=None, handle=None, depth=0)
        try:
            handle.close()
        except OSError:
            pass


def _norm_dev(value):
    return value[5:] if value.startswith("/dev/") else value


def _internal_disk(disk):
    return re.fullmatch(r"(nvme\d+n\d+|mmcblk\d+|loop\d+|ram\d+|zram\d+)", disk) is not None


def _cmdline_label():
    path = os.environ.get("FZ_DIAG_CMDLINE", "/proc/cmdline")
    for word in read(path).split():
        if word.startswith("archisolabel="):
            return word.split("=", 1)[1]
    return None


def _parse_lsblk(text):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = {}
        for match in re.finditer(r'([A-Z0-9_]+)="([^"]*)"', line):
            fields[match.group(1)] = match.group(2)
        if "NAME" in fields:
            rows.append({"name": fields.get("NAME", ""), "pkname": fields.get("PKNAME", ""),
                         "label": fields.get("LABEL", ""), "uuid": fields.get("UUID", "")})
    return rows


def _read_lsblk():
    inline = os.environ.get("FZ_DIAG_LSBLK_OUTPUT")
    if inline is not None:
        return _parse_lsblk(inline)
    path = os.environ.get("FZ_DIAG_LSBLK_OUTPUT_FILE")
    if path:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return _parse_lsblk(fh.read())
        except OSError as exc:
            raise CopyARefused("cannot read lsblk output: %s" % exc)
    command = os.environ.get("FZ_DIAG_LSBLK", "lsblk")
    rc, out = run([command, "-P", "-p", "-n", "-o", "NAME,PKNAME,LABEL,UUID"], timeout=30)
    if rc != 0:
        raise CopyARefused("cannot list partitions (%s)" % (out or "lsblk exit %s" % rc))
    return _parse_lsblk(out)


def _mount_entries():
    path = os.environ.get("FZ_DIAG_MOUNTS", "/proc/mounts")
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError as exc:
        raise CopyARefused("cannot read the mount table: %s" % exc)
    entries = []
    for line in lines:
        fields = line.split()
        if len(fields) >= 2:
            entries.append((fields[0], fields[1]))
    return entries


def _boot_device(bootmnt):
    forced = os.environ.get("FZ_DIAG_BOOT_DEV")
    if forced:
        return forced
    for source, mountpoint in _mount_entries():
        if os.path.normpath(mountpoint) != os.path.normpath(bootmnt):
            continue
        if os.path.islink(source):
            source = os.path.realpath(source)
        if not source.startswith("/dev/"):
            raise CopyARefused("boot medium source %s is not a block device" % source)
        return source
    raise CopyARefused("the boot medium is not mounted at %s" % bootmnt)


def _mount_source(mountpoint):
    try:
        entries = _mount_entries()
    except CopyARefused:
        return None
    for source, mounted in entries:
        if os.path.normpath(mounted) == os.path.normpath(mountpoint):
            return source
    return None


def _mounted_copy_a_plan():
    boot_dev = _boot_device(BOOTMNT)
    rows = _read_lsblk()
    by_name = {_norm_dev(row["name"]): row for row in rows}
    boot_rec = by_name.get(_norm_dev(boot_dev))
    if boot_rec is None:
        raise CopyARefused("boot medium device %s is not listed by lsblk" % boot_dev)
    boot_disk = _norm_dev(boot_rec["pkname"]) or _norm_dev(boot_rec["name"])
    if boot_rec["label"] == COPY_A_LABEL:
        raise CopyARefused("the boot medium label does not match the running copy")
    if boot_rec["label"] != COPY_B_LABEL:
        raise CopyARefused("running boot partition has label %r, expected %s or %s"
                           % (boot_rec["label"], COPY_A_LABEL, COPY_B_LABEL))
    if _internal_disk(boot_disk):
        raise CopyARefused("running copy B is on an internal disk (%s); refused" % boot_disk)
    same, other, internal_other = [], [], []
    for row in rows:
        if row["label"] != COPY_A_LABEL:
            continue
        disk = _norm_dev(row["pkname"]) or _norm_dev(row["name"])
        if disk == boot_disk:
            same.append(row)
        elif _internal_disk(disk):
            internal_other.append(disk)
        else:
            other.append(disk)
    if len(same) > 1:
        raise CopyARefused("more than one partition labelled %s on the boot disk" % COPY_A_LABEL)
    if not same:
        if internal_other:
            raise CopyARefused("partition labelled %s is on an internal disk (%s); refused"
                               % (COPY_A_LABEL, sorted(set(internal_other))[0]))
        if other:
            raise CopyARefused("partition labelled %s is on another disk (%s), not the boot stick disk; refused"
                               % (COPY_A_LABEL, sorted(set(other))[0]))
        raise CopyARefused("no partition with exact label %s on the boot disk" % COPY_A_LABEL)
    record = same[0]
    if _norm_dev(record["name"]) == _norm_dev(boot_dev):
        raise CopyARefused("copy A is the running boot device; refused")
    return {"path": COPY_A_DIR, "direct": False, "device": record["name"]}


def running_copy_b():
    """True only when the kernel command line selects FROODZ_B; any other label is treated as today (BOOTMNT)."""
    return _cmdline_label() == COPY_B_LABEL


def _copy_a_plan():
    if not running_copy_b():
        return {"path": BOOTMNT, "direct": True}
    return _mounted_copy_a_plan()


def _root_ok():
    geteuid = getattr(os, "geteuid", None)
    return geteuid is None or geteuid() == 0


def _ensure_copy_a_dir():
    path = COPY_A_DIR
    if os.path.lexists(path) and not os.path.isdir(path):
        raise CopyARefused("%s exists and is not a directory; refused" % path)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.makedirs(path, mode=COPY_A_MODE, exist_ok=True)
        os.chmod(path, COPY_A_MODE)
    except OSError as exc:
        raise CopyARefused("cannot prepare %s: %s" % (path, exc))


def _sync_filesystem():
    sync = getattr(os, "sync", None)
    if sync is not None:
        try:
            sync()
        except OSError:
            pass


@contextlib.contextmanager
def _copy_a_context(plan, write):
    if plan["direct"]:
        yield plan["path"]
        return
    state = _COPY_A_OPEN
    if state["path"] is not None:
        if state["path"] != plan["path"] or _norm_dev(state["device"]) != _norm_dev(plan["device"]):
            raise CopyARefused("copy A is already open for another medium in this process; refused")
        if write and not state["write"]:
            raise CopyARefused("copy A is already open read-only in this process; a nested write is refused")
        state["depth"] += 1
        try:
            yield state["path"]
        finally:
            state["depth"] -= 1
        return
    if not _root_ok():
        raise CopyARefused("copy A is root-only at %s; refused" % plan["path"])
    with stick_lock():
        if _mount_source(plan["path"]) is not None:
            raise CopyARefused("another mount is already at %s; refused" % plan["path"])
        _ensure_copy_a_dir()
        options = "noatime,rw" if write else "noatime,ro"
        rc, out = run(["mount", "-o", options, plan["device"], plan["path"]], timeout=COPY_A_TIMEOUT)
        if rc != 0:
            raise CopyARefused("cannot mount copy A (%s) at %s: %s"
                               % (plan["device"], plan["path"], out or "exit %s" % rc))
        state.update(path=plan["path"], device=plan["device"], write=bool(write), depth=1)
        try:
            yield plan["path"]
        finally:
            try:
                try:
                    _sync_filesystem()
                finally:
                    rc, out = run(["umount", plan["path"]], timeout=COPY_A_TIMEOUT)
                    if rc != 0:
                        sys.stderr.write("fz_diag: warning: could not unmount copy A at %s: %s\n"
                                         % (plan["path"], out or "exit %s" % rc))
            finally:
                state.update(path=None, device=None, write=False, depth=0)


@contextlib.contextmanager
def copy_a(write=False):
    """Copy A for one operation: BOOTMNT as today unless copy B runs, then locked, mounted and unmounted."""
    plan = _copy_a_plan()
    with _copy_a_context(plan, write) as folder:
        yield folder


def grubenv_encode(variables):
    """A 1024-byte GRUB environment block holding these variables (names and values: plain ASCII)."""
    body = "".join("%s=%s\n" % (name, value) for name, value in sorted(variables.items()))
    block = GRUBENV_HEADER + body
    if len(block) > GRUBENV_SIZE or not block.isascii() or "#" in body:
        raise ValueError("variables do not fit a GRUB environment block")
    return (block + "#" * (GRUBENV_SIZE - len(block))).encode("ascii")


def grubenv_decode(data):
    """The variables of a GRUB environment block, or None when the bytes are not one."""
    if len(data) != GRUBENV_SIZE or not data.startswith(GRUBENV_HEADER.encode("ascii")):
        return None
    out = {}
    for line in data[len(GRUBENV_HEADER):].decode("ascii", "replace").split("\n"):
        name, sep, value = line.partition("=")
        if sep and name and not name.startswith("#"):
            out[name] = value
    return out


def _copy_a_grub_cfg():
    try:
        with copy_a(write=False) as folder:
            return read(os.path.join(folder, "boot", "grub", "grub.cfg"))
    except CopyARefused:
        return ""


def selftest_entry_id(cmdline=None):
    """The menu entry of the running self-test: the second half must start on the same kernel as the first."""
    words = (read("/proc/cmdline") if cmdline is None else cmdline).split()
    for ident in (PREV_SELFTEST_ENTRY_ID, NEXT_SELFTEST_ENTRY_ID):
        if "fz_entry=" + ident in words:
            return ident
    return SELFTEST_ENTRY_ID


def selftest_entry_available():
    """True when the stick's menu has the self-test entry (the release menu); older test menus start the test entry by default."""
    return ("--id %s " % selftest_entry_id()) in _copy_a_grub_cfg()


def windows_entry_available():
    """True when the stick's menu has the entry that boots the internal disk's Windows."""
    return ("--id %s" % WINDOWS_ENTRY_ID) in _copy_a_grub_cfg()


def recovery_entry_available():
    """True when the stick's menu has the text-console recovery entry the opt-in B3 leg restarts into."""
    return ("--id %s" % RECOVERY_ENTRY_ID) in _copy_a_grub_cfg()


def _update_grubenv(change):
    """Read copy A's grubenv, apply change(variables), write it back in place and check it; (ok, why)."""
    try:
        plan = _copy_a_plan()
    except CopyARefused as exc:
        return False, str(exc)
    try:
        with _copy_a_context(plan, True) as folder:
            path = os.path.join(folder, "boot", "grub", "grubenv")
            if plan["direct"]:
                if not os.path.ismount(BOOTMNT):
                    return False, "the boot medium is not mounted (%s)" % BOOTMNT
                if not os.access(os.path.dirname(path), os.W_OK):
                    return False, "the boot medium is read-only"
            variables = {}
            if os.path.exists(path):
                try:
                    with open(path, "rb") as fh:
                        variables = grubenv_decode(fh.read())
                except OSError as exc:
                    return False, "cannot read %s: %s" % (path, exc)
            if variables is None:
                variables = {}  # not a valid block: start a clean one (GRUB would ignore it anyway)
            change(variables)
            try:
                block = grubenv_encode(variables)
            except ValueError as exc:
                return False, "cannot write %s: %s" % (path, exc)
            try:
                with open(path, "wb") as fh:
                    fh.write(block)
                    fh.flush()
                    os.fsync(fh.fileno())
                with open(path, "rb") as fh:
                    ok = grubenv_decode(fh.read()) == variables
            except (OSError, ValueError) as exc:
                return False, "cannot write %s: %s" % (path, exc)
            return (True, "") if ok else (False, "the grubenv block did not read back as written")
    except CopyARefused as exc:
        return False, str(exc)


def menu_one_shot(variables, entry):
    """Put the menu's one-shot setting into these grubenv variables.  A test entry is an unattended start, so it is
    marked fz_return=1 (the menu then arms crash restarts and the watchdog, and fz-return brings the laptop back to
    Windows); the Windows entry is not a FroodzOS start."""
    variables["next_entry"] = entry
    if entry == WINDOWS_ENTRY_ID:
        variables.pop("fz_return", None)
    else:
        variables["fz_return"] = "1"


def menu_no_one_shot(variables):
    variables.pop("next_entry", None)
    variables.pop("fz_return", None)


def set_next_boot_entry(entry):
    """Make the stick's menu boot this entry once on the next start of the stick (never touches the firmware)."""
    return _update_grubenv(lambda variables: menu_one_shot(variables, entry))


def clear_next_boot_entry():
    return _update_grubenv(menu_no_one_shot)


RETURN_STAY = os.environ.get("FZ_RETURN_STAY", "/run/fz-return.stay")


def keep_here():
    """This start was asked to stay on: tell fz-return not to bring the laptop back to Windows."""
    try:
        with open(RETURN_STAY, "w", encoding="ascii") as fh:
            fh.write("stay\n")
    except OSError:
        pass


def arrange_windows_restart():
    """True when a plain restart now ends in Windows: the firmware does that by itself, or the stick's menu is set to
    start the internal disk's Windows."""
    if windows_boots_next():
        clear_next_boot_entry()
        return True
    return bool(windows_entry_available() and set_next_boot_entry(WINDOWS_ENTRY_ID)[0])


# -- the firmware's one-time start (UEFI BootNext), used by One-Shot BootNext -------------------------
# Windows makes ONE firmware entry for the test stick (it stays out of the boot order) and starts it once.  The
# one-boot test needs the stick twice (it restarts between its two halves) and the firmware has used the first
# one-time start up by then, so the stick arms it once more itself, right before that restart.
# The ONLY firmware variable written anywhere here is BootNext, and only when this very boot was started from
# that entry.  BootOrder, Timeout and every Boot#### variable are read, never written.
EFI_GLOBAL_GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
EFIVARS = os.environ.get("FZ_DIAG_EFIVARS", "/sys/firmware/efi/efivars")
ONE_SHOT_ENTRY_NAME = "FroodzOS test stick (one-shot)"   # the description tools/fz-stick-test.ps1 gives the entry
ONE_SHOT_ENTRY_FILE = "\\EFI\\BOOT\\BOOTAA64.EFI"
EFI_VARIABLE_ATTRIBUTES = 0x7     # NON_VOLATILE | BOOTSERVICE_ACCESS | RUNTIME_ACCESS, as BootNext is defined
LOAD_OPTION_ACTIVE = 0x1
WINDOWS_BOOT_FILE = "\\bootmgfw.efi"


def efivar_path(name):
    return os.path.join(EFIVARS, "%s-%s" % (name, EFI_GLOBAL_GUID))


def efivar_read(name):
    """(attributes, data) of one UEFI global variable; None when it is absent or cannot be read."""
    try:
        with open(efivar_path(name), "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    if len(raw) < 4:
        return None
    return struct.unpack("<I", raw[:4])[0], raw[4:]


def efivar_u16(name):
    """The value of a one-number variable (BootCurrent, BootNext); None when absent or not exactly 2 bytes."""
    var = efivar_read(name)
    return struct.unpack("<H", var[1])[0] if var and len(var[1]) == 2 else None


def parse_load_option(data):
    """An EFI_LOAD_OPTION as {"attributes", "description", "files"}; files are the file-path nodes of its device
    path (for example \\EFI\\BOOT\\BOOTAA64.EFI).  None when the bytes are not a well-formed option."""
    if len(data) < 8:
        return None
    attributes, path_length = struct.unpack("<IH", data[:6])
    pos = 6
    units, terminated = [], False
    while pos + 2 <= len(data):
        unit = data[pos:pos + 2]
        pos += 2
        if unit == b"\0\0":
            terminated = True
            break
        units.append(unit)
    end = pos + path_length
    if not terminated or end > len(data):
        return None
    files = []
    while pos + 4 <= end:
        node_type, sub_type = data[pos], data[pos + 1]
        length = struct.unpack("<H", data[pos + 2:pos + 4])[0]
        if length < 4 or pos + length > end:
            return None
        if node_type == 0x7F:          # end of the device path
            break
        if node_type == 4 and sub_type == 4:   # media: file path
            files.append(data[pos + 4:pos + length].decode("utf-16-le", "replace").rstrip("\0"))
        pos += length
    return {"attributes": attributes, "description": b"".join(units).decode("utf-16-le", "replace"), "files": files}


def boot_entries():
    """{number: option} for every Boot#### variable the firmware holds (read only)."""
    found = {}
    try:
        names = os.listdir(EFIVARS)
    except OSError:
        return found
    for name in names:
        match = re.fullmatch(r"Boot([0-9A-F]{4})-([0-9A-Fa-f-]{36})", name)
        if not match or match.group(2).lower() != EFI_GLOBAL_GUID:
            continue
        var = efivar_read("Boot" + match.group(1))
        option = parse_load_option(var[1]) if var else None
        if option:
            found[int(match.group(1), 16)] = option
    return found


def find_one_shot_entry(entries=None):
    """(number, "") of the test stick's one-shot entry, or (None, why).  It must exist exactly once, be active and
    start the stick's removable-media loader."""
    entries = boot_entries() if entries is None else entries
    wanted = ONE_SHOT_ENTRY_FILE.lower()
    matches = sorted(number for number, option in entries.items()
                     if option["description"] == ONE_SHOT_ENTRY_NAME and option["attributes"] & LOAD_OPTION_ACTIVE
                     and any(name.lower() == wanted for name in option["files"]))
    if len(matches) == 1:
        return matches[0], ""
    if not matches:
        return None, ("the firmware has no active '%s' entry (tools\\fz-stick-test.ps1 on Windows makes it)"
                      % ONE_SHOT_ENTRY_NAME)
    return None, "the firmware has %d entries named '%s'; none was chosen" % (len(matches), ONE_SHOT_ENTRY_NAME)


def _write_efivar(name, attributes, data):
    """Create one variable in efivarfs.  The kernel wants the attributes and the data in ONE write()."""
    payload = struct.pack("<I", attributes) + data
    fd = os.open(efivar_path(name), os.O_WRONLY | os.O_CREAT, 0o644)
    try:
        if os.write(fd, payload) != len(payload):
            raise OSError("short write")
    finally:
        os.close(fd)


def _remove_efivar(name):
    """Delete one variable from efivarfs (files there can carry the immutable flag: clear it first)."""
    path = efivar_path(name)
    try:
        os.unlink(path)
        return True
    except PermissionError:
        pass
    except OSError:
        return False
    try:
        import fcntl
        fd = os.open(path, os.O_RDONLY)
        try:
            flags = struct.unpack("l", fcntl.ioctl(fd, 0x80086601, struct.pack("l", 0)))[0]   # FS_IOC_GETFLAGS
            fcntl.ioctl(fd, 0x40086602, struct.pack("l", flags & ~0x10))                       # FS_IOC_SETFLAGS, no immutable
        finally:
            os.close(fd)
        os.unlink(path)
        return True
    except (OSError, ImportError):
        return False


def arm_one_shot_restart():
    """Set BootNext to the one-shot entry this boot was started from, so the next restart starts the stick once
    more.  Writes nothing unless ALL hold: the firmware variables are readable, the entry exists exactly once,
    BootCurrent says this boot was started from it, and no other one-time start is set.  Returns (ok, why)."""
    if not os.path.isdir(EFIVARS):
        return False, "the firmware variables are not available on this system"
    number, why = find_one_shot_entry()
    if number is None:
        return False, why
    current = efivar_u16("BootCurrent")
    if current != number:
        return False, ("this boot was not started from the one-shot entry (started from %s; the entry is Boot%04X)"
                       % ("an unknown entry" if current is None else "Boot%04X" % current, number))
    if boot_next_set():
        # a variable that exists but cannot be read counts as "someone else's": never written over
        if efivar_u16("BootNext") == number:
            return True, ""            # already armed for this entry
        return False, "another one-time start is already set (or cannot be read); it was left as it is"
    data = struct.pack("<H", number)
    try:
        _write_efivar("BootNext", EFI_VARIABLE_ATTRIBUTES, data)
    except OSError as exc:
        return False, "the firmware refused the write (%s)" % exc
    after = efivar_read("BootNext")
    if not after or after[1] != data:
        _remove_efivar("BootNext")     # nothing was set before this write, so whatever is there now is ours
        return False, "the one-time start did not read back as written; it was taken back"
    return True, ""


def boot_next_set():
    """True when a BootNext variable exists at all (even one that cannot be read)."""
    return os.path.lexists(efivar_path("BootNext"))


def disarm_one_shot_restart():
    """Remove BootNext again, but only while it still points at the one-shot entry (the restart did not happen)."""
    number, _ = find_one_shot_entry()
    if number is None or efivar_u16("BootNext") != number:
        return False
    return _remove_efivar("BootNext")


def windows_boots_next():
    """True when the firmware itself starts the internal disk's Windows on the next restart (read only): no one-time
    start is set and the first entry of the boot order is an active entry that runs bootmgfw.efi."""
    if efivar_read("BootNext") is not None:
        return False
    order = efivar_read("BootOrder")
    if not order or len(order[1]) < 2:
        return False
    first = struct.unpack("<H", order[1][:2])[0]
    option = boot_entries().get(first)
    return bool(option and option["attributes"] & LOAD_OPTION_ACTIVE
                and any(name.lower().endswith(WINDOWS_BOOT_FILE) for name in option["files"]))


def stick_read_only():
    """True when the boot stick is mounted read-only right now."""
    return bool(os.statvfs(BOOTMNT).f_flag & os.ST_RDONLY)


def ensure_stick_writable():
    """The boot leaves the stick read-only unless its boot logger was switched on by a marker file on the stick; a run
    that was asked for must not depend on that file, so make the mounted boot stick writable here.  Returns (ok, why).
    Only the stick FroodzOS was started from is touched, and fz-bootmnt-ro makes it read-only again at shutdown."""
    if not os.path.ismount(BOOTMNT):
        return False, "the boot medium is not mounted (%s)" % BOOTMNT
    try:
        if not stick_read_only():
            return True, ""
        rc, out = run(["mount", "-o", "remount,rw", BOOTMNT], timeout=60)
        if rc == 0 and not stick_read_only():
            return True, ""
    except OSError as exc:
        return False, "cannot check the boot stick (%s)" % exc
    return False, "the boot stick is read-only and could not be made writable (%s)" % (out or "exit %s" % rc)


def _boot_log_dirs(create=False):
    if not os.path.ismount(BOOTMNT):
        return []  # a leftover directory is in RAM: a report there would be lost
    ident = boot_id()
    matches = [p for p in glob.glob(os.path.join(BOOTMNT, "Logs", "boot-" + ident[:8] + "*")) if os.path.isdir(p)]
    if not matches:
        matches = [p for p in glob.glob(os.path.join(BOOTMNT, "Logs", "boot-*"))
                   if ident[:8] in os.path.basename(p).replace("-", "")]
    if matches:
        return matches[:1]
    if create:
        return [os.path.join(BOOTMNT, "Logs", "boot-" + ident)]
    return []


def report_dirs(override="", create=False):
    """Where to write reports: the caller's override, else the boot Logs folder and persistence."""
    if override:
        return [override]
    dirs = _boot_log_dirs(create=create)
    persist_reports = os.path.join(PERSIST, "accept", "reports")
    if os.path.ismount(PERSIST):
        dirs.append(persist_reports)
    return dirs


def _atomic_write(path, data, mode=0o644):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, ".%s.tmp-%d" % (os.path.basename(path), os.getpid()))
    try:
        os.unlink(tmp)
    except OSError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        try:
            dir_fd = os.open(directory, flags)
        except OSError:
            dir_fd = None
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _sudo_write(path, data):
    """Fallback for a report folder the caller cannot write directly (live image is passwordless)."""
    quoted = shlex.quote(path)
    tmp = shlex.quote(path + ".tmp")
    script = ("umask 022; mkdir -p %s; rm -f %s && set -C && cat > %s && sync && mv -f %s %s && sync"
              % (shlex.quote(os.path.dirname(path)), tmp, tmp, tmp, quoted))
    proc = subprocess.run(["sudo", "-n", "sh", "-c", script], input=data, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode == 0


def write_reports(tool, results, dirs, started=None, extra=None, stamp=None):
    """Write one JSON and one text report per directory. Returns the paths written.

    A caller that passes the same stamp again replaces its earlier (partial) report in place.
    """
    value, counts = verdict(results)
    stamp = stamp or utc_stamp()
    body = {"tool": tool, "verdict": value, "counts": counts, "boot": boot_id(),
            "utc": stamp, "board": board_name(), "evidence": "live",
            "seconds": int(time.time() - started) if started is not None else 0,
            "results": results}
    if extra:
        body.update(extra)
    text = ["%s report, %s UTC, verdict %s" % (tool, stamp, value),
            "pass %(pass)d, fail %(fail)d, skipped %(skip)d, info %(info)d, incomplete %(incomplete)d" % counts,
            "board %s, boot %s" % (body["board"], body["boot"]), ""]
    for result in results:
        text.append("[%s] %s: %s" % (str(result.get("status", "")).upper(),
                                     result.get("title", ""), result.get("detail", "")))
    names = ("%s-%s.json" % (tool, stamp), "%s-%s.txt" % (tool, stamp))
    payloads = (json.dumps(body, indent=1), "\n".join(text) + "\n")
    written = []
    for directory in dirs:
        ok = True
        for name, payload in zip(names, payloads):
            path = os.path.join(directory, name)
            try:
                _atomic_write(path, payload)
            except OSError:
                ok = _sudo_write(path, payload) and ok
            if not ok:
                break
        if ok:
            written.append(directory)
    if written and hasattr(os, "sync"):
        try:
            os.sync()
        except OSError:
            pass
    return written


def _required(item):
    item["required"] = True
    return item


def ask_yes_no(results, cid, title, question, prompts=True, source=None):
    """Ask one clear yes/no question; non-interactive runs record a skip instead of hanging."""
    if not prompts or not sys.stdin.isatty():
        return _required(add(results, cid, title, SKIP, "not asked", source=source))
    while True:
        try:
            answer = input("\n%s  [y]es / [n]o: " % question).strip().lower()[:1]
        except EOFError:
            return _required(add(results, cid, title, SKIP, "not asked (no input)", source=source))
        if answer in ("y", "n"):
            break
    if answer == "y":
        return _required(add(results, cid, title, PASS, "answered yes", source=source))
    return _required(add(results, cid, title, FAIL, "answered no", source=source))


def _newest_json(directory):
    found = sorted(glob.glob(os.path.join(directory, "*.json")), key=os.path.getmtime)
    if not found:
        return None
    try:
        with open(found[-1], encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def merge_reports(results, report_dir, child_id):
    """Merge the newest JSON report in report_dir into results. Returns the report body."""
    body = _newest_json(report_dir)
    if body is None:
        return None
    for result in body.get("results") or []:
        if isinstance(result, dict):
            merged = dict(result)
            merged.setdefault("source", child_id)
            results.append(merged)
    return body


def _stop_child(proc, first_wait, grace=20):
    """Let a child finish its stop report: wait, then SIGTERM, then kill."""
    for force, seconds in ((None, first_wait), (proc.terminate, grace), (proc.kill, 5)):
        if force is not None:
            force()
        try:
            proc.communicate(timeout=seconds)
            return
        except (subprocess.TimeoutExpired, ValueError, OSError):
            continue


def run_and_collect(tool, args, report_dir, timeout, results, child_id, live=False):
    """Run fz-accept/fz-powercheck into a private report folder and merge their results.

    live=True leaves the child's stderr on our own, so the progress lines of a long load are seen while it runs.
    """
    os.makedirs(report_dir, exist_ok=True)
    cmd = [tool] + list(args) + ["--report-dir", report_dir]
    started = time.monotonic()
    print("\n$ %s" % " ".join(cmd), flush=True)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, errors="replace",
                                stderr=None if live else subprocess.STDOUT)
        try:
            output = (proc.communicate(timeout=timeout)[0] or "").strip()
        except subprocess.TimeoutExpired:
            _stop_child(proc, 0.1)
            merge_reports(results, report_dir, child_id)
            raise
        except BaseException:
            _stop_child(proc, 10)  # Ctrl-C reaches the child too; do not cut off its report
            merge_reports(results, report_dir, child_id)
            raise
        rc = proc.returncode
    except FileNotFoundError:
        add(results, child_id + "-exit", "Run " + os.path.basename(tool), FAIL, "not found", source=child_id)
        return None
    except subprocess.TimeoutExpired:
        add(results, child_id + "-exit", "Run " + os.path.basename(tool), FAIL,
            "timed out after %s s" % timeout, source=child_id)
        return None
    except OSError as exc:
        add(results, child_id + "-exit", "Run " + os.path.basename(tool), FAIL, str(exc), source=child_id)
        return None
    secs = int(time.monotonic() - started)
    body = merge_reports(results, report_dir, child_id)
    if body is None:
        tail = " | ".join(output.splitlines()[-3:])[:400]
        add(results, child_id + "-exit", "Run " + os.path.basename(tool), FAIL,
            "exit %s, no report%s" % (rc, ": " + tail if tail else ""), source=child_id)
        return None
    status = PASS if rc == 0 else FAIL
    detail = "exit %s, %d s" % (rc, secs)
    if rc != 0:
        detail += "; " + " | ".join(output.splitlines()[-3:])[:300]
    add(results, child_id + "-exit", "Run " + os.path.basename(tool), status, detail, source=child_id)
    return body
