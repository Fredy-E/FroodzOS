# FroodzOS 0.4 Viper — ARM64 Alpha (`0.4.0-alpha.1`, Lenovo 83N3 only)

**An alpha for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on other machines.
It is a live system that runs from a USB stick. The internal disk is visible to it and set read-only; nothing in this image mounts it
writable (see Known problems). Build id `viper-public-alpha-20261227.2`, built from the source at commit `bd53171`, which carries
the tag. The scope is `docs/releases/SUPPORT-MATRIX-0.4.md`; the safety list is `docs/releases/SAFETY-0.4.md`.

> **⚠️ Security warning: "keep files" trusts any drive labelled `FROODZ_PERSIST`.**
>
> The "keep files" and "0.4 self-test" boot entries (and the option `fz_persist=1`) take a partition with that label from **any
> attached drive** and trust what is on it, including the home folder it brings. A drive that someone else prepared could therefore
> run programs with administrator rights. Before starting such an entry, unplug every drive you did not prepare yourself, and do not
> boot a FroodzOS stick that has been in someone else's hands. A fix is planned with the basic security work for 0.9 to 1.0.

## What changes since `0.3.0-alpha.1`
- **Heat protection.** A new background service slows the processor step by step from 90 C and asks for a clean power-off at 105 C.
  The kernel is rebuilt with one changed setting: 10 seconds between its own emergency shutdown request and a forced power-off.
- **The internal disk is set read-only earlier,** before the device manager starts, which closes the short gap that 0.3 had.
- **Bluetooth** service and tools are included (`bluez`, `bluez-utils`), plus `usbutils`. These three packages are the only additions.
- **Touchpad:** tap to click and natural scrolling are on by default. You can change both in System Settings.
- **Brightness:** the last level is meant to come back after a restart when files are kept (not confirmed on the laptop).
- **Internal microphones:** the device tree carries two more microphone routes.
- **Android (experimental):** Android starts reliably again after a restart, and its services stay off until you have set it up.
- **Windows programs:** an installed program gets menu entries made from its own shortcuts (not checked by a person on the laptop).
- **First-run help:** the list of `fz-` commands and the data-loss warnings opens once at the first desktop login.
- **Boot menu:** new entries for a self-test and for starting Windows from the internal disk.
- **Self-test tools:** `fz-04-all` runs the whole laptop test without anyone at the keyboard, and `fz-powercheck` reads power, heat
  and disk state. The self-test entry starts nothing by itself unless a test was requested from Windows with `tools/fz-stick-test.ps1`.
- The system calls itself `0.4.0-alpha.1 Viper`. Both boot images are new, because of the kernel and the device tree.

## Test results
**On the laptop (2026-12-27, this exact image, one hands-off run of about an hour): no check failed.** The image was written to the
project's test stick unchanged and booted **from its own menu**, the first time for any FroodzOS release. The stick also held a second
partition for kept files, the laptop's own sound firmware, and the test programs. The run used the self-test, recovery and Windows
entries.
- First start: 54 passed, 0 failed. After a restart: 33 passed, 0 failed. Questions for a person were not asked in this run.
- Windows programs: 7-Zip (ARM64 and x64) and SumatraPDF (ARM64) installed, started, and still started after the restart. You supply
  these programs; they are not part of the image.
- Android: F-Droid and Fossify Notes installed and opened, and opened again after the restart with their data still there. DNS and
  HTTPS worked inside Android.
- 45 minutes of full load on all cores with the charger connected: highest temperature **90.7 C** (test limit 95 C). The heat
  protection held the processor below full speed in 97 % of the samples, at 2.19 GHz of 2.96 GHz at the lowest. This does not show
  full-speed behaviour.
- Recovery text console: passed. The laptop returned to Windows by itself.
- Wi-Fi connected on 2.4 GHz and downloaded at 1.8 MB/s, with no disconnect.

**On the laptop with earlier 0.4 candidates (not repeated on this build):** 5 GHz Wi-Fi; the owner's answers of 2026-12-13, all yes,
for touchpad, brightness keys, volume and mute keys, microphone level, headphone jack, Bluetooth pairing, camera picture and video
picture. The full record of all eight candidates is `docs/releases/CANDIDATES-0.4.md`.

**Repository:** 1,150 unit tests run at the tagged commit, OK (18 skipped).

**In the emulator (QEMU, this exact image with a test copy of the menu; no hardware evidence):** the plain desktop, "with sound
setup", "keep files" and fallback entries booted. The two sound entries reported only the expected failure of the sound set-up,
because the emulator has no laptop firmware. Installing programs, powering off and restoring them at the next boot passed. An
emulated internal disk stayed read-only and refused writes.

## Supported, not supported, experimental
The declared scope is `docs/releases/SUPPORT-MATRIX-0.4.md`. For Windows programs the claim is limited to the two pinned 7-Zip
programs.

**Not supported:** external displays, HDMI and USB-C; GPU acceleration; DirectX, Vulkan and anti-cheat; a Windows virtual machine;
suspend and resume; hibernation; fan control; fingerprint reader, sensors, Bluetooth audio; three-finger touchpad gestures;
installing to the internal disk; any other board or laptop; in-place update; the Hermes workstation integration.

