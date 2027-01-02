# Changelog

All notable changes to FroodzOS. The product versions follow the owner-selected codename roadmap
(see [docs/releases/](docs/releases/README.md)); component, fixture, board and build identifiers are separate
namespaces and never mean a product release. Dates are record dates, not release promises.

## [Unreleased]

Status: **`v0.4.0-alpha.1` Viper, the fourth alpha, released 2026-12-27 as a GitHub pre-release, for one laptop and a declared scope. Earlier pre-releases (`v0.3.0-alpha.1`, `v0.2.0-alpha.*`, `v0.1.0-alpha.1`, `v0.1.0-dev*-maverick`) stay published.**

### After 0.4.0-alpha.1
- Laptop test: on a stick left read-only (its log marker file missing), the return guard powered the laptop off instead of restarting into
  Windows. It now makes the stick writable first. Found by a new emulator check.
- Laptop test: a start made by the test tool always comes back to Windows (`fz-return`): it restarts when no test has run for 5 minutes or the
  start lasts 3 hours, restarts after a crash, forces a hung shutdown after 5 minutes and switches on the hardware watchdog. A new check,
  `-ProveWatchdog`, shows whether the watchdog really restarts this laptop. Not run on the laptop yet.
- Laptop test: a test requested from Windows could be refused at startup, because another test service held the lock for a moment; the laptop then
  sat on the console. It now waits for the lock, and if it still cannot start, it goes back to Windows (or powers off) as requested.
- 0.6: a laptop test requested from Windows also works when copy B of the system runs: request, results and the next-start setting stay on
  copy A, which is opened only for the moment it is needed; all tools that change the stick wait for each other. Not run on the laptop yet.
- 0.6: `fz-update-cycle`, a hands-off laptop test of two signed updates and one undone update (test images only); `FZ_UPDATE_PUB` puts an update
  key into a two-copy image; the commands of `fz-update` that change the stick wait for each other. Not run on the laptop yet.
- 0.5: the Android check waits until an app that was already installed is really replaced, tries a lost start once more and shows Android's reason.
- 0.5: PDF Arranger and Xournal++ in the image; Okular stays the program that opens PDFs.
- 0.8: `fz-05-load --fan-compare` runs the same load with the firmware's and with our fan control (`docs/FAN.md` has the result).
- Cooler and faster under load on the 83N3: the firmware left the fan at 0 RPM, so FroodzOS now controls it from the start (`docs/FAN.md`);
  the processor slows down from 83 C instead of 90 C. On the laptop 45 minutes of full load reached 83.6 C at most (before: 90.7 C).
- 0.9: optional repeatable build (`FZ_EPOCH`): two whole builds on one computer gave the same USB image byte for byte
  (`docs/releases/CONTENTS-AND-REBUILD.md`).
- 0.8: `fz-update` keeps a small history on slot A; `tools/endurance-report.py` counts updates and undone updates from it.
- 0.9: every candidate build writes a contents list and a build record beside its record (`build-candidate.sh`, stage `contents`).
- 0.8: `tools/endurance-report.py` counts clean starts of one image and load runs from stored laptop logs (`docs/releases/ENDURANCE-0.8.md`).
- 0.9: `fz-private`, an encrypted folder for private files on the stick, opened from the desktop (`docs/PRIVATE-FILES-0.9.md`). Not proven on the laptop.
- 0.7: `fz-install`, first part (`docs/INSTALLER-0.7.md`): installs FroodzOS on another external USB disk with two system copies. Internal disks
  and the stick it runs from are refused. Not proven on a real disk; nothing starts it by itself.
- Device reach R2: `fz-device-report`, a read-only report for owners of other ARM64 computers (`docs/DEVICE-REPORTS.md`). It leaves out
  serial numbers, addresses and names, and it is not a promise of support.
- 0.6: the start menu recognises a virtual machine and leaves out the four laptop options there. In every other case, also when the machine is
  not recognised, the options stay as they were.
- 0.9: `tools/make-sbom.py` (list of all contents), `tools/make-build-record.py` and `tools/compare-roots.py`. Not part of the build yet.
- 0.6: `FZ_SLOTS=1` builds an image with room for the second system copy (off by default; the normal image does not change), and
  `tools/make-update.py` makes signed update folders. `fz-update` now checks the space first and replaces the unused copy; before, a second
  update would have run out of room. The real signing key is still an open choice of the owner.
- Speakers: on 2026-12-30 (d7, kernel 7.3.10) the desktop could not open them, because waking the amplifiers' bus after silence failed. The
  bus now stays awake once sound is set up. Not proven on the laptop yet; the failure is rare. The speaker test names this case instead of
  only running out of time.
- New `sudo fz-screen FILE.png` saves what the display shows by asking the display driver. `spectacle` saved nothing in the emulator (cause
  not known); the file-opening test then uses `fz-screen`.
- 0.6, first part, off by default: two system copies on the stick and signed updates. `fz-update` checks an Ed25519 signature and every
  file, writes only the copy that is not running, and the menu (`make-menu-release.py --slots`) tries it once; the old copy comes back
  unless the desktop ran for a minute. The image has no update key yet, so it refuses every update. See
  [docs/UPDATES-0.6.md](docs/UPDATES-0.6.md); in the emulator (seven starts,
  two real partitions) the changed update was refused, an unmarked copy was not tried twice and a broken one fell back. Not on the laptop.
- 0.6, stage R1 begun: `fz-device` recognises this laptop, a virtual machine or an unknown computer. The brightness and touchpad services
  now run only on the laptop; heat protection runs everywhere on purpose. See [docs/DEVICES-0.6.md](docs/DEVICES-0.6.md).
- Three new extra tests for `fz-stick-test.ps1 -Extra`, none run on the laptop yet. `firewall`: a temporary private network inside the
  laptop tries to connect in and must be refused and counted, while connections out and ping still work; the rules are never changed.
  `keepguard`: a small image file with the label `FROODZ_PERSIST` must be refused as "another disk" while the real partition is accepted
  (new read-only `fz-persist --check-device`). `openfiles`: new `fz-open-test` opens 12 small sample files, takes a picture of the screen
  and checks that the window really shows them. A request may now carry up to 12 extra tests.
- Fan, step H3 (nothing here has set the fan on the laptop yet): new extra test `fantest` runs the bounded 20-second fan test and checks
  that control went back to the firmware; new `fz-fan-helper` raises the fan speed in steps from 58 C, reports with `--status` and gives
  control back on stop, error, unreadable sensors or a stopped fan. Its service is not enabled. See [docs/FAN.md](docs/FAN.md).
