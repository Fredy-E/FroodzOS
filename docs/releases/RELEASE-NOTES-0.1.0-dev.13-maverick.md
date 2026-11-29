# FroodzOS 0.1.0-dev.13 "Maverick" — Open Anything, persistent apps and Flatpak (first slice of 0.2; Lenovo 83N3 only)

**Early development image, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on
other machines. Use it from a USB stick. The internal disk is visible to the live system, **read-only**; nothing in this image writes to it. It follows `0.1.0-dev.12`.
Build id `maverick-public-dev-20261129.3`.

## What is new since 0.1.0-dev.12
- **Open Anything (`fz-open`).** One launcher that looks at what a file really is (first bytes, extension, `file`, MIME type) and hands it to the right program: Windows and Android files to `fz-wine-run` (which still asks first), disk images to `fz-mount-image`, Flatpak bundles to Flatpak, archives to Ark (or `bsdtar`, `7z`, `unar` when Ark is missing; extracted into `~/Extracted/<name>` without overwriting), office documents to LibreOffice, PDFs and e-books to Okular, pictures to Gwenview, audio and video to Haruna, text to Kate, folders to Dolphin. It never runs the file you open: an AppImage, `.deb` or `.rpm` only gets a hint (what to install or which add-on to use). In the file manager: right-click, "Open with Open Anything". In Konsole: `fz-open --explain FILE` says what it would do, `--dry-run`, `--json`. Details: `docs/FZ-OPEN.md`.
- **Persistent apps (`fz-app`, needs a `FROODZ_PERSIST` partition and the boot option `fz_persist=1`).** `sudo fz-app install pacman:NAME flatpak:APPID` installs and records the app on the partition; at the next boot `fz-app-restore.service` puts missing apps back (Arch packages first from the cached package files on the partition, without the internet, then from the repositories; Flatpak apps from Flathub). The partition now also keeps `/var/lib/flatpak`, the downloaded package cache and (when installed) the Nix store; your home, saved Wi-Fi networks and the Waydroid image are kept exactly as before. `fz-app status`, `list`, `remove`, `appimage FILE` (copies an AppImage into your home and adds a menu entry). The restore never delays the desktop. Without the partition `fz-app install` refuses (or `--ram`: this session only). Details and limits: `docs/PERSISTENT-APPS.md`.
- **Flatpak and Discover** are in the image (`flatpak`, `flatpak-kcm`, `discover` and their dependencies from Arch Linux ARM; 7zip was already there). No Flatpak application or remote is included; installing from Flathub needs the internet and your request. Discover's update notifier is switched off on the live system.
- **How the root was made:** a new add-only build mode installs only the requested packages without a full system upgrade, so the graphics stack is the one of dev.12. The image grew by about 28 MB. Version strings `0.1.0-dev.13`; the boot images are unchanged.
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
**Emulator (QEMU, see `maverick-public-dev-20261129.3.json`):** this image boots with its kernel and root, the identity and package checks of dev.12 still pass (login, no Firefox or Arch logos, recorder running, internal disk read-only, Waydroid tools, Wine 11.16 and the Microsoft 365 launcher list). A second run with a throw-away `FROODZ_PERSIST` disk and `fz_persist=1` passed the new checks: `fz-persist` mounted the partition and bound home, Wi-Fi, Waydroid, Flatpak and the package cache; `fz-app status` and `list` ran; `fz-app-restore.service` is enabled and ran; `flatpak --version` reports 1.18.6; Discover is installed; `fz-open --explain` classified a Windows test program and `--json` printed its report. Repository tests (unit): the router, the app helper (install, remove, restore from cached packages offline, newest cached version only, network down) and the persistence script.
**Tested on the laptop:** nothing of this exact image. The previous release (dev.12 build root, r27) booted natively in record mode with a clean log; Wine 11.16 printed its version, the router classified an x86 installer as Wine plus FEX, and a Microsoft 365 web-app window opened (owner, 2026-11-29); that does not cover the dev.13 additions.
**Not tested at all:** a real install, reboot and restore cycle of an app (neither in the emulator nor on the laptop), Flathub downloads, Discover's window, `fz-open` from the file manager on the laptop, any real Windows program, signing in to Microsoft 365 in the app windows, `fz-addon install` of any extra, the idle Wi-Fi check over 15 minutes, a real power cut.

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
- **Persistent apps are new and unproven end to end.** Reinstalling Arch packages into a running live system is a partial upgrade: it is safe for self-contained programs, not for anything that replaces libraries the desktop uses (reboot after a big restore). Flatpak apps are self-contained. The partition is not encrypted: anyone with the stick can read it.
- **Windows programs are experimental.** Only ARM64 and x64/x86 programs without DirectX 3D, Vulkan or anti-cheat have any chance; the CPU is emulated for x86 and x64 (slow), there is no GPU acceleration, and Office 365 and Teams are not expected to run (use the web apps). A Windows KVM virtual machine is not possible: the laptop starts Linux under the Gunyah hypervisor at EL1 (`HYP mode not available`). QEMU is not in this build. Boot loader and kernel are unsigned: **Secure Boot must be off.**

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.1.0-dev.13-maverick-arm64-83n3.img.zst` (raw image about 2.1 GB).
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
