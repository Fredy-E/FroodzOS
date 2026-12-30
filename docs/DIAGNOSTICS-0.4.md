# FroodzOS 0.4 diagnostics

One command per boot writes one JSON and one text report to the boot's `Logs/boot-*` folder on
the stick (and a copy below the persistent partition). Reports are written through a temporary
file, `fsync`ed and renamed, then the filesystem is synced, so a sudden power-off cannot leave a
half-written report. The tools are read-only except for the opt-in load and their own reports.

## `fz-powercheck`

```
fz-powercheck [--battery] [--ac] [--cpu] [--thermal] [--disk]
              [--bluetooth] [--keys] [--camera] [--video]
              [--kernel-backstop | --expect-kernel-backstop]
              [--load --minutes N --abort-c C [--allow-desktop-stop]] [--report-dir DIR] [--no-report]
```

- With no section flag it runs all read-only checks. `--cpu` covers cpufreq and cpuidle.
  `--expect-kernel-backstop` implies the kernel backstop check and selects nothing else by itself.
- `--battery` reads `capacity` or the energy/charge counters; a capacity of zero, a bad full
  counter or a current above the full value is not readable. `--ac` reads the non-battery
  power-supply `online` flags; an offline supply is INFO, not a failure. `--load` checks it
  first and does not start without external power. Unplugging during a load is not detected.
- A CPU zone that reads below 5 C, or 150 C or more, does not count as readable.
- `--thermal` requires 20 readable CPU/cpuss zones and records every zone. 32 active zones are
  reported when every sensor validates; fewer is not a failure while the required 20 are present.
  The PMIC count uses the real pm8550/pmc8380/pm8010 zone names.
- The same pass inventories every `cooling_device*` with its `type`, `cur_state` and `max_state`,
  and lists each thermal zone's `cdev*` bindings. Unreadable values are reported as unreadable,
  not zero; many identical entries (for example per-CPU cpufreq cooling devices) are grouped; and
  no cooling devices at all is INFO, never FAIL, because it is not yet known what this laptop
  exposes.
- `--disk` reads only the kernel's `ro` flag for every `nvme*` block node (falling back to
  `blockdev --getro`); it never writes the disk. A missing NVMe device is SKIP unless
  `--expect-disk` is set or the board is the 83N3, where it is FAIL. The boot wrappers pass
  `--expect-disk`.
- `--kernel-backstop` compares the running kernel with the image's pinned rebuilt kernel. The image
  build writes `/etc/froodzos/kernel-backstop` with two key=value lines,
  `uname_version=<uname -v of the rebuilt kernel>` and
  `thermal_emergency_poweroff_delay_ms=10000`. The tool reads `os.uname().version` and that file.
  Without `--expect-kernel-backstop` the result is INFO showing both values, or "no pinned file".
  With the flag it is PASS only when the file exists, records the `10000` delay and its
  `uname_version` equals the running `uname -v`. A missing file fails with "this image has no
  pinned backstop kernel"; a missing or different version fails with "the running kernel is not
  the pinned one"; any other delay fails too. This proves the pinned rebuilt kernel is the one
  running, not that a forced power-off was exercised. `FZ_POWERCHECK_KERNEL_BACKSTOP` overrides
  the file path and `FZ_POWERCHECK_UNAME_VERSION` the running version (tests).
- `--bluetooth` is PASS only when an adapter (`/sys/class/bluetooth/hci*`) is present, every
  Bluetooth rfkill switch has soft and hard `0` (or there is none), and the `bluetooth` service is
  active. An adapter without `bluez`/`bluez-utils` or no adapter at all is SKIP with the reason;
  a blocked or unreadable rfkill switch and an inactive service are FAIL. When the stack passes, a
  single `bluetoothctl --timeout 5 scan on` (bounded by `timeout 15`) is recorded as INFO with the
  number of devices seen; it never pairs anything. `FZ_POWERCHECK_BLUETOOTH`,
  `FZ_POWERCHECK_RFKILL` and `FZ_POWERCHECK_BLUEZ_UNIT` override the paths.
- `--keys` decodes `/sys/class/input/input*/capabilities/key` (64-bit words, most significant word
  first) and looks for `KEY_MUTE` (113), `KEY_VOLUMEDOWN` (114) and `KEY_VOLUMEUP` (115). PASS when
  one input device carries all three; FAIL when readable bitmaps carry only some; SKIP when no
  bitmap is readable. `FZ_POWERCHECK_INPUT` overrides the sysfs root.
