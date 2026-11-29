# FroodzOS 0.1.0-dev.14 "Maverick" — one-command acceptance test, faster Flatpak, persistence fixes (Lenovo 83N3 only)

**Early development image, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on
other machines. Use it from a USB stick. The internal disk is visible to the live system, **read-only**; nothing in this image writes to it. It follows `0.1.0-dev.13`.
Build id `maverick-public-dev-20261129.4`.

## What is new since 0.1.0-dev.13
- **`fz-accept`: one command for the whole laptop acceptance test.** Run it, answer five short questions, shut down, boot the same menu entry again and run it a second time. It checks boot health, the internal-disk guard, the log recorder, Wi-Fi and a real download, battery, temperature, ADSP, sound, backlight, touchpad, Open Anything, Wine and the web-app launchers, installs an Arch package (and by default a Flatpak) through `fz-app`, and after the reboot checks that the apps, a marker file in the home folder and the Wi-Fi connection came back. It writes a report to the stick (`Logs/boot-<id>/accept-stage<N>-*.json` and `.txt`) and to the persistent partition; a skipped question is never counted as a pass. Details and the mapping to the promotion gates: `docs/releases/ACCEPTANCE.md`. It is also in the application menu.
- **Flatpak installs no longer take half an hour on a USB stick.** The first native boot of dev.13 showed the GNOME Calculator taking 35 minutes. A benchmark of the same stick gave 9 MB/s for one big file but only 42 synced 32 KB files per second (1.3 MB/s), which is what Flatpak does for every object. `fz-app` now turns the per-object sync off in the persistent Flatpak repository and runs one `sync` when the install ends. The trade-off: if the stick is pulled during an install, the repository can need `flatpak repair`; the record file still reinstalls the app at the next boot. How much faster it really is on the laptop is **not measured yet**.
- **Fixed: the app record was unreadable for the normal user.** Under `sudo` the record files were created private, so `fz-app list` printed "Permission denied" and "no apps recorded" although the apps were recorded. Records are now world-readable.
- **New emulator check of the persistence path.** `builder/public-image/qemu-cycle.py` boots this image twice with one persistent disk: boot 1 installs a package as the live user and powers off; boot 2 starts from a fresh root with **no network card**, so the restore can only use the package cache kept on the partition, and the test runs `fz-accept` through both stages.
- Same root as dev.13 otherwise (four files differ besides the new tool and the `fz-app` fix); version strings `0.1.0-dev.14`; the boot images are unchanged.
- Progress against the 0.2 goals, with what is and is not proven: `docs/releases/CHAFFEE-0.2-CHECKLIST.md`.

## Android apps with Waydroid (experimental, since 0.1.0-dev.8)
Waydroid runs Android 13 in a container. **The Android image is not part of FroodzOS**; `waydroid init` downloads it (about 800 MB to 1 GB) from the Waydroid project's servers at your request, and there is no Google Play.
It needs a **persistent partition**: create a second partition on the stick (ext4, label `FROODZ_PERSIST`) and boot with `fz_persist=1`; without one, `sudo fz-waydroid init --ram` keeps the image in memory and loses it at power-off.
Steps: `sudo fz-waydroid check` (reports what is missing), `sudo waydroid init` once, then as the normal user `waydroid session start &` and `waydroid show-full-ui`. If the window does not appear, run
`sudo waydroid prop set persist.waydroid.multi_windows true`, restart the session and use `waydroid app launch com.android.settings`. `sudo fz-waydroid report` collects the state and Android's error lines into the journal.
Software rendering only (no GPU acceleration); camera and sensors are untested. Android prints cgroup warnings at start; they were harmless.

## What you need for sound
Unchanged from dev.7: Windows must still be installed on the internal disk with the Qualcomm audio driver and not encrypted with BitLocker. Boot the **second** entry ("with sound setup"): after
the desktop is up, the sound card appears by itself about a minute and a half after power-on. Or run `sudo fz-sound-setup` in Konsole, then `speaker-test -c 2 -t wav -l 1`.
If "Front Left" comes from your right side, run `fz-swap-lr`. Fallback: a `FroodzOS-firmware` folder on the stick (see `FIRMWARE.md`).

## What works (tested)
**Emulator (QEMU, see `maverick-public-dev-20261129.4.json`):** this image boots with its kernel and root and the checks of dev.12 and dev.13 still pass (login, no Firefox or Arch logos, recorder running, internal disk read-only, Waydroid tools, Wine 11.16 and the Microsoft 365 launcher list, persistence mounts, `fz-open`). The new install - power off - boot - restore run passed in 442.7 s and 332.7 s: boot 1 installed `htop` as the live user, the record was readable without sudo and the package file was cached on the persistent partition; boot 2, from a fresh root and without any network card, restored `htop` offline from that cache and `fz-accept` found stage 1 by itself and saw the app, the home marker and the restore unit.
**Tested on the laptop (the previous release, dev.13, root r30, owner, 2026-11-29):** one native boot of 56 minutes in record mode. The persistent partition mounted with the home, Wi-Fi, Waydroid, Flatpak and package-cache binds; Wi-Fi stayed connected the whole time; the only failed unit was `iio-sensor-proxy`; no kernel oops; hottest sensor 39.6 C; `pacman` install of `htop` took 21 s and `htop` ran; `fz-open --explain` classified a Windows program as Wine plus FEX; the Flatpak Calculator installed in 35 minutes (the reason for the change above). **This exact image has not been booted on the laptop**, and the dev.13 boot did not include the reboot-and-restore step.
**Not tested at all:** the reboot-and-restore cycle on the laptop, `fz-accept` on the laptop, the speed of Flatpak with the new setting, Discover's window, `fz-open` from the file manager, any real Windows program, signing in to Microsoft 365 in the app windows, `fz-addon install` of any extra, an idle Wi-Fi check over 15 minutes, a real power cut, sound, brightness keys, an external display.

