# One-command acceptance test (`fz-accept`)

`fz-accept` is the single command that produces the laptop evidence the promotion gates ask for (`POLICY.md`, gates 2 and 3). The owner
boots one menu entry, runs it, shuts down, boots the **same** entry again and runs it once more. Both runs write a report to the stick
(`Logs/boot-<id>/accept-stage<N>-<time>.json` and `.txt`, readable from Windows) and to the persistent partition. Nothing is installed or
changed except through `fz-app` and, from source after `0.2.0-alpha.2`, the pinned Windows test programs described below; no setting
of the machine is touched.

```
fz-accept            # first boot: checks and installs (no questions); second boot: restore checks
fz-accept --no-flatpak --no-prompts   # automatic checks only (used by the emulator test)
fz-accept --no-windows                # leave out the Windows test programs
fz-accept --windows-dir DIR           # take the test installers from DIR
```

It also exists in the application menu as "FroodzOS acceptance test". Run it as the normal user (a plain `fz-accept` in Konsole); if it is started as root it hands over to the desktop user by itself.

## What it checks and which gate it feeds

| Check | Gate in `POLICY.md` | Evidence class it can give |
|---|---|---|
| image identity, running on the Lenovo 83N3 | 2 | laptop (the report says when the machine is not the target) |
| systemd running, no unexpected failed unit (`iio-sensor-proxy` is skipped by a drop-in since dev.15; it stays on the allow list), no kernel oops/BUG/panic/lockup, internal disk read-only, recorder running | 2 | laptop |
| Wi-Fi connected, default route, a real download with its speed, Wi-Fi did not drop during the test | 2 (network workflow) | laptop |
| battery readable, hottest sensor below 80 C, ADSP running | 2 (power and thermal limits) | laptop |
| sound card, backlight, touchpad, Bluetooth, display outputs | 2 | laptop |
| persistent partition mounted with its binds, `fz-app install` of an Arch package, the record readable without sudo, optional Flatpak install | 3 | laptop |
| home marker file, the installed package and the Flatpak app **after the reboot**, restore unit result, restore log, Wi-Fi back by itself | 3 (declared persistent features survive the required reboot) | laptop, needs the second run |
| `fz-open` classifies a zip, a text file and a Windows program; Wine prints its version; the `fz-webapp --list` service list has eight names (seven Microsoft 365 menu entries are installed) | main goal | laptop |
| with `--full` only, five questions a person can answer: desktop usable, touchpad buttons right, brightness keys, external display, the Open Anything click | 2 | laptop (answers are recorded as given; "skip" is never counted as a pass) |

## Windows test programs and the Open Anything log (in source after `0.2.0-alpha.2`)

The owner puts the official 7-Zip 26.06 installers `7z2606-arm64.exe` and `7z2606-x64.exe` and, optionally, the official
SumatraPDF 3.6.1 ARM64 installer `SumatraPDF-3.6.1-arm64-install.exe` from
`https://www.sumatrapdfreader.org/dl/rel/3.6.1/` (AGPL-3.0; none of them shipped in the image or this repository)
in `FroodzOS-addons/windows-tests/` on the stick; `--windows-dir` or `FZ_ACCEPT_WINDOWS_DIR` names another folder. Without the
SumatraPDF file its line is information (an older stick still passes); without a 7-Zip file its check is skipped. A file whose
SHA-256 differs from the one pinned in `fz-accept` is **not run** and fails.

| Stage | What is checked |
|---|---|
| 1 | each installer is copied to a private folder under `~/.cache`, installed with `fz-wine-run` (7-Zip `/S`, SumatraPDF `-install -silent`), and the installed program starts in the installer's prefix (7-Zip `7z i`, SumatraPDF must open its window on the desktop and still run after 20 s; without a running desktop that line is skipped) |
| 2 | the installed programs still start after the reboot; then only the test prefixes (`7z2606-*`, `sumatrapdf-3.6.1-*`) and the test cache are removed (the shared Windows base stays) |

