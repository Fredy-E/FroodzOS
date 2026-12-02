# FroodzOS 0.1 Maverick — ARM64 Alpha (`0.1.0-alpha.1`, Lenovo 83N3 only)

**First alpha, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on other
machines. It is a live system that runs from a USB stick. The internal disk is visible to it, **read-only**; nothing in this image
writes to it. It follows `0.1.0-dev.16`. Build id `maverick-public-alpha-20261201.1`.

An alpha means that the list under "What this alpha supports" was checked on the laptop with these exact system bytes. It does not
mean the system is ready for daily use or for data you cannot lose.

## What this alpha supports (declared scope: `docs/releases/SUPPORT-MATRIX-0.1.md`)
- Boot from the USB stick to the Plasma desktop (software rendering), with the internal disk read-only.
- Keyboard, touchpad (pointer and clicks), screen brightness.
- Wi-Fi: connects, stays connected, downloads work.
- Battery reading and temperatures.
- Built-in speakers, through the **"with sound setup"** boot entry (see "What you need for sound").
- Persistence of the home folder, saved Wi-Fi networks and apps installed with `fz-app` (Arch packages and Flatpak) across a normal
  reboot. It needs a second partition and one boot option (see "Keeping your files and apps").
- A normal shutdown leaves the stick and the partition clean.
- `fz-open` classifies files, Wine starts, and the Microsoft 365 web-app launchers exist. Windows programs and the web apps themselves
  are experimental.

## What is new since 0.1.0-dev.16
- **KDE Wallet is switched off.** The browser asked to create a wallet at every first start; Helium now uses its built-in password
  store instead. The consequence: **passwords saved in the browser are not protected by encryption**, and the
  persistent partition is not encrypted either. Do not save passwords you would not want readable by someone holding the stick.
- The version now reads `0.1.0-alpha.1`. Kernel and boot images are unchanged since dev.15.

## Test results
**On the laptop (owner, 2026-12-02, this release's root file system and boot image, two boots, `fz-accept`).** The laptop was started
from the project's test stick, whose boot menu adds persistence, sound set-up and full logging to the options; it was not started from
a freshly written copy of the downloadable image.
- First boot: 29 checks passed, 1 failed, so the tool printed the verdict **FAIL**. The one failure is the question about an external
  display: **HDMI shows no picture**. External displays are outside the declared scope (see below). Every check of a supported item
  passed: desktop, touchpad, brightness, sound (left and right correct), Wi-Fi (1.0 MB/s, no disconnect), battery, 41 °C at most,
  no kernel crash, internal disk read-only, previous shutdown clean, Wine and the eight launchers, installing `htop` and the
  Calculator Flatpak.
- Second boot: 18 checks passed, none failed (**PASS**): the home folder, `htop` and the Calculator came back, the saved Wi-Fi network
  connected by itself, 44 °C at most.

**In the emulator (QEMU, this exact image, no hardware evidence):** the install, power off, boot, restore run and both feature runs
passed (`maverick-public-alpha-20261201.1.json`).

**Not tested on the laptop with this build:** a freshly written copy of the image, whether the browser still asks about a wallet (the
setting is checked in the emulator only), the plain and the fallback boot entries, VLC playing
a file, Discover's window, any real Windows program, signing in to Microsoft 365, `fz-addon install`, Waydroid (owner-tested on
earlier builds), a 15-minute idle Wi-Fi check, a real power cut.

## Not supported in this alpha
- **External displays, HDMI and USB-C.** The display driver is switched off in this build; the picture on the built-in panel comes from
  the firmware's frame buffer.
- **GPU acceleration.** The desktop and Android use software rendering.
- **Suspend and resume** (disabled; the Wi-Fi chip does not recover from it).
- Camera, microphone array, fingerprint reader, sensors, Bluetooth audio, hibernation.
- Installing to the internal disk; any other board or laptop.
- The Hermes workstation integration (parked).