- `--camera` needs a `video4linux` node (name in sysfs and a matching `/dev/video*`) for PASS. With
  `v4l2-ctl` or `ffmpeg` installed it tries one frame per node (at most four nodes, 20 s each) and
  PASSes on the first success; a node that yields no frame is FAIL. A node without a capture tool
  is INFO; no node, or a name without a device node, is SKIP with the reason (camera support is
  unproven). `FZ_POWERCHECK_VIDEO` overrides the sysfs root; `FZ_POWERCHECK_DEV` the device root.
- `--video` decodes a generated 3 s test pattern to a null sink with `ffmpeg` (or
  `gst-launch-1.0` when ffmpeg is absent) within 45 s and PASSes on exit 0. An error or a timeout
  is FAIL; no decoder installed is SKIP. It uses no network and writes no file.
- `--load` is the only heat source. It refuses to start unless all 20 CPU/cpuss zones are
  readable, then samples every thermal zone about once a second. It stops/fails if fewer than 20
  CPU/cpuss zones are readable in any sample, at or above `--abort-c` (default 95 C, clamped to
  at most 100 C), on Ctrl-C, on SIGTERM/SIGHUP, on a worker error and when the program exits.
  Workers set `PR_SET_PDEATHSIG` and check their parent after the call, so a fork/`prctl` race
  cannot leave them behind. They are joined, terminated and killed if needed; the report names
  any survivor and is still written on Ctrl-C, SIGTERM, SIGHUP or an internal error.
- At every load sample it also reads, read-only, each cpufreq policy's `scaling_max_freq` and
  `scaling_cur_freq`, and `cpuinfo_max_freq` once before the load. The load JSON records
  `cpufreq_cap` next to `per_zone`: per policy the hardware maximum, the minimum and last cap
  seen, the number of capped samples, the seconds to the first capped sample and the last current
  frequency; the load detail appends `guard cap: policy0 min 710400/2956800 kHz in 40 samples,
  policy4 not capped` or `no cap seen`. Unreadable files are recorded as null and named
  "unreadable" and never fail the load. `FZ_POWERCHECK_CPUFREQ` overrides the cpufreq root.
- **Do not run `--load` inside the desktop.** The desktop session is watched by
  `kestrel-graphics.service`, whose experiment stop ends the whole session (and the test shell
  with it) when any CPU sensor reaches 80 C; the load takes the processor from about 35 C past
  80 C in under a minute (laptop evidence, 2026-12-06: the stop fired 52 s and 28 s after the load
  started, in two boots). So `--load` fails with "not started" while that unit is active, unless
  `--allow-desktop-stop` is given. Run the load from the text-console boot entry, where the unit
  is not started.
- It never writes any thermal, cooling, EC, hwmon, cpufreq or power-state attribute. The
  environment overrides `FZ_POWERCHECK_THERMAL`, `FZ_POWERCHECK_POWER_SUPPLY`,
  `FZ_POWERCHECK_CPU`, `FZ_POWERCHECK_BLOCK`, `FZ_POWERCHECK_KERNEL_BACKSTOP`,
  `FZ_POWERCHECK_UNAME_VERSION`, `FZ_POWERCHECK_BLUETOOTH`, `FZ_POWERCHECK_RFKILL`,
  `FZ_POWERCHECK_INPUT`, `FZ_POWERCHECK_VIDEO`, `FZ_POWERCHECK_DEV` and `FZ_POWERCHECK_SYSFS`
  exist for tests.

## Boot wrappers

