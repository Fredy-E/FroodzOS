<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
# Android preflight for 0.5

Run these two commands on the laptop, in the keep-files ("with sound") entry:

```
sudo modprobe configs
sudo fz-waydroid selftest --report /var/log/fz-waydroid-selftest.txt
```

`sudo modprobe configs` is only there to expose the kernel's build options as
`/proc/config.gz` (FroodzOS builds `CONFIG_IKCONFIG=m`, so the file is absent
until the module is loaded); it changes no setting. The selftest itself never
loads it.

Apart from the report file, the selftest changes nothing: it does not download an
image, run `waydroid init`, start a session or change a setting. It refuses a
report path that is a symlink, is not a regular file, or is non-empty and does not
start with `fz-waydroid selftest:`. An absent, empty or earlier report file is
rewritten, so the command can be re-run with the same path. The new report is
written beside it and renamed over it, so an interrupted run leaves the old file.

Exit codes: `0` ready (with or without warnings), `1` a blocker, `2` usage or an
unsafe report path. Each line starts with `fz-waydroid selftest:` and the last line
is `RESULT: READY`, `RESULT: READY (n warning(s))` or
`RESULT: BLOCKED (n blocker(s))`.

Warnings do not fail the test: images present but incomplete, images on the
keep-files partition that are not bound over `/var/lib/waydroid`, kernel options not
verified (no readable config; run `sudo modprobe configs` and re-run), less than
4 GB free when the images are already initialised, and no Wayland socket.

Checks: page size 4096; binder in `/proc/filesystems` or a non-empty `binder_linux.ko` file;
PSI at `/proc/pressure/memory`; cgroup v2 with the `memory pids cpuset` controllers
(the kernel-config check covers `CONFIG_CGROUP_FREEZER`); the
tools `waydroid`, `lxc-start`, `dnsmasq`, `nft`, `python3`; the required kernel
config options when a config file is readable and non-empty; the keep-files
partition at `/run/fz-persist`, with free space measured on `/var/lib/waydroid`
when that is a mount point and otherwise on `/run/fz-persist` (that filesystem
must be writable, and 4 GB is required before init); and whether `system.img` and
`vendor.img` already exist under `/var/lib/waydroid/images`.

`arch=` is read from `/var/lib/waydroid/waydroid.cfg` only when that file exists;
otherwise it is predicted by trying the `PER_LINUX32` personality. This prediction
is not the same as Waydroid's own probe, and any failure of the probe is reported
as `arm64_only`. The expected value is **`arm64_only`**; the normal `arm64` image is
larger. If the output says `arch=arm64` or `STOP`, do not run `fz-waydroid init`:
ask the owner before any larger download.

Android app data lives in `~/.local/share/waydroid/data` (persistent home), while
the images live in `/var/lib/waydroid` (the `FROODZ_PERSIST` partition). The test
does not prove Android boots, an app installs or launches, network works, or data
survives a reboot; those need the laptop.

## Start only after init

The container service, the Waydroid desktop entry and `fz-waydroid lifecycle` start nothing until
`system.img` and `vendor.img` exist under `/var/lib/waydroid/images`. Before that the systemd unit
is skipped, and the desktop entry, `report` and `lifecycle` print
`run 'sudo fz-waydroid init' first` and exit 1 without starting a container or a session.
`fz-waydroid init` is the one command that works before the images: it runs `waydroid init` first
and starts the container only after that succeeds.

## App lifecycle check (0.5 Android row)

The Android row needs F-Droid and one FOSS app to install, launch and keep data
across a restart. `fz-waydroid lifecycle` runs that check in two phases around
the reboot:

```
sudo fz-waydroid lifecycle --before --apks DIR [--report FILE]
# restart the laptop, then:
sudo fz-waydroid lifecycle --after --apks DIR [--report FILE]
```

`DIR` holds the APK files and a small table, `DIR/apps.tsv`, with one app per
line: `package`, APK file name and an optional pinned sha256. Blank lines and
lines starting with `#` are ignored. The file name must be a plain name in
`DIR`. A table line can instead be given with `--app PKG=FILE[=SHA256]`, repeated
for several apps; `--app` replaces the table file.

```
org.fdroid.fdroid      F-Droid.apk
org.example.foss       example-1.2.3.apk  <64 hex digits>
```

Nothing is downloaded. The command only reads the APKs that are already in
`DIR`. A missing APK is reported as `[info: skipped]`; a pinned hash that does
not match is a hard failure. Google apps (`com.google.*` and
`com.android.vending`) are refused, because this row makes no Google Play/GApps
claim.

