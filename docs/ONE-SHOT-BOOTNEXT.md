# One-Shot BootNext

Named by the owner on 2026-12-07. **One-Shot BootNext** is the way FroodzOS starts another system exactly once and then
lets the normal boot order take over again. It never changes the normal boot order.

| Direction | Mechanism | Where it lives | State |
|---|---|---|---|
| Windows to the stick | The firmware's one-time start (`BootNext`, set with `bcdedit /set {fwbootmgr} bootsequence <id>`) of ONE extra firmware entry for the stick | `tools/fz-stick-test.ps1` (`Setup`, `Run`, `OneShot`) and the launcher `tools/one-shot-bootnext.cmd` | **Proven on the laptop, first leg (2026-12-07):** the entry was created (`device partition=E:`), the firmware boot order stayed `{bootmgr}` only, and the one-time start booted the stick once from Windows. The firmware does not repeat the one-time start, so a restart inside the stick goes back to Windows (see below). |
| Stick to Windows | The stick menu's one-shot `next_entry` in `boot/grub/grubenv`, which makes the menu's `Windows (internal disk)` entry (id `fz_windows`) the default for one start and clears itself | menu v63, `fz_diag.set_next_boot_entry`, `fz-04-all --then windows` | Menu logic proven against the stick's real GRUB in the emulator (6 cases, below). Whether GRUB reaches Windows Boot Manager on the laptop is not yet known. |
| On the stick after the start | `fz-04-autorun` finds the request Windows left on the stick and starts `fz-04-all --auto --then <ending>` | `fz-04-autorun`, `fz-04-autorun.service`, flag `fz_test_autorun=1` | Ran with a real request on the laptop: the request was archived to `done/` before anything started, and `fz-04-all --auto` began its first half after the desktop settle (about 3 minutes). |

One command for the whole round trip, from Windows with the stick plugged in (the launcher asks for Administrator rights
once and for a key press):

```
tools\one-shot-bootnext.cmd
tools\fz-stick-test.ps1 OneShot -Yes -Then windows -Restart -Full
tools\fz-stick-test.ps1 OneShot -Yes -Then windows -Restart [-Load] [-Recovery] [-Gate05] [-Android] [-Minutes N]
```