Installer exit status 0, 3010 and 1641 count as success (the POSIX shell reports the last two as 194 and 105, and both forms
are accepted). An installer that ends with any other exit status fails its line even
when the program was installed; the program is still tried and checked after the reboot, and the report carries the end of the
Windows log. The SumatraPDF installer installs below `%LOCALAPPDATA%\SumatraPDF` when run without `-all-users`, so the check
accepts the program under the prefix's `drive_c/users/*/AppData/Local/SumatraPDF` folder.

A new report line says whether `/dev/ntsync` exists (information only). The Open Anything click question counts as passed without being
asked when `fz-open`'s own run log (`~/.local/state/fz-open/runs.jsonl`) already shows a Dolphin click.

Each install line also says where the program's Windows files come from: `shared Windows files: in the image`, `made on this computer`,
or `its own full copy` (see "Start-up" in [WINDOWS-PROGRAMS.md](WINDOWS-PROGRAMS.md)).

Run on the laptop on 2026-12-03 with a `0.3.0-dev.1` test image (r43, base made on the computer): stage 1 34 passed, 0 failed; stage 2
after a restart 23 passed, 0 failed; `/dev/ntsync` present; the Open Anything click was taken from the log. The first-ever 7-Zip ARM64
install took 183 s.

Second run the same day with r44 (base carried by the image): stage 1 34 passed, 0 failed; stage 2 after a restart 23 passed,
0 failed. 7-Zip ARM64 first-ever install 23 s, x64 install 4 s, installed programs start in under 1 s; first start after the
restart 21 s (ARM64) and 1 s (x64). One run each, from the test menu in record mode.

Release candidate r46 on 2026-12-04 (same menu, record mode, `--no-flatpak`): stage 1 34 passed, 0 failed, 5 skipped; stage 2
after a normal restart 23 passed, 0 failed, 1 skipped. 7-Zip ARM64 first-ever install 24 s, x64 install 4 s; first start after
the restart 40 s (ARM64) and 1 s (x64). One run each. The recorder and the screen-capture service stopped normally on both boots.

## What it cannot show

- Safe shutdown is proven by the second boot not asking for a file-system check and by the stick logs of the first boot ending cleanly; read both from `Logs/`.
- Suspend and Wi-Fi after resume (suspend is disabled in this image), USB-C display (only recorded if the owner has a screen to plug in), GPU acceleration, a real Windows program beyond the pinned test installers, signing in to Microsoft 365 (tried only by hand): what nobody has tried stays in the release notes as untested.
- Gate 6 (owner authorisation) and the signing and rights gates are not part of this tool.
- Which of these a 0.1 alpha would claim, call experimental or leave out is proposed in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md).

## Emulator coverage

`builder/public-image/qemu-cycle.py` runs the real install, power-off, boot, offline restore sequence of the same image in QEMU and drives
`fz-accept` through both stages (stage detection, report, restore checks). It proves the tool and the path, not the laptop.

With `FZ_WINDOWS_DIR` (and `FZ_PERSIST_MB=3072`) the cycle also puts the test installers on the stick and requires the Windows lines
(ARM64 only: emulating the x64 program as well takes very long), including that the install used the base carried by the image. If
the folder also holds the SumatraPDF installer, its install and survival lines are required too. On 2026-12-03 one such run of a `0.3.0-dev.1` test image saw the
7-Zip installer end with exit status 137 (killed) on its first-ever start, although its files were installed; two later first-ever
starts in the emulator ended with 0. The cause is not known.

