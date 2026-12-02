# FroodzOS 0.2 Chaffee — ARM64 Alpha (`0.2.0-alpha.1`, Lenovo 83N3 only)

**An alpha, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on other
machines. It is a live system that runs from a USB stick. The internal disk is visible to it, **read-only**; nothing in this image
writes to it. It follows `0.1.0-alpha.1`. Build id `chaffee-public-alpha-20261202.1`.

0.2 is the "repeatable persistent live workspace" step: your files, settings, installed apps and added AppImages come back after a
reboot, and the image's menu now has an entry that switches this on. It does not mean the system is ready for daily use or for data
you cannot lose.

## What this alpha supports (declared scope: `docs/releases/SUPPORT-MATRIX-0.2.md`)
- Everything in the 0.1 scope: boot from the USB stick to the Plasma desktop (software rendering) with the internal disk read-only,
  keyboard, touchpad, brightness, Wi-Fi, battery and temperatures, the built-in speakers through a boot entry with sound setup, and a
  clean normal shutdown.
- **Repeatable persistent boot** from the new entry "keep files, with sound": home folder, KDE and application settings kept in it,
  and saved Wi-Fi networks.
- **Installed apps survive a reboot:** Arch packages and Flatpak apps installed with `fz-app`.
- **Added tools survive a reboot:** a program added as an AppImage with `fz-app appimage` stays, runs and keeps its menu entry.
- **Open Anything:** the Dolphin right-click entry and the launcher open a file in its viewer, or show a notification for a kind they
  only explain. `fz-open` never executes the file itself.
- Ark, Okular, Gwenview, Kate and VLC for archives, documents, images, text and media (layout fidelity and codec coverage were not
  measured).

## What is new since 0.1.0-alpha.1
- Two new menu entries: **"keep files, with sound (needs FROODZ_PERSIST)"** (no more editing the boot line by hand) and
  **"recovery - text console, nothing saved"**. Menu titles are shorter.
- `fz-open`: a refused or explained file now shows a desktop notification; before, a click showed nothing.
- `fz-accept`: tests that an AppImage survives the reboot, asks about Open Anything, no longer counts the missing external display as
  a failure, and records the state of the two speaker amplifiers.
- The system calls itself `0.2.0-alpha.1 Chaffee`.
- Kernel, boot images and the package set are unchanged since `0.1.0-alpha.1`.