- New extra test `speakers` (`fz-test-queue`, `fz-stick-test.ps1 -Extra speakers`): plays a short quiet tone on the left and then on the
  right speaker, records it with the laptop's own microphone and looks for each tone, so nobody has to listen. The recording stays in
  memory and is always deleted. It cannot tell whether left and right are swapped. Tested with fake tools; not yet run on the laptop.
- New `fz-test-queue` (`--list`, `--items a,b,c`, `--status`): one start of the test stick runs up to 8 small extra tests in a row
  (`fan`, `bluetooth`, `audio`), saves each result at once on the persistent partition and goes on when one fails, times out or was
  left running by an earlier boot. A request may carry the optional `extra` list (`fz-stick-test.ps1 -Extra`), which `fz-04-all`
  runs after the second half and adds one summary row per item. Proven on the laptop with test image d6 on 2026-12-30: fan 1,758 RPM
  at 35 C, Bluetooth scan, sound card.
- Bluetooth scan in `fz-powercheck`: it always reported 0 devices, because it did not recognise the lines `bluetoothctl` really prints.
- `fz-stick-test.ps1 -Restart -SignIn`: after the test Windows signs the last user in by itself and leaves the screen locked (Windows' own
  restart sign-on). Off unless asked for; no password is stored or removed by the tool. On the test laptop Windows refuses it: a laptop
  managed by an organisation needs Secure Boot for this, and Secure Boot is off for the stick.
- **Kernel 7.3.10 is now the default** for the normal, sound, keep-files, recovery and self-test entries, after four laptop starts without
  a failed check (test images d5 and d6). The previous kernel 7.3-rc3 stays in the menu as "previous kernel (use if the normal start
  fails)" with its own self-test, and the fallback touchpad entry keeps it. Every command line is listed in
  [docs/KERNEL-DEFAULT.md](docs/KERNEL-DEFAULT.md). `fz-stick-test.ps1 -PreviousKernel` tests the old one. The new menu itself has not
  run on the laptop yet.
- Second laptop run of kernel 7.3.10 (test image d4, two starts): **Wi-Fi works**, with a real download in each start; sound card, battery,
  touchpad, camera, 43 heat sensors and the read-only internal disk pass again. **Bluetooth was still missing**: the card appeared a moment
  before the serial port it needs, and the kernel looks for that port only once. The port's driver is now loaded first
  (`modprobe.d/90-froodzos-bluetooth.conf`). Proven on the laptop with test image d5 on 2026-12-30: two starts, the
  controller was present in both, 54 and 33 checks passed, none failed.
- Owner direction: first a universal release for ARM64 devices (now the aim of 1.0), then Apple and other ARM64 devices, then x64 and x86; and
  own systems that are measurably better than what exists. The roadmap has the stages ("Device reach"). A plan only.
- First laptop run of the newer kernel 7.3.10 (test image d3, two starts, no failed check): desktop, sound card, battery, touchpad, camera,
  43 heat sensors and the read-only internal disk work. **Wi-Fi and Bluetooth were missing**: this kernel describes their card as an M.2 slot
  and the driver for such slots was not built. It is now (`CONFIG_POWER_SEQUENCING_PCIE_M2`); not yet proven on the laptop.
- The acceptance test reported that run as passed because a missing Wi-Fi device was only a skip. On the laptop a missing Wi-Fi or Bluetooth
  device is now a failure.
- `fz-stick-test.ps1`: a new image changes the partition id, and the firmware entry of the last image then pointed at nothing. The tool now
  points it at the stick again, and takes everything back when Windows refuses the one-time start.
- New `fz-fan` (`docs/FAN.md`): reads the fan speed, and runs one short fan test that ends by itself and always gives the fan back to the
  laptop's own control. Only three exact messages can be sent. No permanent fan curve. Tested against a simulated controller only.
- New `fz-wine-probe` (`docs/WINE-PROBE.md`): installs and starts a fixed list of 15 free Windows programs from a folder, one after the other,
  and writes a table that can be compared with an earlier one. It downloads nothing. Not yet run on the laptop.
- The own administrator password is parked until 0.9 (owner decision): on the laptop the question ran for its 90 seconds but could not be
  seen. Nothing asks at start any more and administrator rights work as in 0.4 (user `live`, no password for `sudo`). The code stays and is
  built in only with `FZ_OWN_PASSWORD=1`; the entries about it below describe that build.
- First two starts of a 0.5 test image (d2) on the laptop: desktop, saved Wi-Fi, "keep files" from the stick, firewall and sound setup came
  up; one start ran for eight and a half hours. The left-over state of an earlier hands-off test had suppressed the question in the first
  start; now only a test that really waits for its second half does.
- The password question now has the screen to itself: start-up messages scrolled over it. They are held back while it waits and still go to the
  journal; a slow answer is no longer cut off after two minutes. Seen in the emulator only.
- Emulator tests: a start with a screen and a keyboard that types at the password question and takes pictures (`qemu-desktop.py`); the check
  for a root shell without a login now looks at what runs on the text consoles (the old one could not fail).
- Newer kernel 7.3.10 (step H1) as two separate test entries; the proven 7.3-rc3 kernel stays the default. It carries upstream's current
  device tree and our heat protection. Built and tested on the computer only; not yet started on the laptop.
- Roadmap reviewed after a research round: newer kernel first, then speakers, fan, sleep and graphics as separate tested steps; finish lines and
  stop rules for 0.5 to 1.0; breakthrough candidates after 1.0. A plan only; nothing in it is delivered.
- Owner decision: the user's own password, a firewall and "keep files" accepting only the enrolled partition move from 0.9 to before the first
  beta. Not built yet.
- Before the desktop starts FroodzOS now asks you to choose your own password; administrator actions need it, and without one they are
  off for that session. The shared password and password-free `sudo` are gone from the image (`docs/PASSWORD.md`).
- Firewall: other devices on the network can no longer open connections to the laptop, except ping, printer discovery and what Wi-Fi and
  Android need; everything outgoing works as before (`docs/FIREWALL.md`). Tested between virtual networks; loads on the laptop.
- "Keep files" uses only a `FROODZ_PERSIST` partition on the same disk the system started from; the same label on any other drive is ignored.
  The partition is still not encrypted. The stick's own partition is accepted on the laptop; a second drive was only unit-tested.
