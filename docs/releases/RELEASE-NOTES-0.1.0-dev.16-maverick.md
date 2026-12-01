# FroodzOS 0.1.0-dev.16 "Maverick" — a smaller image: one browser, VLC, no LibreOffice (Lenovo 83N3 only)

**Early development image, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on
other machines. Use it from a USB stick. The internal disk is visible to the live system, **read-only**; nothing in this image writes to it. It follows `0.1.0-dev.15`.
Build id `maverick-public-dev-20261201.1`.

## What is new since 0.1.0-dev.15
The image is about **a quarter smaller** (root file system 1.25 GB instead of 1.70 GB, so the download is smaller too) and the acceptance tool stops repeating itself:
- **One browser: Helium.** Zen Browser is gone. A second, identical copy of Helium that earlier images carried inside `/opt/helium` is gone too. Helium is the default and runs the eight Microsoft 365 web-app launchers.
- **VLC replaces Elisa, Haruna and mpv** as the media player (VLC 3.0.24 with its ffmpeg plug-in, so H.264, HEVC and AAC play; it was not started on the laptop yet). `fz-open` tries VLC first for audio and video.
- **LibreOffice is gone** (about 12,000 files). The office suite of this image is **Microsoft 365 for the web** (a Microsoft service in the browser; sign-in with your own account). `fz-open` opens a document that no installed program handles in that web app; you upload the file there. A licensed Microsoft Office through Wine was not tried; there is no Microsoft Office for Linux on ARM.
- **Also removed:** Git, the PDF thumbnailer, 135 static libraries (about 160 MB; they are only needed to build programs), rare-script Noto fonts (Latin, Greek, Cyrillic, Arabic and Hebrew stay), launchers of Qt developer tools, camera and hardware-topology tools and phone-only settings pages, and the Snap backend of Discover. Qt WebEngine stays: Discover needs it. Kate stays (it provides KWrite).
- **`fz-accept` no longer loses its place.** In both of the owner's dev.15 boots (2026-12-01) it started stage 1 again instead of stage 2: a state file left by dev.14 was root-only and unreadable for the desktop user. The state is now also kept in the home folder, read through `sudo` when needed and rewritten world-readable. By default the tool asks only the sound question (desktop, touchpad and brightness were confirmed on every earlier boot; `--full` asks all five again).
- Real hardware results of the two dev.15 boots (root r34, 2026-12-01): 28 and 29 checks passed. The only failure was the voice test on the first boot (**Front Left came from the right speaker**); on the second boot, with the identical amplifier order, left and right were correct. Everything else was clean: no failed unit, previous shutdown clean, battery, Wi-Fi without a disconnect, Flatpak Calculator in 117 s and 45 s. The reboot-and-restore stage did not run (see above).
- Progress against the 0.2 goals, with what is and is not proven: `docs/releases/CHAFFEE-0.2-CHECKLIST.md`. The proposed 0.1 scope: `docs/releases/SUPPORT-MATRIX-0.1.md`.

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
**Emulator (QEMU, see `maverick-public-dev-20261201.1.json`):** this image boots with its kernel and root and the checks of dev.12 to dev.15 still pass (login, no Firefox or Arch logos, recorder running, internal disk read-only, Waydroid tools, Wine 11.16 and the Microsoft 365 launcher list, persistence mounts, `fz-open`), and the new checks show Zen, LibreOffice, Elisa, Haruna and mpv absent and VLC with its codec plug-in, Kate, Okular and Gwenview present. The install - power off - boot - restore run passed in 450.8 s and 351.7 s: boot 1 installed `htop` as the live user, the record was readable without sudo, the package file was cached on the persistent partition and `fz-accept` ran as the normal user; boot 2, from a fresh root and without any network card, restored `htop` offline from that cache and `fz-accept` found stage 1 by itself and saw the app, the home marker and the restore unit.
**Tested on the laptop (the previous release, dev.15, root r34, owner, 2026-12-01, two boots):** the desktop was usable; Wi-Fi stayed connected (0 disconnect events, real downloads); touchpad and brightness answered yes; sound answered yes on one boot and reversed left and right on the other; battery readable; no kernel oops; internal disk read-only; Wine 11.16 and the eight web-app launchers; `pacman` install of `htop` recorded; the Flatpak Calculator installed. **This exact image (r36) has not been booted on the laptop**, and no boot has yet included the reboot-and-restore step.
**Not tested at all:** the reboot-and-restore cycle on the laptop, VLC playing a file, Discover's window, `fz-open` from the file manager, any real Windows program, signing in to Microsoft 365 in the app windows, `fz-addon install` of any extra, an idle Wi-Fi check over 15 minutes, a real power cut, an external display.