- `sudo fz-04-boot1` runs fz-accept stage 1 (`--no-flatpak`), then
  `fz-powercheck --battery --ac --cpu --thermal --disk --expect-disk --bluetooth --keys --camera
  --video --expect-kernel-backstop`, asks the B1 human checks (touchpad gestures, brightness keys,
  volume/mute keys, microphone level, headphone jack, Bluetooth pair, camera frame, software
  video), then runs the load last as `fz-powercheck --load --minutes 10 --abort-c 95`. The
  automatic power/disk/device results are merged into the same report immediately before the
  human ones: the kernel backstop, Bluetooth adapter/rfkill/service (with the bounded scan as
  INFO), the volume/mute key codes, the camera node and frame attempt, and the software video
  decode. The human questions stay: they test what the sysfs checks cannot (that the desktop acts
  on the keys, that a real device pairs, that a visible picture appears). The load does not start unless the
  fz-powercheck thermal and AC results pass; a same-named coarse result from fz-accept is
  ignored. The load child's per-zone data is copied into the B1 report, and an interrupt still
  merges and writes every result collected so far; the interrupted child gets time to write
  its own report first. `--no-load`, or `--minutes` below 10, makes the verdict INCOMPLETE.
  Inside the desktop the load is skipped (INCOMPLETE) for the reason above, and the wrapper says
  so. A partial report is saved just before the load starts and replaced by the final one (same
  file name), so a power-off or a closed session during the load cannot lose the earlier results.
  `sudo fz-04-boot1 --load-only` (text-console boot entry) runs only the AC/thermal/kernel-backstop
  precheck and the load, and writes the report as `B1-load`; inside the desktop it fails with "not started".
- `sudo fz-04-boot2` runs fz-accept stage 2, the same read-only powercheck, and asks the
  brightness-restore question. AC is informational here; B2 has no charger requirement.
- `sudo fz-04-recovery` checks the text console, NVMe read-only flags and a USB write probe
  (a failure when nothing is mounted at the boot mount);
  it leaves the normal poweroff to the owner. It runs `fz-powercheck --disk --expect-disk`
  only, matching the B3 ledger, with no thermal check.
- No wrapper asks about audio output; that test is finished. `--no-prompts` records human checks
  as skipped. A skipped required human check makes the verdict INCOMPLETE, never PASS.
  `--report-dir DIR` overrides the report destination, and boot 1 accepts `--no-load`,
  `--load-only`, `--minutes` and `--abort-c`.
- Reports go to the boot Logs folder and to the persistent partition only when each is a
  real mount; a leftover directory after a failed mount is not used.

## Device-tree microphone fix-up (`--mic-vdd-micb`)

The 0.4 test image can carry an opt-in device-tree change for the internal microphones, applied to a rebuilt boot
image without a kernel rebuild: `FZ_DTB_EXTRA=--mic-vdd-micb builder/public-image/build-sound-uki.sh <base-uki> <out-uki>`.
`fz-dtb-fixup.py --mic-vdd-micb` appends `"VA DMIC0", "vdd-micb"` and `"VA DMIC1", "vdd-micb"`
to the `audio-routing` list of the one sound node that carries the VA DMIC routes (`/sound` on the 83N3), matching the
board file. Every existing route and its order is kept, a second run changes nothing, and the rule refuses (exit 1, no
output written) when that node is missing or the list already routes another source to `vdd-micb`. **UNPROVEN on
hardware:** the change counts as working only when the microphone check (B1, "microphone level") passes on the laptop.

## One command for the whole 0.4 test (`fz-04-all`)

`sudo fz-04-all` replaces the three separate boots by one start. From the first test entry
(record log, persistence on) it runs `fz-04-boot1 --no-prompts --no-load`, saves a state file on the
persistent partition (`/run/fz-persist/accept/fz-04-all.json`), and restarts the laptop by itself
after a 20 s countdown (Ctrl+C cancels and forgets the state). The boot menu returns to the default
entry; `fz-04-all-resume.service` (only active with `fz_persist=1` and only when the state file exists)
then runs `fz-04-all --resume`: it waits for the desktop session and the app restore, gives the
desktop 120 s to settle, runs `fz-04-boot2 --no-prompts`, writes `fz-04-all-<time>.json/.txt`
(one row per half, `INCOMPLETE` of a half is expected because no questions are asked), forgets the
state and powers off after 30 s (only when the summary was saved to the stick).

- The restart cannot be removed: boot 2 exists to prove that files, packages and Windows
  prefixes survive one. `--cold` powers off instead of restarting (press the power button; the second
  half still starts by itself). `--no-reboot` stops after the first half; `--then poweroff|windows|stay`
  chooses the ending (`--no-poweroff` is the same as `--then stay`); see the next section for `windows`.