- Tests: the progress bar test read the terminal only once and could fail on a busy machine; it now reads until the end has arrived.
- The hands-off laptop test shows a moving progress bar, in a window on the desktop and on the bottom line of the text screens (#95). Not yet
  seen on the laptop's own screens.
- 0.6: the emulator test of a chosen menu entry also understands the menu with two system copies.

### Released (2026-12-27, 0.4.0-alpha.1 Viper — safety and self-test)
Build `viper-public-alpha-20261227.2` (candidate c8), tagged source bd53171. The 764 packages of 0.3 plus `bluez`, `bluez-utils` and `usbutils`; rebuilt kernel. Laptop (one hands-off run, from the image's own menu): 54 checks passed before and 33 after the restart, none failed; 45-minute load at most 90.7 C; Android app check and recovery console passed. Released by owner decision without policy gate 1 and with two Helium rights points open.
- Heat protection (`fz-thermal-guard`): slows the processor step by step from 90 C, asks for a clean power-off at 105 C. The kernel waits 10 s
  between its own emergency shutdown request and a forced power-off. Neither power-off was exercised.
- The internal disk is set read-only before udev starts.
- Bluetooth service, touchpad tap and natural scrolling by default, saved brightness, two more microphone routes in the device tree.
- `fz-powercheck`, `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery`, `fz-05-load` and `fz-04-all`: read-only device checks, a bounded load and the
  whole test without anyone at the keyboard, started once from Windows without changing the boot order (`tools/fz-stick-test.ps1`).
- Boot menu: self-test, Windows (internal disk) and a one-time next entry.
- Android: starts reliably after a restart (binder device names), stays off until it is set up, and `fz-waydroid lifecycle` checks that apps
  open and keep their data.
- Windows programs: menu entries from an installed program's own shortcuts; `fz-accept` also tests SumatraPDF ARM64.
- First-run help window with the data-loss warnings.
- The record of all eight candidates is `docs/releases/CANDIDATES-0.4.md`.

### Released (2026-12-04, 0.3.0-alpha.1 Hellcat — Windows programs)
Build `hellcat-public-alpha-20261203.2`, root r46, tagged source 7fa664c. Same 764 packages and boot images as 0.2.0-alpha.2. Laptop (owner, test menu): `fz-accept` stage 1 34 passed, 0 failed; stage 2 23 passed, 0 failed; signing in to Word for the web worked. Released by owner decision without policy gate 1 and with two Helium rights points open; the release image's own menu was not booted on the laptop.
- Programs start much faster: in the sandbox, one shared base per Wine build holds the Windows files and each program's
  prefix keeps only its own changes. Measured in the builder (not on the laptop): a further new program 2.3 s and about
  10 MB, before about 23 s and 943 MB; starting a set-up program 0.6 to 0.9 s, before 4.3 s.
- New Windows files are flushed to disk before they count as ready.
- A program installed into a prefix now runs in that prefix and keeps what its installer wrote to the registry.
- A program with a shared base can run once at a time; a second start is refused with a message.
- The sandbox passes `/dev/ntsync` to Wine (speed effect not measured).
- `fz-accept` now installs and runs pinned Windows test programs, checks them again after the restart and removes them,
  and passes the Open Anything check from its run log. After a bad installer exit status it still tries the program and
  puts the end of the Windows log into the report. The emulator cycle can run these checks (`FZ_WINDOWS_DIR`).
- Documents: measured Windows-program speed and what "without Wine" can and cannot mean (`docs/releases/WINDOWS-PROGRAMS.md`).
- Laptop run of a `0.3.0-dev.1` test image (r43, 2026-12-03): both acceptance stages passed (34 and 23, no failure), but the
  first Windows program ever took 183 s while the shared Windows files were made on the stick.
- The image now **carries the shared Windows base** (`/opt/wine-base`), generated at image build by the image's own
  launcher (`make-wine-base.sh`), so it is no longer written to the stick on first use. Each prefix gets its own Windows
  `MachineGuid`. Laptop run of that test image (r44, 2026-12-03): both stages passed (34 and 23, no failure) and the first
  Windows program took 23 s instead of 183 s.
- The USB log service gets 45 s to stop (it had 3 s and failed once while a large write was still being flushed).
- The screen recorder (record mode only) starts no new capture once it has been told to stop. On the r44 laptop run it was
  still killed at its stop timeout: it was writing a backlog of journal records to the stick. It now leaves the backlog when
  told to stop and no longer stores one very frequent debug message. This second change is not yet tried on the laptop.
- Fixed after a code review of the changes since alpha.2 (neither fault was seen on the laptop): the launcher's small
  state files are now replaced in one step, so a power cut cannot leave a program's setup marker empty (the program would
  then start without the shared Windows files); and two new programs starting at the same moment no longer share a
  temporary registry file. The image build no longer rejects a builder that has the same host name as the image.
- `build-wine.sh`: Hangover's top-level `LICENSE` is copied as `HANGOVER-LICENSE` instead of colliding with Wine's
  `LICENSE`; the r46 image predates this, so the next Wine build carries it.
- Laptop run of the release candidate r46 (2026-12-04): both stages passed (34 and 23, no failure); the screen recorder stopped
  normally on both boots (no backlog was waiting); the owner reports that signing in to Word for the web worked and survived the
  restart.

### Documents (after 0.2.0-alpha.2)
- Security timing decided by the owner: basic security at 0.9 to 1.0, advanced security at 1.5 and later (`docs/releases/ROADMAP.md`).
- Warning added: **"keep files" (`fz_persist=1`) trusts any attached partition labelled `FROODZ_PERSIST`**; every image with
  persistence so far behaves this way. See `docs/PERSISTENT-APPS.md`.

### Released (2026-12-03, 0.2.0-alpha.2 — security update of the second alpha)
Build `chaffee-public-alpha-20261203.1`, root r41, tagged source bb23f68. Same 764 packages and boot images as 0.2.0-alpha.1. Laptop check (owner, test menu) of the Windows launcher only: two test programs, sandbox probe, 7-Zip ARM64 install and window, all passed; the full acceptance test was not repeated. Released by owner decision without policy gate 1 and with two Helium rights points open.
- `fz-accept`: the spoken sound test is removed and the Open Anything question moved behind `--full`, so a default run asks nothing.
- `fz-wine-run` security fixes (**images up to 0.2.0-alpha.1 are affected: run only Windows programs you trust there**): the sandbox now also hides `/run`, `/mnt` and `/media`, so a program can no longer read the persistent home or reach the desktop's D-Bus session bus; the log folder is no longer bound (a link planted there made the launcher write outside the sandbox); a program lying directly in the home folder is bound as the file alone instead of exposing the whole home.
- `fz-wine-run` installs: the prefix is created inside the same sandbox (marker `<prefix>.ready`) and every Wine run waits for `wineserver -w`, so installers use `Program Files` and registry changes are kept.

### Released (2026-12-02, 0.2.0-alpha.1 — FroodzOS 0.2 Chaffee, ARM64 Alpha)
Second alpha (build `chaffee-public-alpha-20261202.1`, root r40, tagged source 61b5c5d). Declared scope and limits: `docs/releases/SUPPORT-MATRIX-0.2.md`. The changes planned as 0.1.0-alpha.2 are part of it; no 0.1.0-alpha.2 was released. Same 764 packages and boot images as 0.1.0-alpha.1. Laptop test (owner, three boots from the test menu): stage 1 29 passed, 1 failed (Open Anything question answered without using Dolphin), stage 2 21 passed, 0 failed, third boot Open Anything works. Released by owner decision without policy gate 1 and with two Helium rights points open.
- The image names itself from the product version: `os-release` is rewritten through `release_identity.py` with the codename of `release/codenames.json` (the released 0.1.0-alpha.1 image still called itself `0.1.0-dev`), and the build manifest and menu tools take the codename the same way.
- `fz-accept`: installs a test AppImage with `fz-app appimage` in the first boot and checks after the reboot that it is still there, still runs and has its menu entry, then removes it; checks that the "Open Anything" entries exist and asks whether clicking it showed something.
- `fz-open`: without `kdialog` (the image has none) a refused or explained file now shows a desktop notification; before, a click showed nothing.
- `qemu-cycle.py` also checks that the test AppImage is installed in the first emulator boot and survives, runs and is removed in the second.
- `fz-accept`: the external-display question is skipped when the display driver is switched off, and an "n" answer is recorded as information instead of a failure. The report also records both speaker amplifiers' status, device number and logged bus clashes (for the open left/right swap).
- Release menu from `make-menu-release.py`: adds "keep files, with sound (needs FROODZ_PERSIST)" and "recovery - text console, nothing saved"; shorter titles.
- `qemu-public.py`: `FZ_ENTRY` boots another menu entry, checks that this entry is the one that booted (boot image and options) and what its command line asks for (text console, persistence, failed units); `FZ_PERSIST_DISK=1` attaches the persistence disk without adding `fz_persist=1`.
- On a machine that is not the 83N3, entries with sound setup leave one failed unit (`fz-sound-setup.service`): the setup refuses to run there, on purpose.
- `qemu-public.py`: a missing or cut-off failed-unit listing no longer passes the entry check (the guest also prints how many units systemd counted), and `FZ_ENTRY` is refused together with `FZ_RECORDER`, which does not check the booted entry.

### Released (2026-12-02, 0.1.0-alpha.1 — FroodzOS 0.1 Maverick, ARM64 Alpha)
- First alpha (build `maverick-public-alpha-20261201.1`, root r37). Declared scope and limits: `docs/releases/SUPPORT-MATRIX-0.1.md`.
- Changes since dev.16: KDE Wallet is switched off (`/etc/xdg/kwalletrc`, `--password-store=basic` for Helium), so browser passwords are not protected by encryption; version strings. Same 764 packages; kernel and boot images unchanged.
- Laptop test (owner, 2026-12-02, two boots): stage 1 29 passed, 1 failed (HDMI shows no picture, outside the scope); stage 2 18 passed, 0 failed.
- `make-build-manifest.py` takes `--version`.
- Released by owner decision without policy gate 1 (the Hermes-track source review) and with two Helium rights points open.

### Released (2026-12-01, 0.1.0-dev.16)
- Pre-release `v0.1.0-dev.16-maverick` (build `maverick-public-dev-20261201.1`): **a smaller image** (root 1.25 GB instead of 1.70 GB) and the `fz-accept` fix found by the two native dev.15 boots (owner, 2026-12-01).
- Removed at the owner's request: Zen Browser and the duplicate Helium copy, LibreOffice, Elisa, Haruna, mpv, Git, the PDF thumbnailer; VLC (with its ffmpeg plug-in) is the media player. Pruned: 135 static libraries (161 MB), pkg-config files, rare-script Noto fonts, launchers of Qt developer, camera and hardware-topology tools and of phone-only settings pages, the Snap backend of Discover. Qt WebEngine stays (Discover needs it). Root squashed with 512 KiB blocks. `fz-open` tries VLC and KWrite first and opens documents in Microsoft 365 for the web when no program handles them.
- `fz-accept`: the stage-1 state is no longer lost. Both dev.15 boots ran stage 1 and never offered stage 2 because the state file left by dev.14 was root-only and unreadable for the desktop user; the state is now also kept in the home folder, read through `sudo` when needed and rewritten world-readable. By default only the sound question is asked (desktop, touchpad, brightness and external display with `--full`). Same two boots: left and right were swapped on the first and correct on the second with an identical amplifier order, so the cause is not that order. Regression tests added.
- Build: `build-root.sh` gains `FZ_SLIM=1` (removals and VLC on top of an existing root without a system upgrade); `prune-root.sh` steps 7 to 9; the QEMU markers check the removals and the VLC codec plug-in. Root r36 is derived from r34.

### Released (2026-11-30, 0.1.0-dev.15)
- Pre-release `v0.1.0-dev.15-maverick` (build `maverick-public-dev-20261130.1`): **fixes from the first native dev.14 boot** (owner, 2026-11-30, boot c5c671c4: desktop, Wi-Fi, touchpad, brightness and sound fine, Front Left from the left speaker, Flatpak Calculator in 39 s instead of 35 minutes; the acceptance tool itself misreported five checks).
- `fz-accept`: hands over to the desktop user when started as root (`fz-open` refuses root and `~` was `/root`); no longer needs write access below the persistent mount (Flatpak log in `/tmp`, state and reports written through `sudo` with a world-readable umask); reads the battery from `energy_now/energy_full` (this driver has no `capacity` file); downloads from a mirror with a valid certificate (the old URL fails TLS); judges the previous shutdown by the shutdown helper's own record (a FAT dirty flag set by Windows stays dirty through clean Linux shutdowns); unit tests for each.
- `fz-app`: any run as root makes the record files and the `apps` directory world-readable again (records written by dev.13 under `umask 077` were unreadable for the normal user).
- `iio-sensor-proxy.service` is skipped instead of failing (its sensor registry needs `hexagonrpcd`, which is not shipped), so systemd reports `running` instead of `degraded`.
- Root r34 = r33 plus the changes above (overlay only); boot images unchanged. Not booted natively yet.

### Released (2026-11-29, 0.1.0-dev.14)
- Pre-release `v0.1.0-dev.14-maverick` (build `maverick-public-dev-20261129.4`): **acceptance tooling and fixes from the first native dev.13 boot** (boot ecff07f6: clean, persistence mounted, `pacman` install 21 s, Flatpak Calculator 35 min, record unreadable for the user).
- `fz-accept` (new): one command, run twice (before and after a reboot), runs the automatic laptop checks, installs through `fz-app`, asks five human questions, verifies the apps, a home marker and Wi-Fi after the reboot and writes a JSON and text report to the stick and the persistent partition. `docs/releases/ACCEPTANCE.md` maps it to the promotion gates. Menu entry "FroodzOS acceptance test".
- `fz-app`: Flatpak installs run with the per-object fsync off in the persistent repository plus one `sync` at the end (benchmark of the Kingston stick: 9 MB/s sequential, 42 synced 32 KB files per second); a notice before a Flatpak install; the record files are world-readable (`umask 022`, `chmod 644`); tests for both.
- `builder/public-image/qemu-cycle.py` (new): install - power off - boot without network - restore, in QEMU, driving `fz-accept` through both stages (passed in 442.7 s and 332.7 s).
- Root r33 = r30 plus the changes above (overlay only; `fz-app`, `fz-accept`, its menu entry); boot images unchanged. Not booted natively yet.

### Direction (2026-11-11)
- Main goal recorded: universal file and app compatibility, as native as feasible (`docs/releases/UNIVERSAL-COMPATIBILITY.md`). Not implemented yet.

### Released (2026-11-29, 0.1.0-dev.13)
- Pre-release `v0.1.0-dev.13-maverick` (build `maverick-public-dev-20261129.3`): **first slice of 0.2 "Chaffee" (persistent live workspace, Open Anything).** `fz-open` (new; also in the file manager as "Open with Open Anything") looks at what a file really is (magic bytes, extension, `file`, MIME) and hands it to the right program: Windows and Android programs to `fz-wine-run` (with confirmation), disk images to `fz-mount-image`, Flatpak bundles to Flatpak, archives to Ark (with bsdtar/7z/unar fallbacks), office documents to LibreOffice, PDFs to Okular, images, media and text to their viewers; it never executes a file (AppImage, deb and rpm only get a hint). `--explain`, `--dry-run`, `--json` and a run log (`docs/FZ-OPEN.md`). `fz-app` (new) installs Arch packages and Flatpak apps and records them on the persistent partition; `fz-app-restore.service` puts them back at the next boot (offline from the cached packages first), and `fz-persist` now also keeps `/var/lib/flatpak`, the pacman package cache and the Nix store on the partition (`docs/PERSISTENT-APPS.md`); the accepted home, Wi-Fi and Waydroid binds are unchanged. Added packages (Arch Linux ARM): `flatpak`, `flatpak-kcm`, `discover` and their dependencies, `7zip` (already present). Root built with the new add-only mode (`FZ_ADD_ONLY`: no full system upgrade, graphics stack unchanged). QEMU harness flag `FZ_CHAFFEE=1` (persistence disk, `fz-open`, `fz-app`, Flatpak and mount checks). Status per criterion: `docs/releases/CHAFFEE-0.2-CHECKLIST.md`. Not booted on the laptop.

### Released (2026-11-29, 0.1.0-dev.12)
- Pre-release `v0.1.0-dev.12-maverick` (build `maverick-public-dev-20261129.2`): **Windows programs and Microsoft 365, experimental, plus two record fixes found in the first dev.11 laptop logs** (the record-kernel unit can no longer fail on a locked `printk_devkmsg`; the UI-capture service treats SIGTERM as success and drops Qt frame debug noise). Emulator-tested only; this exact image has not been booted on the laptop.
- **Windows programs and Microsoft 365 (experimental).** Research with six workers (Wine, FEX/Box64/Hangover, package availability, launcher design, Windows-on-KVM, Microsoft 365 routes) is summarised in `docs/releases/WINDOWS-PROGRAMS.md`. In the image: Hangover 11.16, that is Wine 11.16 built from source (`/opt/wine`, ARM64 Windows programs run natively; verified in the builder and in QEMU), `fz-wine-run` (hybrid router: reads the program's CPU type and picks Wine, Wine plus FEX, the Microsoft web apps or Waydroid; one sandboxed prefix per program; refuses root and unconfirmed downloads; log and `runs.jsonl`), `fz-webapp` plus seven menu entries that open Microsoft 365 for the web (Word, Excel, PowerPoint, OneNote, Outlook, Teams, OneDrive) in their own window. No Microsoft software is included. x86 and x64 programs run through the FEX-Emu DLLs of a Hangover 11.16 build (Wine 11.16 plus FEX 2608; verified with ARM64, x64 and x86 test programs in the builder); `fz-addon` installs optional extras on request (COSMIC desktop session, a Debian arm64 container, Nix, distrobox). KVM is not available at EL1 (the laptop starts Linux under Gunyah).

### Released (2026-11-28, 0.1.0-dev.11)
- Pre-release `v0.1.0-dev.11-maverick` (build `maverick-public-dev-20261128.1`): **record mode tuned after the first laptop test of smart log v3.** The owner booted the dev.10 record entry on the laptop: desktop, Wi-Fi, sound and touchpad worked, and the recorder wrote everything to the stick (kernel, journal, systemd, udev, network, power, terminal with the command line and a masked password, UI, 23 screenshots, Waydroid), but boot and shutdown were slow and the screen was flooded, because the test entry also asked for PID 1 and udev debug output forwarded to the console. Now: **two record levels.** `fz_record=full` is *balanced* (kernel console level 4, journald not forwarded to kmsg, no PID 1 or udev debug; terminals, UI, screenshots, Android log and the full kernel ring and journal are still recorded); `fz_record=full fz_excess=1` is the *excess* level of dev.10 (console level 8, journald forwarded to kmsg, to be combined with the debug words of `docs/smartlog/KERNEL-CMDLINE.md`). Fixes found in the first laptop logs: the event engine no longer treats `dynamic_debug:` as `BUG:` or a D-Bus line naming `systemd-coredump.socket` as a coredump (four false "oops" events and one false coredump); the snapshot lists failed units by name again (a `*` bullet in a non-UTF-8 locale had replaced the names, so two failed units were reported as `*, *`: the keyring refresh timer service and the Plasma splash service, both harmless); the recorder service start timeout is 120 s and the watchdog 60 s (it timed out at 20 s under the debug flood and was restarted twice). Package set unchanged (overlay-only revision, `FZ_SKIP_PACMAN=1`). Emulator-tested; the boot of this exact image is not yet tested on the laptop.
### Released (2026-11-26, 0.1.0-dev.10)
- Pre-release `v0.1.0-dev.10-maverick` (build `maverick-public-dev-20261125.3`): **smart log v3**, a rewrite of the on-device flight recorder (`fz-smartlog`, Python supervisor with one thread per source: kernel ring buffer, journal, systemd, udev, network, power, heartbeat, event engine). Streams are whole-line JSONL segments flushed about once a second; the destination is chosen per boot (the test stick when it carries the `KESTREL-LOG-TARGET` marker and has more than 2 GB free, else a persistent partition, else RAM) with size budgets, tiers and snapshots in a separate process; the unit starts before `basic.target`, with a watchdog. Default behaviour of the public image is unchanged in kind: only the bounded basic streams, in RAM. **Record mode** is switched on only by the kernel option `fz_record=full` (`fz-record-on`): verbose journal and kernel printk, every terminal (Konsole tabs, tty, ssh) recorded through `script` with redaction and rendered to a transcript when the terminal closes, UI journal and KWin state, a periodic screenshot, Waydroid logcat. `fz_debug=` profiles (`fz-debug`) apply kernel debug settings from the command line. New tools in the repository: `tools/fz-digest.py`, `tools/fz-sigscan.py`, `tools/fz_redact.py`, `tools/check-log-leaks.py` (a CI gate that fails when a boot log or an identifier is committed). Coredumps are now bounded (`Storage=none`, evidence goes to the journal). Emulator-tested only (QEMU: normal boot, record mode, power cut); not yet booted on the laptop. Boot ordering found and fixed on the way: two ordering cycles in the new units.

### Released (2026-11-25, 0.1.0-dev.9)
- Pre-release `v0.1.0-dev.9-maverick` (build `maverick-public-dev-20261125.2`): **Waydroid's Android image now stays on the persistent partition across boots**: with `fz_persist=1`, `fz-persist` binds `<partition>/waydroid` over `/var/lib/waydroid` at boot, before `waydroid-container.service` (in dev.8 only `fz-waydroid init` did, so a plain `waydroid init` downloaded the image into RAM every boot); `fz-waydroid init` skips the bind when it is already in place. **Suspend, hibernate and lid or idle suspend are disabled** (`sleep.conf.d` and `logind.conf.d` drop-ins): an owner boot of the dev.8 candidate showed Plasma suspending the laptop after about 39 minutes and the Wi-Fi chip failing to resume (`ath12k ... failed to resume core: -110`); the shipped `powerdevilrc` used the Plasma 5 key names that Plasma 6 ignores. Full system upgrade (`kwin`, `mesa`, `cryptsetup`, `kmod`, `openexr` and others; same 794 packages). Boot images unchanged. Owner-tested before the release: the dev.8 candidate (Dolphin opens the read-only internal disk without a password, Android window shown); the two dev.9 changes were emulator- and unit-tested only. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.9-maverick.md`.

### Released (2026-11-25, 0.1.0-dev.8)
- Pre-release `v0.1.0-dev.8-maverick` (build `maverick-public-dev-20261125.1`): **Waydroid** (Android apps in a container; `waydroid`, `lxc`, `dnsmasq`, `libgbinder` and `python-gbinder` from Arch Linux ARM) with the helper `fz-waydroid check|init|report`, which keeps the downloaded Android image on the persistent partition (or in RAM with `--ram`); the Android image is downloaded by the user at run time and is not part of the release. Owner-tested on the laptop with the previous test root: Android 13 boots in about 16 s and its window is shown. **The internal NVMe disk is now shown in the desktop, read-only** (dev.5 to dev.7 hid it, superseded): the udev rule sets `UDISKS_AUTO=0` and `UDISKS_MOUNT_OPTIONS_DEFAULTS=ro,nosuid,nodev,noexec` and still runs `blockdev --setro`; a polkit rule (`90-froodzos-mount-internal.rules`) lets the local active session mount it without a password. `fz-sound-setup` writes a read-only channel report to help find the left/right swap. The boot images are unchanged from dev.7. `qemu-public.py` gained `FZ_WAYDROID=1` and extended `FZ_NVME=1` checks. The polkit rule was not tested on the laptop and the released image itself was emulator-tested only. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.8-maverick.md`.

### Released (2026-11-23, 0.1.0-dev.7)
- Pre-release `v0.1.0-dev.7-maverick` (build `maverick-public-dev-20261123.1`): the first two boot entries use a boot image (`froodzos-maverick-dspN2.efi`) that enables the PCIe controller of the internal NVMe drive and deletes the controller node's `wake-gpios` (repeated on its root-port child; new rule `nvme-gpio-dedupe` of `fz-dtb-fixup.py --enable-nvme`, theory unproven, worked on two owner boots) so the internal disk appears; `fz-sound-setup` therefore reads the audio firmware straight from the Windows partition (read-only). The udev rule that should make the internal disk read-only did not work in dev.5 and dev.6 (`ATTR{ro}` cannot be written); it now runs `blockdev --setro` (read-only flag 1 on the disk and all partitions measured on the laptop). `--nvme-dedupe-pins` (wider dedupe) is a test option, not used by the image. `qemu-public.py` can attach an emulated NVMe disk (`FZ_NVME=1`). Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.7-maverick.md`. The released image was emulator-tested only.

### Released (2026-11-23, 0.1.0-dev.6)
- Pre-release `v0.1.0-dev.6-maverick` (build `maverick-public-dev-20261122.1`): the sound set-up now starts from `fz-sound-setup.timer` (75 s after boot, only with `fz_sound=1`) instead of a unit in the boot transaction; with the dev.5 unit the second boot entry never reached the desktop on the laptop (5 of 5 boots), with the timer one owner boot reached the desktop and the timer ran the set-up by itself (cause of the dev.5 failure not proven). `fz-sound-setup --dry-run` no longer restarts the audio DSP when the files are already staged. New `fz-swap-lr` command swaps the left and right speaker channels (some boots come out reversed; cause not found). Library updates from a full system upgrade. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.6-maverick.md`. The released image was emulator-tested only.

### Released (2026-11-22, 0.1.0-dev.5)
- Pre-release `v0.1.0-dev.5-maverick` (build `maverick-public-dev-20261120.5`): new `fz-sound-setup` (command, launcher and opt-in `fz_sound=1` unit, second boot entry) copies the laptop's own audio firmware, supplied by the user in a `FroodzOS-firmware` folder on the stick (or `--source`, or the Windows partition once visible), into the live firmware overlay, restarts the audio DSP and the audio session; new udev rule makes the internal NVMe drive read-only and hidden from the desktop. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.5-maverick.md`. `docs/releases/FIRMWARE.md`, `tests/test_sound_setup.py`. The released image was emulator-tested only. Known problems found after release (2026-11-22): the second boot entry (`fz_sound=1`) does not reach the desktop on the laptop. Sound through `fz-sound-setup` was confirmed audible by the owner (2026-11-22); left and right come out reversed on some boots (swap rule in `FIRMWARE.md`).
- `fz-dtb-fixup.py --enable-nvme` (EXPERIMENTAL, off by default, test boot images only through `FZ_DTB_EXTRA`): enables the disabled PCIe controller and PHY. Tested on the 83N3 on 2026-11-22: the link trains, then the kernel oopses in `gpio_shared_add_proxy_lookup` and Wi-Fi and sound are lost. A documented dead end, not in any release image.

### Released (2026-11-20, 0.1.0-dev.4)
- Pre-release `v0.1.0-dev.4-maverick` (build `maverick-public-dev-20261120.2`): both speaker amplifiers in the device tree (`--wsa-right-gpio13`, `--sound-nodp`), the sound userspace (PipeWire, UCM profile, Romulus topology link), shutdown in about 10 s (`iio-sensor-proxy`, NetworkManager and smart-log stop limits), the `fz-bootmnt-ro` service that leaves the boot stick clean, `builder/public-image/build-sound-uki.sh`. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.4-maverick.md`. No sound out of the box (the DSP needs the laptop's own firmware); the image itself was emulator-tested only.

### After dev.3 (2026-11-19, included in dev.4)
- `fz-dtb-fixup.py --sound-nodp` (opt-in): deletes the `*-dai-link` nodes of a sound card whose codec is a DisplayPort controller. On the 83N3 the card could never complete because the display driver is blacklisted, so the DP controllers never probe; with the two DP links removed the speaker and headset links can bind. Test `test_sound_nodp_is_opt_in_and_removes_only_the_displayport_link`.
- `fz-kexec-uki --exec` now needs `--i-accept-a-black-screen`: the jump works but arm64 kexec hands over no framebuffer, so the new kernel is blind and the session is lost (owner-tested 2026-11-19). Staging with `kexec -l` is unchanged.

- Sound userspace for the 83N3: the root now installs `pipewire-audio` (the ALSA SPA plugin, without which WirePlumber makes no sinks), `pipewire-pulse`, `plasma-pa` and `libgpiod`, and ships a board UCM profile (`Qualcomm/x1e80100/LENOVO-Ideapad-3.conf` and `Ideapad-3-HiFi.conf`, linked from `conf.d/x1e80100` under the card's short and long names). It covers what the card has when built with `--sound-nodp`: speakers (WSA884x) and the digital microphones; the T14s profile cannot be borrowed because it sets DisplayPort and headphone mixer controls this card lacks.
- **Speakers play (owner-tested 2026-11-19, `--sound-nodp` boot image):** the card needs the Romulus topology (`X1E80100-Romulus-tplg.bin`), not the Yoga Slim 7x one (the ADSP rejected GRAPH_START with `error[1001002]`); the root links it as `X1E80100-LENOVO-Ideapad-3-tplg.bin`. The UCM profile is now the T14s profile without the DisplayPort/HDMI parts (speakers, headphones, headset and internal microphones, with jack detection).
- Shutdown: a `NetworkManager.service` drop-in stops NetworkManager before wpa_supplicant and caps its stop time at 10 s (it used to wait the full 90 s); `fz-smartlog.service` now waits at most 8 s at shutdown (was 30 s, its final snapshot took about 18 s).
- `build-root.sh` no longer fails when the input root already lacks Falkon.

### After dev.3, sound and shutdown follow-up (2026-11-20, included in dev.4)
- **Both speakers play (owner-tested 2026-11-20).** On the 83N3 the two WSA884x amplifiers do not share one reset line: lpass-tlmm gpio12 releases the left amp, gpio13 the right one (with only gpio12 driven, the SoundWire controller enumerated one device and the right speaker stayed silent). New opt-in rule `fz-dtb-fixup.py --wsa-right-gpio13` rewrites the right amp's `reset-gpios`; covered by `tests/test_dtb_fixup.py`.
- Shutdown: a `iio-sensor-proxy.service` drop-in (`TimeoutStopSec=3`, `KillSignal=SIGKILL`) removes a 90 s wait at every power-off (the service waits for the absent `hexagonrpcd` sensor registry and ignores SIGTERM).
- **Boot-image rule tested on the laptop (2026-11-20):** with `--wsa-right-gpio13` in the device tree both speakers play from boot, with no user-space helper; shutdown takes about 10 s.
- New `fz-bootmnt-ro` (script plus `fz-bootmnt-ro.service`, enabled in the root): at shutdown it stops the stick's log writers, syncs and remounts the boot stick read-only so the FAT dirty flag does not stay set ("Volume was not properly unmounted" in Windows). If something still holds a file it is stopped and the remount retried (never PID 1 or systemd); it always exits 0, and does nothing when `/run/archiso/bootmnt` is not a mount. Failure details go to `Logs/shutdown-bootmnt-fail.txt` on the stick. Tests: `tests/test_bootmnt_ro.py`.
- `build-root.sh` can use a root built by an earlier run as its input (browsers and default-application lines are not applied twice).

### 0.1.0-dev.3 candidate (2026-11-18)
- Version bump to `0.1.0-dev.3` (build id `maverick-public-dev-20261118.2`); first boot entry uses the device tree with both fixes (orphaned-vote removal and the real touchpad), the second entry keeps the dev.2 style user-space touchpad driver. Release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev.3-maverick.md`.
- New opt-in `fz-persist` service (`fz_persist=1` on the kernel command line): mounts the ext4 partition labelled `FROODZ_PERSIST`, seeds it from the live home on first use and bind-mounts it over the live user's home and the saved NetworkManager connections, so a stick can keep a sign-in and Wi-Fi networks across reboots. Without the flag or the partition it does nothing. Whoever holds the stick can read what is stored there; the public image ships no such partition.
- `etc/environment.d/90-froodzos.conf` sets `POWERDEVIL_NO_DDCUTIL=1` (PowerDevil's DDC probe of `/dev/i2c-*` fails with EACCES on this laptop).

### First live-boot findings (2026-11-18, not released)
- Boot time: the shared-library cache is now built in the image and `ldconfig.service` is masked (it took 28 s of every live boot on the USB root; packages installed in a running session still run ldconfig through their pacman hook).
- `fz-touchpad.service` gets a drop-in `ExecCondition` so the user-space fallback driver steps aside when the kernel driver (`i2c_hid_of`) owns the touchpad; before, it failed five times with EBUSY and left systemd degraded.
- `fz-smartlog` picked the AC supply as the battery (the glob `*bat*` also matches `qcom-battmgr-ac`) and reported no battery; it now selects the supply by `type=Battery`.
- New `builder/public-image/fz-board-touchpad.py`: patches a compiled device tree so the Lenovo IdeaPad Slim 3 15Q8X10 touchpad (FocalTech FTCS0038 at I2C 0x38, interrupt TLMM GPIO 19 level-low; the board DTS wrongly lists a GXTP5100 at 0x5d without interrupt) binds the kernel `i2c_hid_of` driver. Owner-tested on the laptop 2026-11-18 (`0-0038` bound, pad works); gestures unconfirmed.
- systemd-timesyncd is enabled; `wireless-regdb rtkit alsa-utils` are installed in the r9 root (regulatory database, RTKit, ALSA tools).

### Stick autorun hook (2026-11-17, not released)
- New `fz-stick-autorun` service in the root: with `fz_autorun=1` on the kernel command line and a `FroodzOS-addons/autorun.sh` on the boot stick, it runs that script once as root late in boot (non-blocking, 300 s limit) and keeps its output in `Logs/autorun-<boot id>.txt`. Without the flag or the file it does nothing. It lets a test stick bring its own private add-ons and unattended post-boot checks without rebuilding the root; no private content is part of the repository or the public image.

### Live-fix tools (2026-11-16, not released)
- `builder/public-image/build-root.sh`: the package list can be passed in `PKGS` (r7 adds `kexec-tools dtc efibootmgr git openssh evtest strace`, about 10 MB), and the root now ships `fz-dtb-fixup.py` and the new `fz-kexec-uki` in `/usr/local/sbin`.
- `fz-kexec-uki` (experimental, untested on the laptop): extracts the kernel and initramfs from the booted unified kernel image and stages a `kexec` load with a changed device tree, so a device-tree fix can be tried from the running live session without the firmware boot menu.

### Development after dev.2 (2026-11-14, not released)
- Battery percentage, charge state and USB-C power data work on the 83N3 in an owner test: the ADSP was waiting on a bandwidth vote through a disabled NoC; `builder/public-image/fz-dtb-fixup.py` removes such orphaned
  votes from any compiled DTB and Linux then attaches to the ADSP the laptop firmware already started (no vendor firmware needed). Cause and method: `docs/hardware-dsp-battery.md`. Sound still open.
- `fz-smartlog`: counts an attached remoteproc as running, derives the battery percentage from energy values, reports wireless interface presence and battery health.

### Released (2026-11-13, 0.1.0-dev.2)
- Pre-release `v0.1.0-dev.2-maverick` (build `maverick-public-dev-20261113.4`): Phase 1 file handlers (Ark, 7zip, unrar, unzip/zip, cabextract, lhasa, unshield,
  squashfs/erofs/dosfstools/exfatprogs/ntfs-3g/mtools, Okular, Gwenview, Haruna/mpv/Elisa, Kate, LibreOffice) on a full system upgrade; **Helium and Zen Browser**
  as unmodified upstream releases; the graphics session fixed for Plasma 6.8 and no longer limited to 180 seconds (`kestrel_graphics_unbounded=1`); panel brightness
  at maximum (`fz-backlight-max`); the smart log `fz-smartlog`; a smaller root (`prune-root.sh`); release procedure `docs/releases/RELEASING.md`; handler inventory
  `docs/compat/HANDLERS-PHASE1.md`. Known gaps: no battery or power data and no sound (the ADSP does not start), no GPU acceleration, Wi-Fi does not survive suspend.
- Tools: `builder/public-image/build-root.sh`, `build-gfx-variant-uki.py` (boot image rewrites, device tree swap), `make-menu-v10.py`, `rootfs-overlay/`, `tests/test_graphics_supervisor.py`.

### Released (2026-11-11)
- Pre-release [`v0.1.0-dev-maverick`](https://github.com/Fredy-E/FroodzOS/releases/tag/v0.1.0-dev-maverick): firmware-free development image for the 83N3 (build `maverick-public-dev-20261111.2`), signed checksums, package list and source offer.

### Added (2026-11-11, release candidate)
- Firmware-free public image build tooling in `builder/public-image/`, exact-build manifest `release/manifests/maverick-public-dev-20261111.2.json`,
  rights review, source offer, firmware and signing documents (`docs/releases/`), release signing public key (`release/signing/`).
- Draft release notes: `docs/releases/RELEASE-NOTES-0.1.0-dev-maverick.md`.

### Added
- Release identity metadata: the 25 owner-selected codenames, the `0.1.0-dev` development identity, the
  Lenovo 83N3 board profile, a validator (`tools/validate_release.py`) and its tests; release policy,
  roadmap and the 0.1 Maverick scope under `docs/releases/`.
- Project licence for original FroodzOS code and tools: **GPL-2.0-or-later** (`LICENSE`, `NOTICE.md`).
- `SECURITY.md`, `CONTRIBUTING.md`, issue and pull-request templates.
- Documentation of the 29 October to 10 November work in `docs/TIMELINE.md`.
- Built-in touchpad support in basic mouse mode: user-space polling driver and service for the 83N3 (`boards/lenovo-83n3/touchpad/`, `docs/touchpad.md`), owner-tested on 2026-11-11.

### Changed
- 0.1 scope narrowed (2026-11-10) to a limited live alpha **without** the native Hermes workstation
  integration, which is parked rather than deleted (`docs/history/hermes-track-status-through-20261110.md`).
- `README.md` rewritten around the current status and evidence boundaries.
- Native observations: a private `0.1.0-dev` development candidate booted natively on the Lenovo 83N3
  (Wi-Fi, keyboard and mouse working) on 2026-11-10; the touchpad was added on 2026-11-11 (see Added). It is private and unpublished.
- Boot menu reworked on the private media (fewer entries, small font, native-mode handoff); awaiting owner
  confirmation. The default entry now includes the touchpad driver; the previous default stays as a fallback entry.

### Known limitations
- Touchpad tap-to-click, gestures and natural scrolling; audio, camera, USB-C and charging, battery diagnostics, suspend, GPU acceleration:
  not working or not accepted.
- Safe-shutdown and recovery qualification still open.
- The published image is a development image for one laptop; Arch Linux ARM publishes no explicit redistribution statement (see `docs/releases/RIGHTS-REVIEW.md`).

## History before this changelog

The development history from 7 October 2026 is in [docs/TIMELINE.md](docs/TIMELINE.md) and
[docs/history/](docs/history/README.md); the 19 October source publication is the first public state.