Details of each part: [DIAGNOSTICS-0.4.md](DIAGNOSTICS-0.4.md#hands-off-from-windows-and-back-fz-04-autorun-toolsfz-stick-testps1).

## Every unattended start comes back to Windows (`fz-return`)

`Run`/`OneShot`, and every restart a running test asks for, write `fz_return=1` next to `next_entry` in the stick's
`grubenv`. The menu then adds `fz_return=1 panic=10 softlockup_panic=1 watchdog_thresh=30 systemd.watchdog_sec=60`
to that one start. Starting the stick by hand, or with `Start -Entry`, adds nothing. Picking another entry by hand during
the 3-second countdown of an automatic start keeps the mark.

| What goes wrong | What brings the laptop back |
| --- | --- |
| The test never starts, or is refused | `fz-return`: restart after 5 minutes with no test running |
| The test never ends | `fz-return`: restart after 3 hours |
| The kernel crashes or a processor stops responding | `panic=10` restarts after 10 seconds |
| The whole laptop freezes | the hardware watchdog (not proven on this laptop yet: run `-ProveWatchdog`) |
| The shutdown hangs | forced after 5 minutes (`reboot.target`, `poweroff.target`) |

`fz-return` says on the screen why it is restarting and waits 60 seconds. To stay: `sudo systemctl stop fz-return`.
A test asked to end with `-Then stay` switches it off by itself. It leaves a line in
`FroodzOS-autorun/return-guard.txt` (printed by `Report`) and one line every 30 seconds in this start's
`Logs/boot-.../return-guard.log`, which shows how far a start got when it froze.

Not covered: a hang before FroodzOS's services start (in the early boot there is no watchdog yet).

## The 0.4 self-test entry on the release menu

The release menu (`builder/public-image/make-menu-release.py`) now carries the entries the 0.4 self-test needs, so
the exact release image can be tested from its own menu instead of a hand-made test menu:

- `FroodzOS - 0.4 self-test (restarts once)` (id `fz_selftest`): the 7.3.10 desktop kernel line with `cow_spacesize=3G`
  and `fz_sound=1 fz_persist=1 fz_test_autorun=1`. Only a boot with `fz_test_autorun=1` lets `fz-04-autorun` act on
  a request, so a normal start of the release image does not run the test. The previous-kernel self-test has id
  `fz_selftest_prev` and adds `fz_entry=fz_selftest_prev`; the fallback-touchpad entry stays on 7.3-rc3 and its title says so.
- `recovery - text console, nothing saved` (id `fz_recovery`): the 7.3.10 text-console recovery entry, carrying
  `fz_recovery_autorun=1` and still no `fz_persist=1`. The flag gates the opt-in automatic B3 leg; the entry
  itself saves nothing.
- `Windows (internal disk)` (id `fz_windows`): the same chain-load entry as the stick menu.

The top of the menu also reads the one-shot `next_entry` from `boot/grub/grubenv` (`insmod loadenv`,
`load_env next_entry`): a non-empty value becomes the default for one start (timeout 3 s) and is cleared again.

When the stick's menu has `--id fz_selftest`, `tools/fz-stick-test.ps1 Run`/`OneShot` writes
`next_entry=fz_selftest` when it arms the test, so the first boot after the firmware's one-time start opens the
self-test entry instead of entry 0. `-NewKernel` is still accepted: on an old stick with `--id fz_selftest_next` it
selects that entry, on a new stick it means the normal `fz_selftest`. `-PreviousKernel` selects `fz_selftest_prev`
and is refused, as is `-NewKernel -PreviousKernel` together or a missing wanted entry, before anything is armed. A
menu without a self-test id (older test menus) behaves as before for a plain run: the value is only cleared.
`Cancel` clears it in both cases, and `Status` shows the value and whether the entry exists.

Before the restart in the middle, the stick's `fz-04-all` sets `next_entry` with
`fz_diag.selftest_entry_id()`, so the second boot opens the same self-test entry and kernel as the first
(`fz_selftest` for 7.3.10, `fz_selftest_prev` for the previous kernel). Older test menus without that id are left alone.

## The opt-in recovery leg (B3)

`Run`/`OneShot -Recovery` (default off) adds the last automated leg. The request carries `"recovery": true`; after
boot 2 (and the load) `fz-04-all` records the leg, writes `FroodzOS-autorun/recovery.json` on the stick, sets the
stick menu's one-shot `next_entry=fz_recovery` and, when the request allows a rearm, `BootNext` for the same firmware
entry once more, then restarts. `fz-04-recovery-autorun.service` runs only on that entry (`fz_recovery_autorun=1`)
and only while the request file exists: it moves the file to `done/` before running `fz-04-all --recovery-leg`, which
runs `fz-04-recovery`, writes the final `fz-04-all` summary with all legs, and ends as asked (Windows, power off or
stay).

Safety of the leg:

- The recovery entry stays the text console that saves nothing: no persistence flag, no state in RAM carried over.
  The only state is the request file on the stick and the pending state on the persistent partition, both written
  before the restart.
- The request is archived before `fz-04-recovery` starts, so a crash, hang or forced power-off cannot run it twice;
  it is also refused and set aside when it is older than 6 hours or malformed.
- The restart uses only the existing one-time mechanisms (`BootNext` via `fz_diag.arm_one_shot_restart` and the
  menu's `next_entry`); the firmware boot order is never touched. If the recovery entry is missing from the menu, the
  rearm fails, the menu cannot be set, or the restart command fails, no restart happens: the summary records the
  recovery check as not run with the reason and the run ends as asked.
- On every other entry the unit does nothing: the recovery entry's kernel flag is absent, and normally no request
  file exists either. `sudo fz-04-all --cancel` also removes a leftover recovery request.

## The opt-in 0.5 load gate (B5) and Android legs

Two more opt-in legs ride the same one-boot test; both are off by default and old requests behave exactly as before.

**`-Gate05` (request `"gate05": true`).** The load leg runs the 0.5 long gate `fz-05-load` instead of
`fz-04-boot1 --load-only`. Like the 10-minute load it runs on the text console after the desktop is closed, because the
gate refuses to start inside a desktop. It is 45 minutes by default, aborts and fails at 95 C and requires the charger;
`-Minutes` (1-60, the same range as before) sets its duration. The fz-04-all report carries the gate's verdict and its
`SUMMARY` line as one item; a failed, incomplete or missing result keeps the whole run from being PASS. `-Gate05`
implies the load (`"load": true` is written too); `-Load` alone still means the 10-minute load.

**`-Android` (request `"android": true`).** After the normal boot 1 checks, `fz-04-all` runs

```
fz-waydroid lifecycle --before --apks <stick>/FroodzOS-addons/android-apks --state <persist>/accept/fz-waydroid-lifecycle.state --report <persist>/accept/fz-waydroid-lifecycle-before.txt
```

and after the normal boot 2 checks the matching `--after` with the same state file, so the state survives the restart on
the persistent partition. Each boot's `RESULT` line is one item in the fz-04-all summary; `PREPARED` (boot 1) and `PASS`
(boot 2) are the good outcomes. Nothing is downloaded, `fz-waydroid init` is never run, and nothing beyond the lifecycle
check itself is started. If the Android images are not initialised, the APK folder or its `apps.tsv` is missing, or the
persistent partition is absent, the item is `SKIP` with that reason and the requested leg makes the run INCOMPLETE (never
PASS). The desktop is closed for the load only after the Android `--after` check has run.

## Start one menu entry once (no automatic test)

`Start` boots the stick once into a chosen menu entry and writes no request, so `fz-04-autorun` does nothing and the
entry runs by itself for interactive checks. It needs `-Yes` and the firmware entry from `Setup`, and it refuses while
a test request is waiting on the stick (run `Cancel` first).

```
tools\fz-stick-test.ps1 Start -Entry 2 -Yes -Restart   # desktop with sound and persistence, for the B1 questions
tools\fz-stick-test.ps1 Start -Entry 4 -Yes -Restart   # recovery text console, for B3
```

`-Entry` is either the menu order counted from 0 (entry 0 is the first `menuentry` line in `boot/grub/grub.cfg`) or
an entry id such as `fz_windows`. The tool prints the chosen entry's title before it arms the start. `Cancel`
withdraws the one-time start and clears the stick's one-shot `next_entry`.

## Why it is safe to try

- The firmware boot order, timeout and default are never written. The one extra firmware entry is not added to the display
  order, and its one-time start is consumed by the firmware at the next start, so a hung test followed by a forced power-off
  starts Windows again.
- `tools/fz-stick-test.ps1` writes only the stick (a request file and the stick's `grubenv`) and creates or removes only the
  entry it created itself, found by its exact description. It copies `{bootmgr}` but never changes or deletes it, and never
  touches the Windows boot configuration store otherwise. `tests/test_fz_stick_test_script.py` pins this.
- The stick must be exactly the test stick (label `KESTREL_A64`, `Kingston DataTraveler 3.0`, USB, not dirty), and every
  changing action needs `-Yes`. The launcher shows what it will do and waits for a key press before it passes `-Yes`.
- A request on the stick is moved to `FroodzOS-autorun/done/` before anything starts, so it cannot run twice; requests
  older than 12 hours or with unknown fields are refused.

## Emulator evidence (menu v63, stick's real GRUB, 2026-12-07)

`grub-nextentry-test.py` builds a disk image with the stick's `BOOTAA64.EFI` and module folder and the real v63 menu text (only
echo lines and the Linux entry bodies differ), writes `grubenv` with the real Linux-side writer and boots it:

| Case | Result |
|---|---|
| `next_entry=fz_windows` | The Windows entry ran once and chain-loaded a second GRUB; its menu read an empty `next_entry`; `grubenv` stayed a valid 1024-byte block with `next_entry` empty |
| empty block | Default entry; file unchanged byte for byte |
| no `grubenv` file | Default entry; no file created |
| 1024 zero bytes | Default entry; no hang |
| other variables in the block | Kept after the one-shot (`saved_entry` survived) |
| unknown entry id | Default entry; value cleared |

This shows the format written from Linux is read by real GRUB and that `save_env` works on a FAT partition. It does not show
anything about the laptop's firmware or Windows.

## Repair feature (planned, not built)

The same mechanism is meant to become a repair path. Nothing below exists yet; it is the design the owner asked to keep
for later.

1. **`fz-stick-test.ps1 Repair`** (Windows, elevated, `-Yes` for changes). Brings the stick and the firmware back to a clean
   known state after an aborted or hung run: removes a stale one-time start and a stale request, clears `next_entry`,
   checks that the menu and both roots match the staged hashes (restores the menu from `stick-backup` only when asked),
   re-creates the firmware entry when it is missing, then prints one status block. Read-only by default.
2. **Boot any entry once.** Give each menu entry an id (`fz_test`, `fz_recovery`, `fz_r46`, `fz_windows`) and let `Run -Entry <id>`
   write that id as `next_entry`, so the same one-time start can open the recovery text console or the released fallback
   without touching the stick by hand.
3. **Rescue report from the stick.** An entry that runs read-only checks of what Windows left behind (is the Windows boot
   manager file present on the internal boot partition, its size and time, free space) and returns to Windows through
   `--then windows`. The internal disk stays read-only; anything that would write to it is a separate owner decision.
4. **Stale-state detector.** `Status` and `fz-04-autorun --check` already show a pending request and a set `next_entry`;
   the repair step would add the age and offer the matching cleanup.

Build it after the second leg works (below); the first run showed what this firmware does with the entry.

## First laptop run (2026-12-07, r51)

| What | Result |
|---|---|
| Entry creation | Worked: `bcdedit /copy {bootmgr}`, `device partition=E:`, `path \EFI\BOOT\BOOTAA64.EFI`; `displayorder` unchanged |
| One-time start from Windows | Worked: restart at 21:03:48, stick up at 21:05:42, the one-time start was consumed afterwards |
| Request handling on the stick | Worked: archived first, then `fz-04-all --auto --then windows` ran the first half |
| Restart between the two halves | **Went to Windows, not back to the stick**: the firmware's normal order has only Windows, and the one-time start was already used. Second half and load did not run |
| Stick-to-Windows ending (`next_entry`) | Not reached on the laptop (the test never got to its ending); still proven only in the emulator |
| Checks of the first half | FAIL 43/3 (automatic run) and 45/2 (a second run started by hand at the same time): the Internet/DNS check failed in both, and the pinned 7-Zip arm64 install failed in the overlapping run only. Two runs overlapped because the automatic run waits about 3 minutes in silence and `sudo fz-04-all --then windows` was typed meanwhile |

## The r52 answer (owner chose option A on 2026-12-08)

Firmware facts read read-only from Windows after the first run (`GetFirmwareEnvironmentVariable`): `Boot0000` = the one-shot entry (active, hard-drive node partition 1, file `\EFI\BOOT\BOOTAA64.EFI`), still there after the one-time start; `Boot0004` = Windows Boot Manager; `BootOrder` = `0004` only; `BootNext` absent (used up); `BootCurrent` = `0004`; `Timeout` 0. So Linux can point `BootNext` at `Boot0000` again.

1. **Second one-time start.** Before the restart in the middle, `fz-04-all --rearm-bootnext` (passed by `fz-04-autorun` when the request has `rearm: true`, which `fz-stick-test.ps1` writes unless `-NoRearm`) calls `fz_diag.arm_one_shot_restart()`: the only variable it can write is `BootNext`, and only if the entry is unique and active, `BootCurrent` equals its number, and no other `BootNext` is set. Everything else is read only. If any check fails, there is no restart in the middle; the summary records the second half as not run, with the reason, and the run ends as asked.
2. **Ending.** `--then windows` first asks whether the firmware itself starts Windows next (no `BootNext`, `BootOrder[0]` is an active `bootmgfw.efi` entry). If yes the stick's menu is not needed and a stale `next_entry` is cleared; if not, the menu route (`next_entry=fz_windows`) is used as before.
3. **One run at a time.** A lock `/run/fz-04-all.lock` refuses a second `fz-04-all` start (and a second resume).
4. **Stale state.** `start()` forgets a pending state older than 6 hours (a younger one still blocks, with the `--cancel` hint).
5. **Pop-ups.** `notify-send` messages during the silent settle, before the restart and before the ending.
6. **Reviewed before it was built.** An independent read-only review of this code found, and the build fixed: an unreadable existing `BootNext` must count as someone else's (never written over), a write that does not read back is taken back, an interrupt after arming takes it back, `--cancel` takes the same lock, a failing restart command at the end clears the menu's `next_entry`, and the autorun request is validated strictly (known fields only, `created_epoch` required and finite, `version` an integer).
7. **Emulator evidence (2026-12-08).** The final r52 image passed the emulator main test and the two-boot install/restore cycle (`public-image-r52-qemu-main` and `-cycle`, both `passed`). A self-test as root in the guest used a real efivarfs: the helpers read `BootCurrent` and the entries, refused to arm with no entry, wrote a test entry and `BootNext` (read back 240), refused when the boot did not come from the entry, withdrew `BootNext` and removed the test entry, leaving no variable behind. This proved the write path in the emulator; the laptop accepted the write too (see the second laptop run below).

## Second laptop run (2026-12-08, r52): the whole round trip works

Run by the agent at the owner's explicit request (the owner said UAC is off and told it to run the launcher's own command, elevated, from the stick's copy of the tool): `fz-stick-test.ps1 OneShot -Yes -Then windows -Restart -Delay 60`.

| Step | Evidence |
| --- | --- |
| Request | `20261208T182228Z`, `then: windows`, `load: false`, `rearm: true`; archived to `done/` by the stick with outcome `started` |
| Boot 1 (stick, one-time start from Windows) | `fz-04-autorun` accepted the request and started `fz-04-all --auto --then windows --rearm-bootnext`; waited for the desktop plus 120 s; `fz-04-boot1` 46 pass, 0 fail, 14 skip (nothing asked), verdict INCOMPLETE as expected without prompts |
| The restart in the middle | journal: "The firmware's one-time start is set once more (BootNext), for the stick's one-shot entry only", then `systemctl reboot`; the firmware started the stick again |
| Boot 2 | `fz-04-boot2` 31 pass, 0 fail, 2 skip (a Flatpak that was not installed, brightness restore not asked); Internet download 0.5 MB/s; home marker, `htop` restore, AppImage and both 7-Zip builds survived the restart |
| Summary | `fz-04-all` verdict PASS (the load skipped: not requested) |
| Return | journal: "The firmware starts Windows by itself after the restart" (no `BootNext`, `BootOrder[0]` = Windows Boot Manager), 30 s countdown, Windows up at 20:35 local; `grubenv` empty, no request left, boot order `{bootmgr}` first |

Timeline (UTC): request 18:22:28, boot 1 up 18:25, first half done 18:29:57, boot 2 up 18:30:25, summary 18:34:40, Windows 18:35:33.

Findings:

1. **The firmware added an entry by itself.** After the run `BootOrder` = `0004 0001`: `Boot0001` "EFI USB Device (KingstonDataTraveler 3.0)" (USB path plus the stick's partition 1) was appended at the end. Before the run (dump `fw-vars.log`) there were only `Boot0000` (ours) and `Boot0004` (Windows). The r51 run did not leave it. Windows is still first, `BootNext` is consumed, `Boot0000` is unchanged. It was not written by our code (Windows writes only its own entry and `bootsequence`, Linux writes only `BootNext`); the dump is `fw-vars-after-r52.log`. Leave it unless the owner wants the firmware list as before (removing it and the `BootOrder` tail is a firmware change that needs a yes, and the firmware may add it again).
2. **The charger was not connected during the test.** Linux read all supply nodes as 0 and the battery went 98 % to 97 % discharging, although Windows saw AC just before. The load was not requested, so nothing depended on it; the load run needs the charger.
3. **Cosmetic.** The boot 2 console still prints the old hint "NEXT: shut down normally; boot the recovery text entry for fz-04-recovery." before the ending; harmless, to be cleaned up in a later build.
4. **Not done.** The 10-minute load, the questions-based checks and a forced power-off during a one-time start were not part of this run.

## GPT sticks (candidate c1, 2026-12-08): two tool fixes

The c1 candidate image made the stick GPT: partition 1 is now an EFI system partition (FAT32, label `KESTREL_A64`) and the persistent ext4 partition stays behind it. Two things in `fz-stick-test.ps1` broke on that layout and are fixed:

1. **No drive letter.** Windows gives an EFI system partition no drive letter, so the tool found no stick. It now finds the volume by its label alone, checks that it sits on the USB Kingston test stick, and only then gives that partition a drive letter (`Add-PartitionAccessPath -AssignDriveLetter`); the dirty check follows as before. Windows keeps the letter until the stick is unplugged. Reading or writing that partition needs an elevated shell, which the tool already requires.
2. **The entry stayed in the boot order.** `bcdedit /copy {bootmgr}` put the new firmware entry into `displayorder`, and Setup did not notice because it read only the first line of that list (bcdedit prints each further id on its own indented line). The entry was removed by hand (`bcdedit /set {fwbootmgr} displayorder <id> /remove`). Setup, Status and the before/after lines now read the whole list; Setup removes the entry if it is anywhere in it and rolls the entry back if it is still there afterwards.

## A start that did nothing (candidate c6, 2026-12-26) and what prevents it now

The one-time start worked and the self-test entry was opened, but only the desktop came up. The freshly written stick
lacked the marker file `KESTREL-LOG-TARGET`: without it the boot logger stays off and leaves the stick read-only,
`fz-04-autorun` could not move the request away (`Read-only file system`) and, as designed, started nothing. The reason
went only to the journal, which nobody saw. The same program on a FAT image mounted read-only gives the same message.
Both 7-Zip installers and the sound-firmware folder were missing from the stick too.

| Where | What changed |
|---|---|
| Windows, before arming | `Run`/`OneShot` refuse to go on, and arm nothing, when the stick lacks something the requested parts need: free space, charger, Windows test installers, `apps.tsv` and every app in it (with its SHA-256). A missing or altered marker file is put back |
| Windows, after arming | The marker, the request, `next_entry` and the one-time start are read back. If one is wrong, all of it is taken back and the computer is not restarted |
| Windows, `Cancel` | It ended with an error when no restart was pending and left the stick armed (found in the rehearsal); it now always goes on |
| Windows, one word | `-Full` means `-Load -Gate05 -Android -Recovery` |
| FroodzOS | `fz-04-autorun` and `fz-04-all` make the boot stick writable themselves; the marker is no longer needed for a test to start (`fz-bootmnt-ro` still makes it read-only at shutdown) |
| FroodzOS | A test that does not start says why on the desktop and in `FroodzOS-autorun/last-result.txt`; `Report` prints it |
| FroodzOS | A clock that is behind no longer refuses the request or forgets the second half or the recovery check; only a request that is too old is refused. Waiting for the desktop no longer depends on the clock |

The Windows part works with candidate c6 as it is. The FroodzOS part needs the next image build. A hang of the kernel or
the firmware can still stop a run; a forced power-off then starts Windows, because the normal boot order is unchanged.