- `--load` adds the all-core load as the last step, `--minutes N` (default 10) and `--abort-c C`
  (default 100, so that the userspace thermal guard, which starts stepping the CPU cap down at
  90 C, gets to act; 95 would end the load at the first 95 C sample as in the r48 run). The
  desktop's 80 C safety stop would end the session during the load, so the resume step stops
  `kestrel-graphics.service` (the supervisor closes its own session) and runs
  `fz-04-boot1 --load-only` from that background service; the screen switches to the text
  console. Stay with the laptop for that part.
- **Progress bar.** A moving bar shows the current step, its time and its usual length: in a small window on the desktop
  (`fz-04-all --watch`; closing it does not stop the test) and on the bottom line of the text screens of the load and the
  recovery check. The running test draws it, so a bar that stands still means a hanging system. A step that takes longer than
  usual is shown as that, never as finished. The usual times come from laptop runs and are only estimates.
- `--recovery` (opt-in, off by default) adds the B3 leg after boot 2 and the load: `fz-04-all`
  records the pending leg, writes `FroodzOS-autorun/recovery.json` on the stick, selects the
  release menu's `fz_recovery` entry with the stick's one-shot `next_entry`, rearms `BootNext`
  when the request allows it, and restarts. On that text-console boot
  `fz-04-recovery-autorun.service` (gated by `fz_recovery_autorun=1` and the request file) runs
  `fz-04-all --recovery-leg`: the request is archived first, `fz-04-recovery` runs by itself and
  writes its report to the stick Logs as before, then the final `fz-04-all` summary includes
  boot 1, boot 2, the load and the recovery verdict and the run ends as asked. The recovery entry
  still saves nothing (no `fz_persist`). If the entry is missing, the rearm fails or the menu
  cannot be set, there is no extra restart: the summary records the recovery check as not run
  and the run still ends as asked. A malformed or older-than-6-hours request is refused and set
  aside, so a hang or power-off cannot loop it.
- `--extra fan,fantest,bluetooth,audio,speakers,firewall,keepguard,openfiles` (or the request field `"extra"`)
  runs the small extra tests through
  `fz-test-queue` after boot 2 and its optional legs, before a recovery hand-over and before the ending.
  At most 12 ids may be listed. The list is kept in the persistent state across the restart and validated when read back; one summary
  row per item is added. A `FAIL`, `TIMEOUT` or `HUNG` item makes the overall verdict not `PASS`; `SKIP`
  does not. An empty list changes nothing in output or behaviour.
- A pending state older than 6 hours is forgotten when a new test starts (a request from Windows also replaces a younger unfinished
  one), and is ignored by the resume step, as is one found in the
  boot that wrote it; only one `fz-04-all` can run at a time (lock `/run/fz-04-all.lock`, a second start is refused); a second half
  that started and did not finish is not repeated (`--status` says so; run `sudo fz-04-boot2` by hand,
  then `sudo fz-04-all --cancel`). Without a mounted persistent partition the command refuses to start.

## Extra tests in a row (`fz-test-queue`)

`fz-test-queue --list` shows the known test ids, a fixed table in the tool: `fan` (`fz-fan status --json`,
read-only), `fantest` (`fz-fan test --yes --pwm 128 --seconds 20`, with its own limit of 40 s), `bluetooth`
(adapter present in `/sys/class/bluetooth`, then a scan of at most 10 s with
`bluetoothctl`; never pairs), `audio` (sound card in `/proc/asound/cards` and `amixer -c N controls`,
read-only; plays nothing and records nothing), `speakers` (left and right speaker check with its own
limit of 50 s), `firewall` (limit 40 s), `keepguard` (limit 40 s) and `openfiles` (limit 240 s).
`sudo fz-test-queue --items fan,fantest,bluetooth,audio --request-id ID` runs them in the order
given; an unknown or repeated id is refused before anything runs, and no command text, path or argument
comes from the request. Each item has its own time limit in the table; on timeout the whole process group
is killed, except `fantest`: it first gets SIGTERM and a grace period (10 s) so the tool can return control,
including its three give-back retries, and then the queue runs `fz-fan release` once and says so in the
reason. `fantest` is `PASS` only when the tool prints `PASS` and its JSON says `pass` and `give_back_ok`
are true; its reason line gives RPM before, highest RPM during and the hottest temperature. Before an item
starts its state `running` with the boot id is written atomically with fsync to
`accept/fz-test-queue.json` on the persistent partition; afterwards `PASS`, `FAIL`, `SKIP` or `TIMEOUT`
with a one-line reason and duration. A failed or timed-out item never stops the next one. An item left
`running` by an earlier boot id for the same request id is recorded as `HUNG` and not run again; finished
items are not run twice for the same request id. `--status` shows the saved results.