## Test results
**On the laptop (owner, 2026-12-02, this release's root file system and boot image).** The laptop was started from the project's test
stick with its own test menu (sound setup, persistence and full logging switched on). It was **not** started from a freshly written
copy of the downloadable image, and the release image's own menu entries were not booted on the laptop.
- First boot: 29 checks passed, 1 failed, 5 skipped, so the tool printed the verdict **FAIL**. The one failure is the Open Anything
  question; the log shows that Dolphin was not used while it was asked.
- Second boot: 21 checks passed, none failed (**PASS**): the home folder, `htop`, a Flatpak Calculator and the test AppImage came
  back, the AppImage still ran, and the previous shutdown had left the stick clean.
- Third boot: "Open with Open Anything" opened a text file in KWrite and showed a notification for a `.deb` file (owner report; the
  log shows both).
- Sound: the owner reported that the speaker test in System Settings works.

**Not repeated on this build** (confirmed on earlier builds only): the desktop, touchpad and brightness questions, and which speaker
is left and which is right.

**In the emulator (QEMU, this exact image with a test copy of the menu; no hardware evidence):** the install, power off, boot and
restore cycle, both feature runs, and the "keep files", fallback and recovery entries passed. On a machine that is not the 83N3 the
sound set-up refuses to run, which leaves one failed service in the "keep files" run, as intended.

**Not tested on the laptop:** the Nix and Debian add-ons, the COSMIC session, any real Windows program, signing in to Microsoft 365,
Waydroid on this build, VLC playing a file, the fallback and recovery entries, a real power cut.

## Not supported in this alpha
- **External displays, HDMI and USB-C.** The display driver is switched off; the picture on the built-in panel comes from the
  firmware's frame buffer.
- **GPU acceleration.** The desktop and Android use software rendering.
- **Suspend and resume** (disabled; the Wi-Fi chip does not recover from it).
- Camera, microphone array, fingerprint reader, sensors, Bluetooth audio, hibernation.
- Installing to the internal disk; any other board or laptop; in-place update from 0.1; the Hermes workstation integration.

## Experimental (shipped, no claim of working)
- Windows programs through Wine and FEX: nothing that needs DirectX 3D, Vulkan or anti-cheat; x86 and x64 programs are emulated and
  slow.
- Microsoft 365 as web apps (internet and a Microsoft account needed). Office documents have no local viewer or editor.
- Waydroid: slow, no Google Play, ARM64 Android apps only, needs the persistent partition and several GB of memory. The window can
  need `sudo waydroid prop set persist.waydroid.multi_windows true`.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, and the record mode.

## Known problems
- **Left and right speakers are reversed on some boots** (seen on 1 of 5 recorded boots; cause unknown). `fz-swap-lr` swaps them.
- `speaker-test` run from a terminal made no sound on the laptop on 2026-12-02, while the speaker test in System Settings worked. Use
  System Settings to test sound. The cause was not investigated.
- The `fz-accept` in this image still plays the old spoken test and asks about sound and Open Anything. Skip the sound question with
  `s` if it stays silent; later source removes it.
- The boot loader and kernel are unsigned: **Secure Boot must be off.**
- The internal disk is set read-only by a rule when it appears, so there is a fraction of a second before that applies. Keep a backup
  of anything important on it.
- An encrypted (BitLocker) Windows partition cannot be read.
- **KDE Wallet is switched off**, so passwords saved in the browser are not protected by encryption, and the persistent partition is
  not encrypted either.
- Reinstalling Arch packages into a running live system is a partial upgrade: safe for self-contained programs, not for anything that
  replaces libraries the desktop uses.
- Settings that a program keeps outside the home folder are not preserved.
- RAR is extract-only. A memory-bandwidth monitor driver (`bwmon`) fails to load its table.
- Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- **No in-place update.** A newer release is installed by writing its image to the stick again, which replaces the partition table,
  including the persistent partition. Copy your files off first.

## What was not done for this release
- Gate 1 of `docs/releases/POLICY.md` (the two-stage source review written for the Hermes workstation track) was not run. Hermes is not
  part of 0.2, and the owner released the alpha without it.
- Two rights points stay open in `RIGHTS-REVIEW.md`: the trademark and artwork terms of Helium, and independent certification of the
  Helium signing key.

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.2.0-alpha.1-chaffee-arm64-83n3.img.zst` (raw image about 1.7 GB).
3. Write the raw image to a USB stick with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher). Use at least 4 GB, more if you
   want to keep files. **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). Entries: the plain image, "with sound setup", "keep files, with sound", a
   fallback with the user-space touchpad driver, a text-console recovery entry, and the firmware boot menu. Default account: user
   `live`, password `live`.

## Keeping your files and apps
Without this, the live system keeps nothing after power off.
1. Create a second partition on the stick: ext4, label `FROODZ_PERSIST`.
2. Boot **"keep files, with sound (needs FROODZ_PERSIST)"**.
3. Install apps with `fz-app` (`fz-app appimage FILE` for an AppImage) so that they are recorded and restored. Do not pull the stick
   while `fz-app` is running.

Details: `docs/PERSISTENT-APPS.md`.

## What you need for sound
Windows must still be installed on the internal disk with the Qualcomm audio driver, and not encrypted with BitLocker. Boot an entry
with sound: the sound card appears by itself about a minute and a half after power-on. Or run `sudo fz-sound-setup` in Konsole. Test it
with the speaker test in System Settings. Fallback: a `FroodzOS-firmware` folder on the stick (see `FIRMWARE.md`).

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