## What does not work or is unverified
- **Microsoft 365 web apps need an internet connection and a Microsoft account;** camera, microphone and screen sharing in Teams are untested.
- **Record mode is for the project's test sticks.** The balanced level should not slow boot or shutdown noticeably (not yet measured on the laptop); the excess level does. Screenshots and terminal text are sensitive, and the terminal transcript is written when a terminal closes (a crash or power cut loses the open terminal's text, not the rest).
- **Waydroid is experimental.** No GPU acceleration (software rendering, so Android is slow and heavy), the Android window can need the multi-window setting above, camera and sensors are untested, no Google Play, ARM64 Android apps only. It needs a persistent partition and several GB of free memory.
- **The internal disk is visible**; the read-only flag is set by a udev rule when the disk appears, so there is a moment of a fraction of a second before it is applied. Do not write to the internal disk yourself. Keep a backup of anything important on it.
- **Windows in BitLocker or hibernated "fast startup" states:** an encrypted partition cannot be read; a read-only mount of a dirty NTFS volume works but may show "Correct links count" kernel messages (fixed in memory only).
- **Suspend is not supported** (disabled since dev.9); the Wi-Fi chip does not recover from it.
- **Left and right can come out reversed on some boots** after the sound set-up (cause not found); `fz-swap-lr` swaps them.
- **No GPU acceleration**; USB-C display output and alternate modes are not claimed (the display driver is still disabled).
- A memory-bandwidth monitor driver (`bwmon`) fails to load its table. Touchpad gesture quality is unconfirmed. `iio-sensor-proxy` fails to start (no sensors).
- RAR is extract-only. LibreOffice layout fidelity varies. The browsers (Helium, Zen) are unmodified third-party releases. Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- **Persistent apps are new and the laptop reboot-restore is still unproven.** Flatpak installs with the per-object sync off (see above): do not pull the stick while `fz-app` is running. Reinstalling Arch packages into a running live system is a partial upgrade: it is safe for self-contained programs, not for anything that replaces libraries the desktop uses (reboot after a big restore). Flatpak apps are self-contained. The partition is not encrypted: anyone with the stick can read it.
- **Windows programs are experimental.** Only ARM64 and x64/x86 programs without DirectX 3D, Vulkan or anti-cheat have any chance; the CPU is emulated for x86 and x64 (slow), there is no GPU acceleration, and Office 365 and Teams are not expected to run (use the web apps). A Windows KVM virtual machine is not possible: the laptop starts Linux under the Gunyah hypervisor at EL1 (`HYP mode not available`). QEMU is not in this build. Boot loader and kernel are unsigned: **Secure Boot must be off.**

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.1.0-dev.14-maverick-arm64-83n3.img.zst` (raw image about 2.1 GB).
3. Write the raw image to a USB stick of at least 4 GB with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher).
   **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). The first entry is the plain image, the second runs the sound set-up automatically after boot,
   the third is the dev.2 style boot with the user-space touchpad driver (its boot image does not enable the internal disk). Default account: user `live`, password `live`. The live system keeps nothing after power off, except what you put on a `FROODZ_PERSIST` partition.

## Firmware, legal, source
No firmware and no Android image are included; the sound set-up copies firmware that is already on your own Windows partition (or that you supply) into memory only (`FIRMWARE.md`), and `fz-waydroid init` downloads the Android image from the Waydroid project at your request. Based on unmodified Arch Linux ARM packages plus one
self-built kernel package, a self-built Wine 11.16 with the FEX-Emu DLLs (Hangover; LGPL-2.1-or-later and MIT; recipe in `builder/public-image/build-wine.sh`), and the unmodified Helium (GPL-3.0) and Zen Browser (MPL-2.0) releases; not affiliated with Arch Linux, Arch Linux ARM,
CachyOS, Mozilla, Qualcomm, Lenovo, Microsoft (Windows, Office, Word, Excel, PowerPoint, OneNote, Outlook, Teams and OneDrive are Microsoft trademarks; menu entries only name what they open), Google, The Document Foundation, Canonical, the Waydroid project, Helium or Zen. Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code is
GPL-2.0-or-later. Source: this repository at the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review notes and
open points: `RIGHTS-REVIEW.md` (addenda for this build).

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose. Although the internal disk is set read-only, keep a backup of anything important on it before trying this.