`firewall` proves with real TCP packets that incoming connections are refused. It creates a temporary
network namespace `fztqfw` and veth pair `fztqfw0`/`fztqfw1` with private addresses checked against the
addresses and routes in use, starts a tiny listener on the host side on a free high port and connects to
it from the namespace: the connection must not get through and the drop counter in table `inet froodzos`
(there is no other firewall command) must rise. Positive controls: the host must connect out to a
listener inside the namespace and ping from the namespace must be answered. IPv4 is required; IPv6 is
tested when it sets up. Namespace or veth unavailable is `SKIP` with the reason. The firewall is never
changed, flushed, reloaded or stopped; NetworkManager is told to ignore only `fztqfw0` at runtime, with
no profile written. Leftovers with those exact names are removed first and everything is removed on
success, failure, timeout or signal.

`keepguard` proves that `fz-persist` accepts only the partition on the start stick. It creates a sparse
32 MB image in a private `/dev/shm/fz-keepguard` folder, runs `mkfs.ext4 -L FROODZ_PERSIST` only on that
image file, attaches it read-write with `losetup`, and asks `fz-persist --check-device` (the same
parent-disk decision as the real run, mounting and writing nothing): the labelled loop device must be
refused with its normal reason. Positive control: the same option must accept the partition currently
in use at `/run/fz-persist` (asked only, never mounted again). The real partition is never unmounted,
relabelled, written or formatted. The loop device is detached and the folder deleted in every case, and
leftovers of an earlier run are cleaned first by exact name.

`openfiles` runs `/usr/local/bin/fz-open-test --json --seconds N` with its own time limit (240 s item
limit, 20 s left for the queue); exit 0 is `PASS`, 1 `FAIL`, 3 `SKIP`, and its JSON must carry string
fields `result` and `reason` matching the exit. A missing program is `SKIP` with the reason.

`speakers` proves that each speaker makes sound without a person listening. In the live user's PipeWire
session it records about 1.5 s of background, then for each side records while playing a 1.5 s sine tone
on that channel only (1000 Hz left, 1500 Hz right) at digital amplitude 0.20 of full scale with a soft
fade in and out, and compares the Goertzel energy at that frequency with the background and with a
neighbouring frequency (written in plain Python). `PASS` needs both tones clearly found (at least 10 dB
above both the background and the neighbour and above -75 dBFS); a failure names the side not heard and
prints the levels in dB for both sides. If the microphone records only digital zeros or nothing can be
recorded, the item fails with `microphone recorded nothing` and never passes. Missing tools or no desktop
PipeWire session give `SKIP` with the reason. The system volume is set to a fixed moderate value through
`wpctl` only when `wpctl` works, and the old volume and mute state are put back in every case (also on
failure or timeout); no amplifier or mixer control is touched and no driver is unloaded or rebound. The
tones and recordings stay in a private temporary folder in memory (`/dev/shm`) and are always deleted;
they are never saved and never logged. A speaker that is swapped left/right cannot be detected by this
method: the test only shows that the left and the right channel each reach a speaker.

## Hands-off from Windows and back (`fz-04-autorun`, `tools/fz-stick-test.ps1`)

Added in the r51 test build. The workflow is named **One-Shot BootNext** (see [ONE-SHOT-BOOTNEXT.md](ONE-SHOT-BOOTNEXT.md)
for the idea, the safety rules, the emulator evidence and the planned repair feature). Two separate pieces, both limited
to the test stick:

**Stick to Windows (menu v63).** The stick menu has an entry `Windows (internal disk)` (id `fz_windows`) that
looks for `\EFI\Microsoft\Boot\bootmgfw.efi` on the internal disk's boot partition and chain-loads it. At
the top of the menu GRUB reads `next_entry` from `boot/grub/grubenv` on the stick (the standard 1024-byte
GRUB environment block): if set, that entry becomes the default for this start only, the timeout is 3 s
and the value is cleared again. `sudo fz-04-all --then windows` ends with a restart into Windows. When the
firmware itself starts Windows next (no one-time start set, first entry of `BootOrder` is an active entry that runs
`bootmgfw.efi`, which is the case on the laptop), the firmware does it and the menu is not involved; a stale
`next_entry` is cleared. Otherwise it writes `next_entry=fz_windows`, counts
down 30 s (Ctrl+C cancels and clears it) and restarts; without the menu entry or a writable stick it
falls back to power-off and says so. A normal start, or a missing or damaged `grubenv`, changes nothing.
The block is written and read back by `fz_diag` (`grubenv_encode`, `grubenv_decode`); other variables
in it are kept.

**Windows to stick.** Windows can start the stick only through a firmware boot entry, which the stick cannot
create itself. `tools/fz-stick-test.ps1` (elevated PowerShell) does, and only for the stick that has label
`KESTREL_A64`, model `Kingston DataTraveler 3.0`, bus USB, filesystem not dirty:

| Action | What it does |
|---|---|
| `Status` | shows the stick, the menu support, the firmware entry, a pending request; changes nothing |
| `Setup -Yes` | creates ONE firmware entry `FroodzOS test stick (one-shot)` for `\EFI\BOOT\BOOTAA64.EFI` on the stick (`bcdedit /copy {bootmgr}`); it is not added to the normal boot order |
| `Run -Yes [-Load] [-Recovery] [-Minutes N] [-Then windows, poweroff or stay] [-Restart] [-Extra fan,fantest,bluetooth,audio,speakers,firewall,keepguard,openfiles] [-NewKernel] [-PreviousKernel]` | sets the stick's one-shot menu entry (`next_entry=fz_selftest` on a new stick, or `fz_selftest_prev` with `-PreviousKernel`; `-NewKernel` still selects `fz_selftest_next` on an old stick and means the normal self-test on a new one; both together or a missing entry are refused before arming; otherwise it clears it), writes `FroodzOS-autorun\request.json` on the stick and sets a one-shot start (`bootsequence`) of that entry; with `-Restart` restarts after `-Delay` seconds (`shutdown /a` cancels); `-SignIn` makes that a restart after which Windows signs the last user in and locks the screen (its own restart sign-on; Windows refuses it on a managed laptop while Secure Boot is off). `-Recovery` (default off) adds the B3 leg described above; `-Extra` (default off) adds the extra tests described above and writes the field `extra` only when used |
| `OneShot -Yes [same options as Run]` | `Setup` (only when the entry is missing) and `Run` in one go; the stick is checked first, so nothing is created for a stick that is not ready. `tools/one-shot-bootnext.cmd` (copied to `FroodzOS-autorun\One-Shot BootNext.cmd` on the stick) asks for Administrator rights, shows what it will do, waits for a key press and runs `OneShot -Yes -Then windows -Restart -Delay 60` |
| `Cancel` | withdraws the request and the one-shot start |
| `Report` | prints the latest `fz-04-all-*.txt` summary from the stick |
| `Remove -Yes` | deletes only the entry that Setup created |

The firmware boot order and the Windows boot configuration store are not changed beyond that one entry; a
one-shot start is consumed by the firmware on its next start, so a hung test followed by a forced power-off
returns to Windows.

**On the stick.** The two test entries carry `fz_test_autorun=1`. With that flag, `fz_persist=1` and a request
file, `fz-04-autorun.service` runs `fz-04-autorun`: it checks the request (version 1, id of letters, digits,
`._-`, at most 12 hours old by a required `created_epoch`, 1 to 60 minutes, ending `windows`, `poweroff` or `stay`,
optional `rearm`, optional `extra` list of at most 12 known extra test ids; any other field refuses the request), moves it to
`FroodzOS-autorun/done/` **before** starting anything (so it can never run twice), and starts
`fz-04-all --auto --then <ending> [--load --minutes N]`. `--auto` waits for the desktop session and the
app restore plus 120 s, then runs the first half. `sudo fz-04-autorun --check` shows what is pending.
The older private hook `fz-stick-autorun` (flag `fz_autorun=1`) is a different mechanism and is not triggered.

