# 0.2 "Chaffee" progress checklist

Roadmap line (`ROADMAP.md`): *Qualify a repeatable persistent live workspace: preserve the already accepted HOME proof and add real
installed-application / settings / tool persistence. Do not repeat the sealed HOME challenge.* Main-goal slice for 0.2: *archive,
document, image and media handlers in the image and a first "Open Anything" launcher.*

Status as of build `maverick-public-dev-20261129.4` (`0.1.0-dev.14`). **0.2 is not reached and no alpha is qualified.** This table says what
exists, how it was checked, and what is still open. Evidence classes follow `POLICY.md`: *unit* = repository tests, *emulator* = QEMU
(TCG virt machine, no laptop hardware), *laptop* = booted on the 83N3 by the owner.

| # | Criterion | State | Evidence | Open |
|---|---|---|---|---|
| 1 | Accepted HOME proof preserved | Unchanged: the home, Wi-Fi profile and Waydroid binds in `fz-persist` are the dev.9 lines; new binds are added after them | unit (`tests/test_fz_persist.py`), emulator: real `FROODZ_PERSIST` disk mounted, home seeded and bound | Mounted correctly in the first native dev.13 boot (home, Wi-Fi, Waydroid binds); reboot proof pending |
| 2 | Installed-application persistence | `fz-app install pacman:NAME flatpak:ID` records apps on the partition; `fz-persist` keeps `/var/lib/flatpak` and the pacman package cache; `fz-app-restore.service` reinstalls missing apps at boot (offline from cached packages first) | unit (`tests/test_fz_app.py`: install, remove, offline restore, newest cached version only, network down, records), emulator: units enabled, binds present, `fz-app status` | QEMU now runs the real install - power off - offline restore cycle (`qemu-cycle.py`, passed); on the laptop the first dev.13 boot installed `htop` (21 s) and a Flatpak (35 min, fixed in dev.14) but the **reboot-restore was not done**;  partial-upgrade risk of reinstalling pacman packages (`PERSISTENT-APPS.md`, "Honest limitation") |
| 3 | Settings persistence | Home (KDE and application settings) is persistent through the accepted bind; Wi-Fi profiles persistent | as 1 | Settings of programs installed outside the home are not covered |
| 4 | Tool persistence | AppImages go to `~/Applications` through `fz-app appimage` (home, persistent); Nix store and Debian container directories are kept when the add-ons are used | unit (AppImage helper); emulator not run for Nix or Debian | `fz-addon install cosmic/debian/nix` never run on real hardware |
| 5 | "Open Anything" launcher | `fz-open` plus desktop entry and Dolphin service menu, 16 file kinds, never executes the file, run log | unit (15 tests), emulator (`--explain` on a Windows test file, `--json`) | Not used on the laptop; Plasma file-association integration not clicked through |
| 6 | Archive / document / image / media handlers in the image | Ark, LibreOffice, Okular, Gwenview, Haruna, Kate, unrar (extract only), bsdtar, 7zip, unarchiver fallbacks already in the image since dev.2; Flatpak and Discover added in dev.13 | emulator (package and handler markers) | Layout fidelity of LibreOffice and codec coverage are not measured; formats of the catalogue still *planned* (`docs/compat/`) |
| 7 | Repeatable (more than one boot) | Not demonstrated | - | Needs two consecutive laptop boots of one release image with the persistence partition, comparing what survived: `fz-accept` (`ACCEPTANCE.md`) does exactly this and writes the report |

## What qualification still needs (see `POLICY.md` for the formal gates; this is the project's own reading)
1. A release image that has been booted natively on the laptop at least twice with `fz_persist=1`, with an app installed in the first boot and found in the second.
2. A signed release whose notes list tested and untested items without softening (as every dev release does).
3. The open hardware items stay open and are listed in the notes: left/right swap on some boots, Wi-Fi after resume (suspend is disabled), USB-C display, GPU acceleration.

## How to try the new pieces (for the owner)
See "Using fz-app" in `docs/PERSISTENT-APPS.md` and "Categories" in `docs/FZ-OPEN.md`.
