#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""FroodzOS userspace thermal guard.

The 83N3 kernel exposes CPU/cpuss thermal zones with only a 115 C critical
trip, no passive trip and no cooling map, and the fan has no driver.  This
guard therefore does the two safe things userspace can do:

  stage 1  step every cpufreq policy's cap down one frequency level at a time
           by writing only
           /sys/devices/system/cpu/cpufreq/policy*/scaling_max_freq, then
           step it back up one level at a time with hysteresis and restore
           the exact previous values on stop;
  stage 2  run ``systemctl poweroff`` when any readable zone stays at the top
           threshold.

It never writes a thermal-zone attribute, a cooling device, an hwmon or EC
register, remoteproc state or a power state.  See docs/THERMAL-GUARD.md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

DEFAULT_CONFIG = "/etc/froodzos/thermal-guard.conf"
DEFAULT_STATE = "/run/froodzos/thermal-guard.state"
DEFAULT_KMSG = "/dev/kmsg"
HARD_STAGE2_MAX_C = 110.0
# When a policy has no scaling_available_frequencies list, each stage 1 step
# moves the cap by this fraction of the policy's original maximum.
FALLBACK_STEP_PERCENT = 12.0

# Below -40 C and at or above 150 C a thermal zone is reporting a sentinel or
# a broken value, not a temperature this laptop can produce.
MIN_TEMP_MC = -40000
MAX_TEMP_MC = 150000

# cpu0-0-top-thermal, cpuss0-btm-thermal, gpuss1-... (GPU zones are off today,
# but the rule is ready for them).  "aoss0-thermal" and "mem-thermal" are SoC
# zones, not CPU zones, and do not trigger stage 1.
CPU_ZONE_RE = re.compile(r"^(?:cpu\d*|cpuss\d*|gpuss\d*)(?:[-_]|$)", re.IGNORECASE)
# PMIC temp-alarm thermal zones are named after their PMIC (pm8550-thermal,
# pmc8380-thermal, ...).  They measure the PMIC die with a coarse stage ADC.
PMIC_ZONE_RE = re.compile(r"^(?:pm|pmc|pmr|pmx)[0-9a-z]*(?:[-_]|$)", re.IGNORECASE)

_FLOAT_KEYS = ("stage1_temp_c", "release_temp_c", "fast_step_temp_c",
               "stage2_temp_c")
_INT_KEYS = ("stage1_samples", "stage2_samples", "release_seconds",
             "poll_seconds", "summary_seconds", "fast_step_levels")
KNOWN_KEYS = _FLOAT_KEYS + _INT_KEYS


class ConfigError(ValueError):
    """A thermal-guard.conf value is malformed or outside its safe bounds."""