**The opt-in recovery leg (B3).** A request may carry `"recovery": true` (`-Recovery` on the Windows tool,
default off; old requests behave exactly as before). After boot 2 and the load, `fz-04-all` writes
`FroodzOS-autorun/recovery.json` on the stick with the half results and the requested ending, sets the menu's
one-shot `next_entry=fz_recovery`, rearms `BootNext` when the request has `rearm`, and restarts. The recovery entry
is the same text console that saves nothing; its kernel line carries `fz_recovery_autorun=1`, which no other entry
has. `fz-04-recovery-autorun.service` starts `fz-04-all --recovery-leg` only on that entry and only while the request
file exists; the tool moves the request to `done/` before running `fz-04-recovery`, so it can never run twice. It then
writes the final summary (boot 1, boot 2, load, recovery) and ends as asked. The request is refused when older than
6 hours or malformed, and a missing recovery entry, a failed rearm or a failed restart means no restart in the middle:
the summary records the recovery check as not run and the run ends as asked. The persistent state is marked
`recovery-pending` before that restart; `--status` and `--cancel` handle it.

**The restart in the middle (r52).** The firmware uses the one-time start up at the first boot and the stick is not in
the firmware's boot order, so the restart between the two halves would land in Windows (the first real run showed
exactly that). When the request carries `"rearm": true` (the Windows tool sets it unless `-NoRearm`), `fz-04-autorun`
starts `fz-04-all --rearm-bootnext`, and just before that restart `fz_diag.arm_one_shot_restart()` sets the firmware
variable `BootNext` once more. It writes only that one variable, and only when everything checks out: the firmware
variables are readable, exactly one active entry `FroodzOS test stick (one-shot)` for `\EFI\BOOT\BOOTAA64.EFI`
exists, `BootCurrent` says this very boot was started from that entry, and no other one-time start is set.
`BootOrder`, `Timeout` and every `Boot####` are only read. If a check fails or the write is refused, the test does
not restart in the middle: it writes the summary (second half: FAIL, not run, with the reason) and ends as asked. If the
restart command fails after arming, `BootNext` is removed again. The image has no `efibootmgr`; `fz_diag` reads and
writes `/sys/firmware/efi/efivars` itself (`tests/test_fz_04_all.py`, class `FirmwareVariables`, pins this against
fake variable files shaped like the laptop's own).

**One run at a time, pop-ups.** The automatic start is silent for about 3 minutes (desktop settle). A second
`fz-04-all` typed meanwhile is refused with a message, and a desktop pop-up (`notify-send`) says that the test is
running by itself; further pop-ups announce the restart and the ending.

Status: the menu logic is tested in the emulator against the stick's real GRUB (six cases) and by unit tests. First laptop run (2026-12-07): the
firmware accepted the created entry and the one-time start, and the request ran by itself; the restart between the two halves went to Windows
because the one-time start is consumed, so the second half and the return through the stick's menu are not yet proven on the laptop.
See [ONE-SHOT-BOOTNEXT.md](ONE-SHOT-BOOTNEXT.md).

## Tests

`tests/test_fz_powercheck.py`, `tests/test_fz_boot_wrappers.py`, `tests/test_fz_04_all.py`, `tests/test_fz_04_autorun.py`,
`tests/test_fz_04_recovery_leg.py`, `tests/test_fz_test_queue.py` and `tests/test_fz_diag.py`
use fake sysfs trees and stub the child commands. They cover source-qualified lookups, the
20-zone load guard, mid-run zone loss, the 100 C clamp, real PMIC zone names, disk expectation,
sane battery values, signal-safe reports, the persistence mount check and INCOMPLETE verdicts.
`test_fz_04_recovery_leg.py` covers the opt-in recovery leg: off by default, boot 2 ordering and handover,
the recovery entry doing nothing without a valid request or on any other boot, no third restart when the
leg cannot be armed or selected, the request archived before the check, the combined summary and no loop.
`DeviceChecks` in `test_fz_powercheck.py` adds fake trees for every 0.4 device check: the pinned
kernel backstop (missing pin, matching pin, mismatched `uname -v`, wrong delay, malformed pin,
path and running-version overrides), Bluetooth
(no adapter, no bluez, pass, blocked/unreadable rfkill, inactive service, bounded scan as INFO),
the volume/mute key bitmap word order, the camera node/frame paths and the ffmpeg/GStreamer
decode, including the environment overrides through the real command line.
`tests/test_pkgs_04_extra.py` checks the 0.4 extra package list. Process and fake-child tests are
skipped on Windows.