`--before` requires initialised Waydroid images (`system.img` and `vendor.img`).
It prints a clear blocker and changes nothing when they are absent. The desktop
user must be able to read the APKs (keep `DIR` under that user's home), because
the install runs as that user. Otherwise it starts `waydroid-container` and the
desktop user's session if needed, on the display socket the desktop really uses
(not always `wayland-0`), waits until Android reports `sys.boot_completed=1`,
installs each APK with `waydroid app install`, verifies the package with `pm list
packages`, launches it with `monkey` and the `LAUNCHER` category, checks that the
app's own process runs, and writes a
marker file named `.fz-lifecycle-<token>` in `/data/data/<package>` when that
directory exists. If the marker is not feasible, it records the install time and
token in a state file instead, and says that the app data is not proven.

It then checks, from inside Android, that `f-droid.org` resolves and answers
`ping` (DNS) and that `https://f-droid.org/` can be fetched with `curl` (which the
LineageOS image has), `wget`, `toybox wget` or `busybox wget` (HTTPS). If none is present, HTTPS is
reported as not verified and the result is `INCOMPLETE`, never a pass. The ABI
must be `arm64-v8a` with no `armeabi`, `x86` or `mips` entry in
`ro.product.cpu.abilist`/`ro.product.cpu.abi`.

Every command inside Android runs through `waydroid shell -- /system/bin/sh -c …` and
prints its own exit status, because `waydroid shell` always exits 0 and takes options
such as `-c` for itself when `--` is missing.

First laptop run (2026-12-23, 0.4 candidate c5): **FAIL before anything was installed.**
The desktop's socket was `wayland-1`, the test gave Waydroid no name, and Waydroid gave up
on `wayland-0`. The wait for the boot, the `--` and exit-status handling and `curl` were
missing too and are fixed with it.

Second laptop run (2026-12-26, 0.4 candidate c6): **FAIL, Android stopped within a second of starting.**
The session started on `wayland-1`, so the first fault is gone. The kernel log shows Android's own services
aborting on `Binder ioctl to obtain version failed: Inappropriate ioctl for device`, then
`Got shutdown_command 'reboot,vold-failed'`; the check waited 240 s for an Android that was no longer there.

Third laptop run (2026-12-27, 0.4 candidate c7): **Android started in both boots; FAIL because the check could not open the apps.**
Android finished booting after 31 s and, after a restart, 34 s, reported `arm64-v8a` only, resolved `f-droid.org` and
fetched `https://f-droid.org/`. F-Droid and Fossify Notes were installed, but `monkey` refused to run (exit 251,
`SYS_KEYS has no physical keys`), because the container has no physical system keys. The check now passes
`--pct-syskeys 0`. Because boot 1 stopped there, app data across a restart was not proven by that run.

Fourth laptop run (2026-12-27, 0.4 candidate c8): **PASS.** Android finished booting after 29 s and, after a restart,
34 s. F-Droid and Fossify Notes were installed and opened in boot 1; after the restart both were still installed,
opened again, and the marker files in their data folders were still there. DNS, HTTPS and `arm64-v8a` passed in both
boots. This is evidence for c8; a 0.5 candidate must repeat it.

## Binder device names

`fz-waydroid init` loads the kernel module `binder_linux` plainly. It then offers `binder`, `hwbinder` and
`vndbinder`, and Waydroid saves those names in `waydroid.cfg`. When Waydroid later loads the module itself, it
asks for `anbox-binder`, `anbox-hwbinder` and `anbox-vndbinder`. The saved names are then missing, LXC puts empty
files in their place, and Android aborts. So Android worked only in a boot in which `fz-waydroid check` or `init`
had run first. This also stopped Android on c5 on 2026-12-18 (same lines in its kernel log).

`waydroid-container.service` now loads the module before Waydroid does. Waydroid's own driver code was run in the
emulator on the shipped kernel and c6 root: without that step all three saved names were missing, with it all three
were devices. On the laptop, candidate c7 with this fix started Android in both boots (2026-12-27).

`fz-waydroid lifecycle` also checks those devices first, reports an Android that stops by itself at once with the
kernel's reason, and stops the session after a failed start.

The state file is `/var/lib/waydroid/fz-lifecycle.state` (override with
`--state FILE` or `FZ_WAYDROID_STATE`). It survives a restart only when
`/var/lib/waydroid` is the `FROODZ_PERSIST` bind mount; without that it is a
warning and the `--after` check cannot pass after a real reboot.

`--after` reads that state, starts the session if needed, repeats the ABI and
DNS/HTTPS checks, and for every app checks that it is still installed, that its
marker (or the state record) survived, and that it still launches. A state-only
app is reported as `state-only, app data not proven`; a missing marker after a
marker was written is a failure. The last line is one verdict:
`RESULT: PREPARED`, `RESULT: PASS`, `RESULT: FAIL` or `RESULT: INCOMPLETE`.
Exit codes are `0` for `PREPARED`/`PASS`, `1` for
`FAIL`/`INCOMPLETE`, and `2` for usage or an unsafe report/state path. `--report`
uses the same report-file rules as the selftest (refuses a symlink, a
non-regular file or another tool's non-empty report; writes beside and renames
over it).

Limits: this command does not prove that Android boots or that an app renders,
and it makes no video, camera, media, sensor, 3D or Google Play claim. Only the
apps in the table are checked; an app that is not listed is not claimed. The
whole command is unit-tested with a fake `waydroid`; on the laptop it has run twice
and failed both times (above).
`selftest`, `init` and `report` are unchanged.