@dataclass
class Config:
    stage1_temp_c: float = 90.0
    stage1_samples: int = 2
    release_temp_c: float = 82.0
    release_seconds: int = 20
    fast_step_temp_c: float = 93.0
    fast_step_levels: int = 4
    stage2_temp_c: float = 105.0
    stage2_samples: int = 3
    poll_seconds: int = 2
    summary_seconds: int = 60

    @classmethod
    def load(cls, path: Optional[str]) -> "Config":
        """Read key = value lines; a missing file means the built-in defaults."""
        config = cls()
        if not path:
            return config
        try:
            with open(path, "r", encoding="utf-8") as stream:
                lines = stream.read().splitlines()
        except FileNotFoundError:
            return config
        except (OSError, UnicodeError) as exc:
            raise ConfigError("%s: cannot read config: %s" % (path, exc)) from exc

        seen = {}
        for number, raw in enumerate(lines, 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if "=" not in line:
                raise ConfigError("%s:%d: expected key = value" % (path, number))
            key, value = (part.strip() for part in line.split("=", 1))
            if key not in KNOWN_KEYS:
                raise ConfigError("%s:%d: unknown setting %r" % (path, number, key))
            if key in seen:
                raise ConfigError("%s:%d: duplicate setting %r" % (path, number, key))
            seen[key] = (number, value)

        for key, (number, value) in seen.items():
            if key in _INT_KEYS:
                if not re.fullmatch(r"[0-9]{1,6}", value):
                    raise ConfigError("%s:%d: %s must be a whole number, got %r"
                                      % (path, number, key, value[:40]))
                setattr(config, key, int(value))
            else:
                try:
                    number_value = float(value)
                except ValueError as exc:
                    raise ConfigError("%s:%d: %s must be a number, got %r"
                                      % (path, number, key, value)) from exc
                setattr(config, key, number_value)
        config.validate()
        return config

    def validate(self):
        bounds = (
            ("stage1_temp_c", self.stage1_temp_c, 50.0, 109.0),
            ("release_temp_c", self.release_temp_c, 30.0, 104.0),
            ("fast_step_temp_c", self.fast_step_temp_c, 50.0, 109.0),
            ("stage2_temp_c", self.stage2_temp_c, 80.0, HARD_STAGE2_MAX_C),
            ("stage1_samples", self.stage1_samples, 1, 30),
            ("stage2_samples", self.stage2_samples, 1, 30),
            ("fast_step_levels", self.fast_step_levels, 1, 12),
            ("release_seconds", self.release_seconds, 1, 3600),
            ("poll_seconds", self.poll_seconds, 1, 15),
            ("summary_seconds", self.summary_seconds, 10, 3600),
        )
        for name, value, low, high in bounds:
            if not (low <= value <= high):
                raise ConfigError("%s=%g is outside the safe range %g..%g"
                                  % (name, value, low, high))
        if self.stage1_temp_c >= 95.0:
            raise ConfigError("stage1_temp_c must be below 95 C")
        if self.fast_step_temp_c <= self.stage1_temp_c:
            raise ConfigError("fast_step_temp_c must be above stage1_temp_c")
        if self.fast_step_temp_c >= 98.0:
            raise ConfigError("fast_step_temp_c must be below 98 C")
        if self.fast_step_temp_c >= self.stage2_temp_c:
            raise ConfigError("fast_step_temp_c must be below stage2_temp_c")
        if self.release_temp_c >= self.stage1_temp_c:
            raise ConfigError("release_temp_c must be below stage1_temp_c")
        if self.stage1_temp_c >= self.stage2_temp_c:
            raise ConfigError("stage1_temp_c must be below stage2_temp_c")


@dataclass(frozen=True)
class Zone:
    name: str
    type: str
    temp_c: float
    kind: str  # "cpu", "pmic" or "other"


def zone_kind(zone_type: str) -> str:
    text = zone_type.strip()
    if CPU_ZONE_RE.match(text):
        return "cpu"
    if PMIC_ZONE_RE.match(text) or "temp-alarm" in text.lower():
        return "pmic"
    return "other"


def read_text(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="ascii", errors="replace") as stream:
            return stream.read().strip()
    except OSError:
        return None


def read_zones(root: str):
    """Return (readable zones, stats) from <root>/class/thermal/thermal_zone*."""
    base = os.path.join(root, "class", "thermal")
    stats = {"unreadable": 0, "nonsense": 0}
    zones = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return zones, stats
    for name in names:
        if not name.startswith("thermal_zone") or not name[12:].isdigit():
            continue
        directory = os.path.join(base, name)
        zone_type = read_text(os.path.join(directory, "type"))
        raw = read_text(os.path.join(directory, "temp"))
        if zone_type is None or raw is None:
            stats["unreadable"] += 1
            continue
        try:
            temp_mc = int(raw)
        except ValueError:
            stats["unreadable"] += 1
            continue
        if temp_mc <= MIN_TEMP_MC or temp_mc >= MAX_TEMP_MC:
            stats["nonsense"] += 1
            continue
        zones.append(Zone(name=name, type=zone_type, temp_c=temp_mc / 1000.0,
                          kind=zone_kind(zone_type)))
    return zones, stats


def is_policy_max_path(path: str, root: str) -> bool:
    """Only a policy*/scaling_max_freq below this cpufreq tree may be written."""
    path = os.path.normpath(os.path.abspath(path))
    base = os.path.normpath(os.path.abspath(
        os.path.join(root, "devices", "system", "cpu", "cpufreq")))
    parent = os.path.dirname(path)
    return (os.path.basename(path) == "scaling_max_freq"
            and os.path.dirname(parent) == base
            and os.path.basename(parent).startswith("policy"))


class ThermalGuard:
    def __init__(self, config: Config, root: str = "/sys",
                 state_path: str = DEFAULT_STATE, kmsg_path: str = DEFAULT_KMSG,
                 systemctl: Optional[str] = None, dry_run: bool = False,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 log: Optional[Callable[[str], None]] = None,
                 poweroff: Optional[Callable[[], bool]] = None):
        config.validate()
        self.config = config
        self.root = root
        self.state_path = state_path
        self.kmsg_path = kmsg_path
        self.systemctl = systemctl or shutil.which("systemctl") or "/usr/bin/systemctl"
        self.dry_run = dry_run
        self.clock = clock
        self.sleep = sleep
        self._log = log
        self._poweroff_runner = poweroff

        self.saved = {}
        self.hold = False
        self.cap_active = False
        self.step = 0
        self.below_since = None
        self.hot = {}
        self.stage2_count = 0
        self.poweroff_issued = False
        self.poweroff_retry_at = None
        self.no_zones_logged = False
        self.no_cpufreq_logged = False
        self.no_cpu_zones_logged = False
        self.stop_requested = False
        self.last_zones = []
        self.last_cpu_zones = []
        self.last_stats = {"unreadable": 0, "nonsense": 0}
        self._next_summary = None

    def log(self, message: str):
        line = "fz-thermal-guard: " + message
        if self._log is not None:
            self._log(line)
        else:
            print(line, flush=True)

    def request_stop(self):
        self.stop_requested = True

    def policies(self):
        base = os.path.join(self.root, "devices", "system", "cpu", "cpufreq")
        try:
            names = sorted(os.listdir(base))
        except OSError:
            return []
        return [os.path.join(base, name) for name in names
                if name.startswith("policy")]

    def load_state(self, quiet: bool = False):
        try:
            with open(self.state_path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            if not quiet:
                self.log("cannot read %s: %s" % (self.state_path, exc))
            return {}
        policies = data.get("policies") if isinstance(data, dict) else None
        if not isinstance(policies, dict):
            if not quiet:
                self.log("%s is malformed; ignoring it" % self.state_path)
            return {}
        self.hold = bool(data.get("hold", False))
        saved = {}
        for path, record in policies.items():
            if not isinstance(path, str) or not is_policy_max_path(path, self.root):
                continue
            value = record.get("max_freq") if isinstance(record, dict) else None
            if isinstance(value, str) and value.isdigit():
                saved[path] = value
        return saved

    def save_state(self, saved):
        directory = os.path.dirname(self.state_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        payload = {"version": 2,
                   "hold": self.hold,
                   "policies": {path: {"max_freq": value}
                                for path, value in sorted(saved.items())}}
        temporary = "%s.tmp.%d" % (self.state_path, os.getpid())
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.state_path)

    def delete_state(self):
        try:
            os.unlink(self.state_path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            self.log("cannot remove %s: %s" % (self.state_path, exc))

    def write_previous(self, saved, reason: str):
        failed = {}
        for path, value in sorted(saved.items()):
            if not is_policy_max_path(path, self.root):
                self.log("ignoring recorded path outside cpufreq: %s" % path)
                continue
            if self.dry_run:
                self.log("dry run: would restore %s to %s (%s)"
                         % (path, value, reason))
                continue
            try:
                with open(path, "w", encoding="ascii") as stream:
                    stream.write(value)
                    stream.write("\n")
            except OSError as exc:
                failed[path] = value
                self.log("cannot restore %s to %s: %s" % (path, value, exc))
            else:
                self.log("restored %s to %s (%s)" % (path, value, reason))
        return failed

    def restore_leftover_cap(self):
        saved = self.load_state()
        if not saved:
            if self.hold:
                if self.dry_run:
                    self.log("dry run: would clear the leftover stage 2 hold")
                else:
                    self.log("clearing the leftover stage 2 hold in %s"
                             % self.state_path)
                    self.hold = False
                    self.delete_state()
            return
        if self.dry_run:
            self.log("dry run: found a previous cap for %d cpufreq policies; "
                     "would restore it first" % len(saved))
            return
        if self.hold:
            # /run is empty after a boot, so a hold seen here is from this boot:
            # the poweroff did not finish and the laptop may still be too hot.
            # The hold stays on disk, so stopping this guard cannot restore.
            self.saved = saved
            self.cap_active = True
            try:
                self.save_state(saved)
            except OSError as exc:
                self.log("cannot write %s: %s" % (self.state_path, exc))
            self.log("found a stage 2 hold from this boot; keeping the cap on %d "
                     "cpufreq policies until the CPU zones cool" % len(saved))
            return
        self.log("found a previous cap for %d cpufreq policies; restoring it "
                 "before starting" % len(saved))
        failed = self.write_previous(saved, "startup restore")
        if failed:
            self.saved = failed
            self.cap_active = True
            try:
                self.save_state(failed)
            except OSError as exc:
                self.log("cannot write %s: %s" % (self.state_path, exc))
        else:
            self.delete_state()

    def release_cap(self, reason: str, cooled: bool = False):
        if self.hold and cooled:
            self.log("temperatures are back to normal; clearing the stage 2 hold")
            self.hold = False
        if self.hold:
            self.log("stage 2 hold is set in %s; not restoring the cpufreq "
                     "cap (%s)" % (self.state_path, reason))
            self.below_since = None
            return
        if not self.cap_active and not self.saved:
            return
        saved = dict(self.saved)
        if not saved:
            saved = self.load_state()
        if not saved:
            self.cap_active = False
            self.below_since = None
            self.step = 0
            self.delete_state()
            return
        if self.dry_run:
            for path, value in sorted(saved.items()):
                self.log("dry run: would restore %s to %s (%s)"
                         % (path, value, reason))
            self.saved = {}
            self.cap_active = False
            self.below_since = None
            self.step = 0
            return
        self.log("releasing stage 1 (%s)" % reason)
        failed = self.write_previous(saved, reason)
        self.saved = failed
        self.cap_active = bool(failed)
        self.below_since = None
        if not failed:
            self.step = 0
        if failed:
            try:
                self.save_state(failed)
            except OSError as exc:
                self.log("cannot write %s: %s" % (self.state_path, exc))
        else:
            self.delete_state()

    def policy_frequencies(self, directory: str):
        """The policy's real frequencies, ascending, or [] when unreadable."""
        raw = read_text(os.path.join(directory,
                                     "scaling_available_frequencies"))
        if raw is None:
            return []
        frequencies = []
        for token in raw.split():
            try:
                value = int(token)
            except ValueError:
                continue
            if value > 0:
                frequencies.append(value)
        return sorted(set(frequencies))

    def policy_floor(self, directory: str,
                     frequencies) -> Optional[int]:
        """The lowest cap this policy may get, or None when unknown."""
        minimum_path = os.path.join(directory, "cpuinfo_min_freq")
        minimum_raw = read_text(minimum_path)
        floor = None
        if minimum_raw is not None:
            try:
                minimum = int(minimum_raw)
            except ValueError:
                self.log("%s is not a number; ignoring it" % minimum_path)
            else:
                if minimum > 0:
                    floor = minimum
        if floor is None and frequencies:
            floor = frequencies[0]
        if floor is None:
            self.log("cannot read %s and there is no frequency list; "
                     "skipping this policy" % minimum_path)
            return None
        scaling_path = os.path.join(directory, "scaling_min_freq")
        scaling_raw = read_text(scaling_path)
        if scaling_raw is not None:
            try:
                scaling = int(scaling_raw)
            except ValueError:
                self.log("%s is not a number; using the lower floor"
                         % scaling_path)
            else:
                floor = max(floor, scaling)
        return floor

    @staticmethod
    def lower_level(current: int, floor: int, frequencies,
                    reference: Optional[int] = None) -> Optional[int]:
        """One step down: the next listed frequency, else a fixed fraction."""
        if current <= floor:
            return None
        if frequencies:
            lower = [value for value in frequencies if value < current]
            target = max(lower) if lower else floor
            if target < floor:
                target = floor
            return target if target < current else None
        base = reference if reference else current
        step = max(1, int(round(base * FALLBACK_STEP_PERCENT / 100.0)))
        target = max(floor, current - step)
        return target if target < current else None

    @staticmethod
    def higher_level(current: int, original: int,
                     frequencies) -> Optional[int]:
        """One step up: the next listed frequency, else a fixed fraction."""
        if current >= original:
            return None
        if frequencies:
            higher = [value for value in frequencies
                      if current < value <= original]
            return min(higher) if higher else original
        step = max(1, int(round(original * FALLBACK_STEP_PERCENT / 100.0)))
        target = min(original, current + step)
        return target if target > current else None

    def step_down_cap(self, trigger: Optional[Zone],
                      phase: str = "stage 1") -> bool:
        policies = self.policies()
        if not policies:
            if not self.no_cpufreq_logged:
                hot = (" (hottest CPU zone %s at %.1f C)"
                       % (trigger.type, trigger.temp_c)) if trigger else ""
                self.log("%s reached%s but there is no cpufreq; cannot "
                         "cap, continuing" % (phase, hot))
                self.no_cpufreq_logged = True
            return False
        self.no_cpufreq_logged = False
        was_active = self.cap_active
        fast = (trigger is not None
                and trigger.temp_c >= self.config.fast_step_temp_c)
        levels = self.config.fast_step_levels if fast else 1
        applied = 0
        max_moved = 0
        for directory in policies:
            maximum_path = os.path.join(directory, "scaling_max_freq")
            previous = read_text(maximum_path)
            if previous is None:
                self.log("cannot read %s; skipping this policy" % maximum_path)
                continue
            try:
                previous_freq = int(previous)
            except ValueError:
                self.log("%s is not a number; skipping this policy"
                         % maximum_path)
                continue
            frequencies = self.policy_frequencies(directory)
            floor = self.policy_floor(directory, frequencies)
            if floor is None:
                continue
            if floor > previous_freq:
                self.log("%s: minimum %d is above the current maximum "
                         "%d; not raising it" % (maximum_path, floor,
                                                 previous_freq))
                continue
            reference_freq = previous_freq
            recorded_raw = self.saved.get(maximum_path)
            if recorded_raw is not None:
                try:
                    reference_freq = int(recorded_raw)
                except ValueError:
                    pass
            target_freq = previous_freq
            moved = 0
            for _ in range(levels):
                next_freq = self.lower_level(target_freq, floor, frequencies,
                                             reference_freq)
                if next_freq is None:
                    break
                target_freq = next_freq
                moved += 1
            if not moved:
                continue
            step = self.step + moved
            suffix = ", fast" if fast else ""
            if self.dry_run:
                self.log("dry run: would cap %s at %d (was %d), step %d, "
                         "level %d kHz%s" % (maximum_path, target_freq,
                                             previous_freq, step, target_freq,
                                             suffix))
                self.saved.setdefault(maximum_path, str(previous_freq))
                applied += 1
                max_moved = max(max_moved, moved)
                continue
            # Record the old value before the write, so even SIGKILL between
            # these two steps leaves ExecStopPost a value to restore.  A value
            # already recorded stays: it is from before the first cap.
            first = maximum_path not in self.saved
            self.saved.setdefault(maximum_path, str(previous_freq))
            try:
                self.save_state(self.saved)
            except OSError as exc:
                if first:
                    self.saved.pop(maximum_path, None)
                self.log("cannot record the old value in %s (%s); not capping "
                         "%s" % (self.state_path, exc, maximum_path))
                continue
            try:
                with open(maximum_path, "w", encoding="ascii") as stream:
                    stream.write(str(target_freq))
                    stream.write("\n")
            except OSError as exc:
                self.log("cannot cap %s: %s" % (maximum_path, exc))
                continue
            self.log("capped %s: %d -> %d (step %d, level %d kHz%s)"
                     % (maximum_path, previous_freq, target_freq, step,
                        target_freq, suffix))
            applied += 1
            max_moved = max(max_moved, moved)
        if not applied:
            return False
        self.step += max_moved
        self.cap_active = True
        self.below_since = None
        if not was_active:
            source = (" after %s reached %.1f C" % (trigger.type, trigger.temp_c)
                      if trigger else "")
            self.log("%s active: capped %d cpufreq policies%s (step %d)"
                     % (phase, len(self.saved), source, self.step))
        return True

    def step_up_cap(self) -> bool:
        policies = self.policies()
        if not policies:
            return False
        applied = 0
        step = max(0, self.step - 1)
        for directory in policies:
            maximum_path = os.path.join(directory, "scaling_max_freq")
            original_raw = self.saved.get(maximum_path)
            if original_raw is None:
                continue
            previous = read_text(maximum_path)
            if previous is None:
                self.log("cannot read %s; skipping this policy" % maximum_path)
                continue
            try:
                previous_freq = int(previous)
                original_freq = int(original_raw)
            except ValueError:
                self.log("%s or its recorded value is not a number; skipping "
                         "this policy" % maximum_path)
                continue
            frequencies = self.policy_frequencies(directory)
            target_freq = self.higher_level(previous_freq, original_freq,
                                            frequencies)
            if target_freq is None:
                continue
            if self.dry_run:
                self.log("dry run: would raise %s to %d (was %d), step %d, "
                         "level %d kHz" % (maximum_path, target_freq,
                                          previous_freq, step, target_freq))
                applied += 1
                continue
            try:
                with open(maximum_path, "w", encoding="ascii") as stream:
                    stream.write(str(target_freq))
                    stream.write("\n")
            except OSError as exc:
                self.log("cannot raise %s: %s" % (maximum_path, exc))
                continue
            self.log("raised %s: %d -> %d (step %d, level %d kHz)"
                     % (maximum_path, previous_freq, target_freq, step,
                        target_freq))
            applied += 1
        if not applied:
            return False
        self.step = step
        self.below_since = None
        return True

    def all_policies_restored(self) -> bool:
        if not self.saved:
            return True
        for path, value in self.saved.items():
            current = read_text(path)
            try:
                if current is None or int(current) < int(value):
                    return False
            except ValueError:
                return False
        return True

    def cap_policies(self, trigger: Optional[Zone], only_new: bool = False,
                     phase: str = "stage 1") -> bool:
        policies = self.policies()
        if not policies:
            if not self.no_cpufreq_logged:
                hot = (" (hottest CPU zone %s at %.1f C)"
                       % (trigger.type, trigger.temp_c)) if trigger else ""
                self.log("%s reached%s but there is no cpufreq; cannot "
                         "cap, continuing" % (phase, hot))
                self.no_cpufreq_logged = True
            return False
        self.no_cpufreq_logged = False
        applied = 0
        for directory in policies:
            maximum_path = os.path.join(directory, "scaling_max_freq")
            minimum_path = os.path.join(directory, "cpuinfo_min_freq")
            if only_new and self.dry_run and maximum_path in self.saved:
                continue
            previous = read_text(maximum_path)
            minimum = read_text(minimum_path)
            if previous is None or minimum is None:
                self.log("cannot read %s or %s; skipping this policy"
                         % (maximum_path, minimum_path))
                continue
            try:
                previous_freq = int(previous)
                minimum_freq = int(minimum)
            except ValueError:
                self.log("%s or %s is not a number; skipping this policy"
                         % (maximum_path, minimum_path))
                continue
            if minimum_freq <= 0:
                self.log("%s reports an invalid minimum %d; skipping"
                         % (minimum_path, minimum_freq))
                continue
            scaling_minimum = read_text(os.path.join(directory,
                                                     "scaling_min_freq"))
            target_freq = minimum_freq
            if scaling_minimum is not None:
                try:
                    target_freq = max(minimum_freq, int(scaling_minimum))
                except ValueError:
                    self.log("%s is not a number; using cpuinfo_min_freq"
                             % os.path.join(directory, "scaling_min_freq"))
            if (only_new and maximum_path in self.saved
                    and previous_freq <= target_freq):
                continue  # still capped
            if target_freq > previous_freq:
                self.log("%s: minimum %d is above the current maximum "
                         "%d; not raising it" % (maximum_path, target_freq,
                                                 previous_freq))
                continue
            if self.dry_run:
                self.log("dry run: would cap %s at %d (was %d)"
                         % (maximum_path, target_freq, previous_freq))
                self.saved[maximum_path] = str(previous_freq)
                applied += 1
                continue
            # Record the old value before the write, so even SIGKILL between
            # these two steps leaves ExecStopPost a value to restore.  A value
            # already recorded stays: it is from before the first cap.
            first = maximum_path not in self.saved
            self.saved.setdefault(maximum_path, str(previous_freq))
            try:
                self.save_state(self.saved)
            except OSError as exc:
                if first:
                    self.saved.pop(maximum_path, None)
                self.log("cannot record the old value in %s (%s); not capping %s"
                         % (self.state_path, exc, maximum_path))
                continue
            try:
                with open(maximum_path, "w", encoding="ascii") as stream:
                    stream.write(str(target_freq))
                    stream.write("\n")
            except OSError as exc:
                self.log("cannot cap %s: %s" % (maximum_path, exc))
                continue
            self.log("capped %s: %d -> %d"
                     % (maximum_path, previous_freq, target_freq))
            applied += 1
        if not applied:
            return False
        self.cap_active = True
        self.below_since = None
        if not only_new:
            source = (" after %s reached %.1f C" % (trigger.type, trigger.temp_c)
                      if trigger else "")
            self.log("%s active: capped %d cpufreq policies%s"
                     % (phase, len(self.saved), source))
        return True

    def update_stage1(self, cpu_zones, now: float):
        if cpu_zones:
            self.no_cpu_zones_logged = False
        elif not self.no_cpu_zones_logged:
            self.log("no CPU zone among the readable thermal zones; stage 1 "
                     "cannot act")
            self.no_cpu_zones_logged = True
        current = {zone.name for zone in cpu_zones}
        for name in list(self.hot):
            if name not in current:
                del self.hot[name]

        trigger = None
        hot_zone = None
        for zone in cpu_zones:
            if zone.temp_c >= self.config.stage1_temp_c:
                count = self.hot.get(zone.name, 0) + 1
                self.hot[zone.name] = count
                if trigger is None and count >= self.config.stage1_samples:
                    trigger = zone
                if hot_zone is None or zone.temp_c > hot_zone.temp_c:
                    hot_zone = zone
            else:
                self.hot.pop(zone.name, None)

        if self.cap_active:
            if hot_zone is not None:
                self.step_down_cap(hot_zone)
            self.maybe_release(now)
        elif trigger is not None:
            self.step_down_cap(hot_zone if hot_zone is not None else trigger)

    def maybe_release(self, now: float):
        if not self.cap_active or self.poweroff_issued:
            return  # after an accepted poweroff the cap stays until the power is off
        cpu_zones = self.last_cpu_zones
        if not cpu_zones:
            return
        stage2_hot = self.hold and any(zone.temp_c >= self.config.stage2_temp_c
                                       for zone in self.last_zones)
        if stage2_hot or any(zone.temp_c >= self.config.release_temp_c for zone in cpu_zones):
            self.below_since = None
            return
        if self.below_since is None:
            self.below_since = now
        if now - self.below_since < self.config.release_seconds:
            return
        reason = ("all CPU zones below %.0f C for %d s"
                  % (self.config.release_temp_c,
                     self.config.release_seconds))
        if self.hold:
            self.release_cap(reason, cooled=True)
            return
        if self.step_up_cap():
            if self.all_policies_restored():
                self.release_cap(reason)
            else:
                self.below_since = now
            return
        # Nothing left to raise: the saved values are already back in place.
        self.release_cap(reason)

    def write_kmsg(self, message: str):
        line = "fz-thermal-guard: " + message
        try:
            descriptor = os.open(self.kmsg_path,
                                 os.O_WRONLY | os.O_APPEND | os.O_CREAT
                                 | os.O_CLOEXEC, 0o600)
            try:
                os.write(descriptor, (line + "\n").encode("ascii", "replace"))
            finally:
                os.close(descriptor)
        except OSError as exc:
            self.log("cannot write %s: %s" % (self.kmsg_path, exc))

    def run_poweroff(self) -> Optional[bool]:
        """True: requested.  False: refused.  None: no answer, so a shutdown may
        already be under way."""
        if self._poweroff_runner is not None:
            try:
                answer = self._poweroff_runner()
            except Exception as exc:  # a test hook must not break the guard
                self.log("poweroff hook failed: %s" % exc)
                return False
            return None if answer is None else bool(answer)
        try:
            result = subprocess.run([self.systemctl, "--no-block", "poweroff"],
                                    check=False, timeout=30)
        except subprocess.TimeoutExpired:
            self.log("systemctl poweroff did not answer within 30 s")
            return None
        except (OSError, subprocess.SubprocessError) as exc:
            self.log("systemctl poweroff failed: %s" % exc)
            return False
        if result.returncode != 0:
            self.log("systemctl poweroff exited %d" % result.returncode)
            return False
        return True

    def check_stage2(self, zones, now: float) -> bool:
        if self.poweroff_issued:
            return False
        hot = [zone for zone in zones
               if zone.temp_c >= self.config.stage2_temp_c]
        if not hot:
            self.stage2_count = 0
            return False
        if self.poweroff_retry_at is not None:
            if now < self.poweroff_retry_at:
                return False
            self.poweroff_retry_at = None

        self.stage2_count += 1
        hottest = max(hot, key=lambda zone: zone.temp_c)
        detail = "%s (%s) at %.1f C" % (hottest.type, hottest.name,
                                        hottest.temp_c)
        if hottest.kind == "pmic":
            detail += " [PMIC temp-alarm, coarse stage value]"
        if self.stage2_count < self.config.stage2_samples:
            self.log("stage 2 watch: %s >= %.0f C (%d/%d)"
                     % (detail, self.config.stage2_temp_c, self.stage2_count,
                        self.config.stage2_samples))
            return False

        line = ("EMERGENCY stage 2: %s stayed at or above %.0f C for %d "
                "samples; running systemctl poweroff"
                % (detail, self.config.stage2_temp_c, self.stage2_count))
        self.log(line)
        if self.dry_run:
            self.log("dry run: would also write the emergency line to %s and "
                     "run systemctl poweroff" % self.kmsg_path)
            self.poweroff_issued = True
            return True
        # The machine is going down: cap every policy first, even if stage 1
        # never fired (for example a PMIC-only alarm), without replacing the
        # old values already recorded for policies capped by stage 1.
        self.cap_policies(None, only_new=True, phase="stage 2")
        # Record the hold before poweroff: the SIGTERM for this unit can arrive
        # immediately, and neither run()'s finally block nor --restore may put
        # the CPU back to full speed while the laptop is still overheating.
        self.hold = True
        try:
            self.save_state(self.saved)
        except OSError as exc:
            self.log("cannot record the stage 2 hold in %s: %s"
                     % (self.state_path, exc))
        self.write_kmsg(line)
        started = self.run_poweroff()
        if started:
            self.poweroff_issued = True
            return True
        if started is None:
            self.log("keeping the cap; will ask for the poweroff again in 60 s")
            self.poweroff_retry_at = now + 60
            return False
        self.hold = False
        try:
            if self.saved:
                self.save_state(self.saved)
            else:
                self.delete_state()
        except OSError as exc:
            self.log("cannot clear the stage 2 hold in %s: %s"
                     % (self.state_path, exc))
        self.log("poweroff did not start; will retry in 60 s")
        self.poweroff_retry_at = now + 60
        return False

    def maybe_summary(self, now: float):
        if self._next_summary is None:
            self._next_summary = now + self.config.summary_seconds
            return
        if now < self._next_summary:
            return
        self._next_summary = now + self.config.summary_seconds
        if not self.last_zones:
            return
        hottest = max(self.last_zones, key=lambda zone: zone.temp_c)
        if self.cap_active:
            cap = ("stage1 cap active (%d policies, step %d)"
                   % (len(self.saved), self.step))
        else:
            cap = "stage1 cap off"
        self.log("summary: max %.1f C at %s [%s]; %d zones readable, %d bad, "
                 "%d unreadable; %s"
                 % (hottest.temp_c, hottest.type, hottest.name,
                    len(self.last_zones), self.last_stats["nonsense"],
                    self.last_stats["unreadable"], cap))

    def tick(self, now: float) -> bool:
        zones, stats = read_zones(self.root)
        self.last_zones = zones
        self.last_stats = stats
        if not zones:
            if not self.no_zones_logged:
                self.log("no readable thermal zones in %s; retrying every %d s"
                         % (os.path.join(self.root, "class", "thermal"),
                            self.config.poll_seconds))
                self.no_zones_logged = True
            self.hot.clear()
            self.stage2_count = 0
            self.last_cpu_zones = []
            self.maybe_summary(now)
            return False
        if self.no_zones_logged:
            self.log("thermal zones readable again (%d zones)" % len(zones))
            self.no_zones_logged = False

        self.last_cpu_zones = [zone for zone in zones if zone.kind == "cpu"]
        self.update_stage1(self.last_cpu_zones, now)
        fired = self.check_stage2(zones, now)
        self.maybe_summary(now)
        return fired

    def run(self) -> int:
        self.restore_leftover_cap()
        self.log("starting: stage 1 %.0f C/%d samples, release below %.0f C "
                 "for %d s, stage 2 %.0f C/%d samples, poll %d s%s"
                 % (self.config.stage1_temp_c, self.config.stage1_samples,
                    self.config.release_temp_c, self.config.release_seconds,
                    self.config.stage2_temp_c, self.config.stage2_samples,
                    self.config.poll_seconds,
                    " (dry run)" if self.dry_run else ""))
        try:
            while not self.stop_requested:
                if self.tick(self.clock()):
                    self.log("stage 2 poweroff requested; exiting the guard")
                    return 0
                self.sleep(self.config.poll_seconds)
        finally:
            self.release_cap("guard stopping")
        return 0

    def status(self) -> int:
        config = self.config
        print("fz-thermal-guard: stage 1 %.0f C / %d samples; release below "
              "%.0f C for %d s; stage 2 %.0f C / %d samples; poll %d s"
              % (config.stage1_temp_c, config.stage1_samples,
                 config.release_temp_c, config.release_seconds,
                 config.stage2_temp_c, config.stage2_samples,
                 config.poll_seconds))
        zones, stats = read_zones(self.root)
        for zone in sorted(zones, key=lambda item: (item.kind, item.name)):
            print("  %-15s %7.1f C  %-5s %s"
                  % (zone.name, zone.temp_c, zone.kind, zone.type))
        if zones:
            hottest = max(zones, key=lambda zone: zone.temp_c)
            print("  max: %.1f C at %s (%s)"
                  % (hottest.temp_c, hottest.type, hottest.name))
        else:
            print("  max: none (no readable thermal zone)")
        print("  zones: %d readable, %d nonsense, %d unreadable"
              % (len(zones), stats["nonsense"], stats["unreadable"]))
        policies = self.policies()
        if not policies:
            print("  cpufreq: none (stage 1 cannot cap)")
        for directory in policies:
            maximum = read_text(os.path.join(directory, "scaling_max_freq"))
            minimum = read_text(os.path.join(directory, "cpuinfo_min_freq"))
            print("  cpufreq %s: scaling_max_freq=%s cpuinfo_min_freq=%s"
                  % (os.path.basename(directory), maximum or "?",
                     minimum or "?"))
        saved = self.load_state(quiet=True)
        if self.hold:
            print("  stage 2 hold: set in %s (restore is disabled)"
                  % self.state_path)
        if saved:
            print("  cap state: %d policies recorded in %s"
                  % (len(saved), self.state_path))
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fz-thermal-guard",
        description="FroodzOS userspace thermal guard (CPU cap and stage-2 poweroff).")
    parser.add_argument("--config", default=os.environ.get("FZ_THERMAL_CONFIG",
                                                           DEFAULT_CONFIG),
                        help="configuration file (default: %(default)s)")
    parser.add_argument("--dry-run", action="store_true",
                        help="log actions without writing sysfs or powering off")
    parser.add_argument("--status", action="store_true",
                        help="print zones, maximum, cpufreq and cap state, then exit")
    parser.add_argument("--restore", action="store_true",
                        help="restore a recorded cap and exit (used by ExecStopPost)")
    return parser


def main(argv=None) -> int:
    arguments = build_parser().parse_args(argv)
    root = os.environ.get("FZ_THERMAL_SYSFS", "/sys")
    state = os.environ.get("FZ_THERMAL_STATE", DEFAULT_STATE)
    kmsg = os.environ.get("FZ_THERMAL_KMSG", DEFAULT_KMSG)
    systemctl = os.environ.get("FZ_THERMAL_SYSTEMCTL")

    if arguments.restore:
        guard = ThermalGuard(Config(), root=root, state_path=state,
                             kmsg_path=kmsg, systemctl=systemctl,
                             dry_run=arguments.dry_run)
        saved = guard.load_state()
        if not saved:
            return 0
        guard.saved = saved
        guard.cap_active = True
        guard.release_cap("--restore")
        return 0

    config_error = None
    try:
        config = Config.load(arguments.config)
    except ConfigError as exc:
        config_error = str(exc)
        config = Config()

    guard = ThermalGuard(config, root=root, state_path=state, kmsg_path=kmsg,
                         systemctl=systemctl, dry_run=arguments.dry_run)
    if arguments.status:
        if config_error is not None:
            print("fz-thermal-guard: %s; using built-in defaults"
                  % config_error, flush=True)
        result = guard.status()
        return 2 if config_error is not None else result

    if config_error is not None:
        message = "%s; using built-in defaults" % config_error
        guard.log(message)
        guard.write_kmsg(message)

    def stop(signum, frame):
        guard.request_stop()

    for name in ("SIGTERM", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    return guard.run()


if __name__ == "__main__":
    raise SystemExit(main())