## What does not work or is unverified
- **Microsoft 365 web apps need an internet connection and a Microsoft account;** camera, microphone and screen sharing in Teams are untested.
- **Record mode is for the project's test sticks.** The balanced level should not slow boot or shutdown noticeably (not yet measured on the laptop); the excess level does. Screenshots and terminal text are sensitive, and the terminal transcript is written when a terminal closes (a crash or power cut loses the open terminal's text, not the rest).
- **Waydroid is experimental.** No GPU acceleration (software rendering, so Android is slow and heavy), the Android window can need the multi-window setting above, camera and sensors are untested, no Google Play, ARM64 Android apps only. It needs a persistent partition and several GB of free memory.
- **The internal disk is visible**; the read-only flag is set by a udev rule when the disk appears, so there is a moment of a fraction of a second before it is applied. Do not write to the internal disk yourself. Keep a backup of anything important on it.
- **Windows in BitLocker or hibernated "fast startup" states:** an encrypted partition cannot be read; a read-only mount of a dirty NTFS volume works but may show "Correct links count" kernel messages (fixed in memory only).
- **Suspend is not supported** (disabled since dev.9); the Wi-Fi chip does not recover from it.
- **Left and right can come out reversed on some boots** after the sound set-up (cause not found); `fz-swap-lr` swaps them.
- **No GPU acceleration**; USB-C display output and alternate modes are not claimed (the display driver is still disabled).
- A memory-bandwidth monitor driver (`bwmon`) fails to load its table. Touchpad gesture quality is unconfirmed. `iio-sensor-proxy` is skipped (no sensors).
- RAR is extract-only. Office documents have no local viewer or editor now (see above). Helium is an unmodified third-party release. Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- **Persistent apps are new and the laptop reboot-restore is still unproven.** Flatpak installs with the per-object sync off (see above): do not pull the stick while `fz-app` is running. Reinstalling Arch packages into a running live system is a partial upgrade: it is safe for self-contained programs, not for anything that replaces libraries the desktop uses (reboot after a big restore). Flatpak apps are self-contained. The partition is not encrypted: anyone with the stick can read it.
- **Windows programs are experimental.** Only ARM64 and x64/x86 programs without DirectX 3D, Vulkan or anti-cheat have any chance; the CPU is emulated for x86 and x64 (slow), there is no GPU acceleration, and Office 365 and Teams are not expected to run (use the web apps). A Windows KVM virtual machine is not possible: the laptop starts Linux under the Gunyah hypervisor at EL1 (`HYP mode not available`). QEMU is not in this build. Boot loader and kernel are unsigned: **Secure Boot must be off.**

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.1.0-dev.16-maverick-arm64-83n3.img.zst` (raw image about 1.7 GB).
3. Write the raw image to a USB stick of at least 4 GB with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher).
   **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). The first entry is the plain image, the second runs the sound set-up automatically after boot,
   the third is the dev.2 style boot with the user-space touchpad driver (its boot image does not enable the internal disk). Default account: user `live`, password `live`. The live system keeps nothing after power off, except what you put on a `FROODZ_PERSIST` partition.

## Firmware, legal, source
No firmware and no Android image are included; the sound set-up copies firmware that is already on your own Windows partition (or that you supply) into memory only (`FIRMWARE.md`), and `fz-waydroid init` downloads the Android image from the Waydroid project at your request. Based on unmodified Arch Linux ARM packages plus one
self-built kernel package, a self-built Wine 11.16 with the FEX-Emu DLLs (Hangover; LGPL-2.1-or-later and MIT; recipe in `builder/public-image/build-wine.sh`), and the unmodified Helium (GPL-3.0) release; not affiliated with Arch Linux, Arch Linux ARM,
CachyOS, Mozilla, VideoLAN, Qualcomm, Lenovo, Microsoft (Windows, Office, Word, Excel, PowerPoint, OneNote, Outlook, Teams and OneDrive are Microsoft trademarks; menu entries only name what they open), Google, Canonical, the Waydroid project or Helium. Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code is
GPL-2.0-or-later. Source: this repository at the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review notes and
open points: `RIGHTS-REVIEW.md` (addenda for this build).

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose. Although the internal disk is set read-only, keep a backup of anything important on it before trying this.