## First native run (dev.14, 2026-11-30) and what it taught
The first laptop run (boot c5c671c4) passed every real-hardware check it could make (desktop, Wi-Fi without a drop, touchpad, brightness,
sound with Front Left from the left speaker, battery, temperature, ADSP, Wine, web-app launchers, a Flatpak in 39 s) and failed five
checks that were faults of the test or of small image details, all fixed in dev.15: run as root it could not see the desktop user's home
or run `fz-open`; the download URL had a wrong certificate; the battery driver has no `capacity` file; a FAT dirty flag set by Windows
was reported as a bad Linux shutdown (the check now reads the shutdown helper's record: remount read-only ok); `iio-sensor-proxy` failed.
The reboot-restore (stage 2) was not run in that boot, so persistence across a reboot is still unproven on the laptop.

## Second native run (dev.15, 2026-12-01): the tool repeated stage 1
Both boots of entry `r34 RECORD` ran stage 1 and stage 2 never started: the state file left by dev.14 (written as root) could not be read by the desktop user, so the tool saw no earlier stage. The state is now also kept in `~/.fz-accept-state.json` and read through `sudo` as a fallback (dev.16). To run stage 2 on an older image: `sudo chmod 644 /run/fz-persist/accept/state.json` and then `fz-accept --stage2`. At that time the default asked only the sound question; since 2026-12-02 a default run asks no questions (see below), and `--full` asks the five questions in the table above. The first boot of the pair failed only the voice test (left and right swapped), the second passed it, with an identical amplifier order recorded in both reports.

## Alpha run (0.1.0-alpha.1, 2026-12-02)
Stage 1 ran with `--full`: 29 checks passed and one failed, the external-display question (HDMI shows no picture). External displays are
outside the declared scope, yet the tool counted the answer as a failure and printed the verdict FAIL. Stage 2 passed (18 checks).

From `0.1.0-alpha.2` the external-display question never fails a run: it is not asked when the kernel command line switches the display
driver off (`module_blacklist=dispcc_x1e80100`, as in every entry of the release menu), and an "n" answer is otherwise recorded as
information.

For the open left/right swap, the report also records each speaker amplifier's SoundWire status and device number and the number of
bus clashes logged, once with the device checks and again after the audio checks. One swapped boot logged a bus clash that the
good boots did not; one sample does not show a cause.

## 0.2 addition (2026-12-02): the test AppImage and the Open Anything click

Stage 1 now copies `/usr/bin/true` to a temporary `fz-accept-test.AppImage`, installs it with `fz-app appimage` as the normal user, and
checks that the copy under `~/Applications` is executable and that its menu entry under `~/.local/share/applications` exists; the two
paths are stored in the state file. Stage 2 checks that both files survived the reboot and that the copy still exits 0, then removes
exactly those two files. If stage 1 did not install it, the check is skipped with that reason. Stage 1 also checks that
`/usr/share/kio/servicemenus/fz-open-anything.desktop` and `/usr/share/applications/fz-open-anything.desktop` exist and that the
command in their `Exec=` lines (`/usr/local/bin/fz-open --gui %F`) exists, and it asks the owner to use the Dolphin right-click entry
and say whether a window appeared; that question was asked without `--full` next to the sound question, and since 2026-12-02 it is asked only with `--full` (see below). The Exec starts the file's
normal viewer (for example Kate for text, Ark for a ZIP). For a kind `fz-open` only explains or refuses it shows a `kdialog` box
when that is installed and a desktop notification otherwise (the current image has no `kdialog`), so a click should always produce
something visible. The tool cannot automate that click, and only the owner's answer proves the menu is wired in Dolphin.

## No sound test, and no questions by default (2026-12-02, after the 0.2.0-alpha.1 laptop run)
The owner asked for the sound test to be removed. `fz-accept` no longer plays the spoken "Front Left / Front Right" test or asks about
it, so `human-sound` and the "amplifiers right after the voice test" line no longer appear in reports; speakers are tried with the
speaker test in System Settings. The passive sound-card and amplifier-order lines stay. The Open Anything click was confirmed on the
laptop, so it is now asked only with `--full`, and a default run asks nothing. The `0.2.0-alpha.1` image that was tested still has the
old questions; the change is in images built after it. On that laptop run `speaker-test` from a terminal was silent while the System
Settings test worked; the cause was not investigated.