**Experimental (shipped, no claim of working):**
- Any other Windows program, including 32-bit x86 programs; x86 and x64 programs are emulated.
- Android through Waydroid: slow, no Google Play, ARM64 apps only, no camera or video claim. The Android image is not included; it is
  downloaded at your request.
- Microsoft 365 as web apps (internet and a Microsoft account needed). A desktop Microsoft Office through Wine is not supported.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, and the record mode.

## Known problems
- **The desktop user can become root without a password** (the system logs in by itself; user `live`, password `live`). A program
  you run directly, not through `fz-wine-run`, can therefore change the whole system and clear the internal disk's read-only flag.
  Run only software you trust.
- **The forced emergency power-off has never been tested,** neither the kernel's nor the 105 C clean power-off. There is no fan
  control and no fan speed reading; the laptop's firmware controls the fan. Processor sensors have only a 115 C critical limit in the
  kernel, so the heat protection service matters.
- **The internal-disk protection guards against accidents, not attacks.** It covers `nvme*` devices only; an NVMe disk in a USB case
  is not covered. Keep a backup of anything important on the internal disk.
- **The sandbox around Windows programs is containment, not a guarantee.** The network is open by default
  (`fz-wine-run --no-network` turns it off), and the display and sound servers are shared with the program. Software kept outside
  the home folder stays visible to the program, read-only.
- The shared Windows files in the image belong to the desktop user: a program you run **outside** `fz-wine-run` could change them
  until the next restart. A program that shares them can run once at a time.
- **A web sign-in stays on the stick.** On a boot that keeps files, the browser profile is kept on the unencrypted partition, and
  whoever holds the stick can use it. Sign out before you lend or lose the stick.
- **KDE Wallet is switched off**, so passwords saved in the browser are not protected by encryption, and the persistent partition is
  not encrypted either.
- **Left and right speakers are reversed on some boots** (cause unknown). `fz-swap-lr` swaps them. Sound output was not re-tested.
- The boot loader and kernel are unsigned: **Secure Boot must be off.** An encrypted (BitLocker) Windows partition cannot be read.
- Installing Arch packages into a running live system is a partial upgrade: safe for self-contained programs, not for anything that
  replaces libraries the desktop uses.
- RAR is extract-only. A memory-bandwidth monitor driver (`bwmon`) fails to load its table.
- Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- **No in-place update.** A newer release is installed by writing its image to the stick again, which replaces the partition table,
  including the persistent partition. Copy your files off first. The recovery entry is a text console on the same system.

## What was not done for this release
- The plain desktop, "with sound setup", "keep files" and fallback entries were not booted on the laptop with this build.
- A Flatpak app across a restart was not repeated (last shown on `0.2.0-alpha.1`).
- Gate 1 of `docs/releases/POLICY.md` (the two-stage source review written for the Hermes workstation track) was not run. Hermes is not
  part of 0.4.
- Two rights points stay open in `RIGHTS-REVIEW.md`: the trademark and artwork terms of Helium, and independent certification of the
  Helium signing key. The owner released this alpha with both open. The other open points listed there are unchanged from 0.3.

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.4.0-alpha.1-viper-arm64-83n3.img.zst` (raw image about 1.7 GB).
3. Write the raw image to a USB stick with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher). Use at least 4 GB, more if you
   want to keep files. **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). Default account: user `live`, password `live`.

## Keeping your files and apps
Without this, the live system keeps nothing after power off.
1. Create a second partition on the stick: ext4, label `FROODZ_PERSIST` (16 GB or more if you want Android).
2. Boot **"keep files, with sound (needs FROODZ_PERSIST)"**.
3. Install apps with `fz-app` (`fz-app appimage FILE` for an AppImage) so that they are recorded and restored. Do not pull the stick
   while `fz-app` is running.

Details: `docs/PERSISTENT-APPS.md`.

## What you need for sound
Windows must still be installed on the internal disk with the Qualcomm audio driver, and not encrypted with BitLocker. Boot an entry
with sound: the sound card appears by itself about a minute and a half after power-on. Or run `sudo fz-sound-setup` in Konsole. Test it
with the speaker test in System Settings. Fallback: a `FroodzOS-firmware` folder on the stick (see `FIRMWARE.md`).

## Firmware, legal, source
No firmware extracted from Windows and no Android image are included; the sound set-up copies firmware that is already on your own
Windows partition (or that you supply) into memory only (`FIRMWARE.md`), and `fz-waydroid init` downloads the Android image from the
Waydroid project at your request. Based on unmodified Arch Linux ARM packages plus one self-built kernel, a self-built Wine 11.16 with
the FEX-Emu DLLs (Hangover; LGPL-2.1-or-later and MIT; recipe in `builder/public-image/build-wine.sh`) with the shared Windows base
generated from it, and the unmodified Helium (GPL-3.0) release. Not affiliated with Arch Linux, Arch Linux ARM, CachyOS, Mozilla,
VideoLAN, Qualcomm, Lenovo, Microsoft (Windows, Office, Word, Excel, PowerPoint, OneNote, Outlook, Teams and OneDrive are Microsoft
trademarks; menu entries only name what they open), Google, Canonical, the Waydroid project, F-Droid, Fossify, SumatraPDF, the 7-Zip
project or Helium. Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code is GPL-2.0-or-later. Source:
this repository at the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review notes and open points:
`RIGHTS-REVIEW.md`.

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose.