## Known problems
- **Left and right speakers are reversed on some boots** (seen on 1 of 5 recorded boots; cause unknown). `fz-swap-lr` swaps them.
- The boot loader and kernel are unsigned: **Secure Boot must be off.**
- The internal disk is set read-only by a rule when it appears, so there is a fraction of a second before that applies. Keep a backup
  of anything important on it.
- An encrypted (BitLocker) Windows partition cannot be read.
- Waydroid is experimental: slow, no Google Play, ARM64 Android apps only, needs the persistent partition and several GB of memory.
  The window can need `sudo waydroid prop set persist.waydroid.multi_windows true`.
- Windows programs are experimental: nothing that needs DirectX 3D, Vulkan or anti-cheat; x86 and x64 programs are emulated and slow.
  Office and Teams are not expected to run; use the web apps (internet and a Microsoft account needed).
- Office documents have no local viewer or editor; they open in Microsoft 365 on the web. RAR is extract-only.
- Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- A memory-bandwidth monitor driver (`bwmon`) fails to load its table.
- **No in-place update.** A newer release is installed by writing its image to the stick again, which replaces the partition table,
  including the persistent partition. Copy your files off first.

## What was not done for this release
- Gate 1 of `docs/releases/POLICY.md` (the two-stage source review written for the Hermes workstation track) was not run. Hermes is not
  part of 0.1, and the owner released the alpha without it.
- Two rights points stay open in `RIGHTS-REVIEW.md`: the trademark and artwork terms of Helium, and independent certification of the
  Helium signing key.

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.1.0-alpha.1-maverick-arm64-83n3.img.zst` (raw image about 1.7 GB).
3. Write the raw image to a USB stick of at least 4 GB with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher).
   **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). Entries: the plain image, "with sound setup", a fallback with the user-space
   touchpad driver, and the firmware boot menu. Default account: user `live`, password `live`.

## Keeping your files and apps
Without this, the live system keeps nothing after power off.
1. Create a second partition on the stick: ext4, label `FROODZ_PERSIST`.
2. At the boot menu, highlight an entry, press `e`, add `fz_persist=1` at the end of the line that starts with `linux`, then press
   Ctrl-X. The released menu does not add it for you.
3. Install apps with `fz-app` so that they are recorded and restored. Do not pull the stick while `fz-app` is running.

Reinstalling Arch packages into a running live system is a partial upgrade: safe for self-contained programs, not for anything that
replaces libraries the desktop uses. Details: `docs/PERSISTENT-APPS.md`.

## What you need for sound
Windows must still be installed on the internal disk with the Qualcomm audio driver, and not encrypted with BitLocker. Boot the
**"with sound setup"** entry: the sound card appears by itself about a minute and a half after power-on. Or run `sudo fz-sound-setup`
in Konsole, then `speaker-test -c 2 -t wav -l 1`. Fallback: a `FroodzOS-firmware` folder on the stick (see `FIRMWARE.md`).

## Firmware, legal, source
No firmware and no Android image are included; the sound set-up copies firmware that is already on your own Windows partition (or that
you supply) into memory only (`FIRMWARE.md`), and `fz-waydroid init` downloads the Android image from the Waydroid project at your
request. Based on unmodified Arch Linux ARM packages plus one self-built kernel package, a self-built Wine 11.16 with the FEX-Emu DLLs
(Hangover; LGPL-2.1-or-later and MIT; recipe in `builder/public-image/build-wine.sh`), and the unmodified Helium (GPL-3.0) release. Not
affiliated with Arch Linux, Arch Linux ARM, CachyOS, Mozilla, VideoLAN, Qualcomm, Lenovo, Microsoft (Windows, Office, Word, Excel,
PowerPoint, OneNote, Outlook, Teams and OneDrive are Microsoft trademarks; menu entries only name what they open), Google, Canonical,
the Waydroid project or Helium. Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code is
GPL-2.0-or-later. Source: this repository at the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review
notes and open points: `RIGHTS-REVIEW.md`.

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose.
