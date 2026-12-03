# FroodzOS 0.2 Chaffee — ARM64 Alpha (`0.2.0-alpha.2`, Lenovo 83N3 only)

**A security update of the alpha, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not
boot on other machines. It is a live system that runs from a USB stick. The internal disk is visible to it, **read-only**; nothing in
this image writes to it. It follows `0.2.0-alpha.1` and keeps its declared scope. Build id `chaffee-public-alpha-20261203.1`.

> **⚠️ Security warning (added 2026-12-03): "keep files" trusts any drive labelled `FROODZ_PERSIST`.**
>
> The "keep files" boot entry (and the option `fz_persist=1`) takes a partition with that label from **any attached drive** and
> trusts what is on it, including the home folder it brings. A drive that someone else prepared could therefore run programs with
> administrator rights. Before starting that entry, unplug every drive you did not prepare yourself, and do not boot a FroodzOS
> stick that has been in someone else's hands. A fix is planned with the basic security work for 0.9 to 1.0.

## Security fix: use this release to run Windows programs
In `0.1.0-dev.12` through `0.2.0-alpha.1`, the sandbox that `fz-wine-run` puts around a Windows program did not contain it. Such a
program could:
- read the files kept across reboots (on a boot that keeps files);
- see the whole home folder, if the program file lay directly in it;
- connect to the desktop session's message bus (D-Bus);
- cause the launcher to write to files outside the sandbox.

All four are closed in this release. If you ran a Windows program you do not trust on an earlier release, treat the files kept on that
stick, including passwords saved in the browser, as possibly read.

**The sandbox is still containment, not a guarantee.** The network is open by default (`fz-wine-run --no-network` turns it off), the
display and sound servers are shared with the program, and the system's own read-only files stay readable. Run only programs you trust.

## What else changes
- A Windows program now sees only its own folder and its private Windows folder. **Other drives and USB sticks are no longer visible**
  to it, and a program lying directly in your home folder or in `/tmp` is given as that single file: put a program that needs other
  files into its own folder.
- Installers now install into `Program Files`, and settings a program writes to the Windows registry are kept. A program that an
  installer starts is no longer cut off.
- The first start of a program on this release sets up its Windows folder again, also for programs used on an earlier release.
- **Starting a Windows program is slower.** In a builder container on this laptop's processor, a program's first start took about 24 s
  instead of about 13 s, and later starts about 4 s instead of about 1 s. On the laptop itself, running from the stick, the first
  starts took 33 s (ARM64) and 56 s (x64); the old launcher was not timed there.
- `fz-accept` no longer plays the spoken sound test, and a default run asks no questions.
- The system calls itself `0.2.0-alpha.2 Chaffee`. Kernel, boot images, boot loader and the 764 packages are unchanged since
  `0.2.0-alpha.1`; by file content the system differs from it only in `fz-wine-run`, `fz-accept`, the version name and two linker caches.

## Test results
**On the laptop (owner, 2026-12-03, this release's root file system and boot image).** The laptop was started from the project's test
stick with its own test menu. It was **not** started from a freshly written copy of the downloadable image. This was a short check of
what changed, **not** the full acceptance test:
- a small ARM64 and a small x64 Windows test program ran;
- a probe started with the launcher's own sandbox command could not reach the session D-Bus, and could not read a test file in the
  home folder or its kept copy;
- 7-Zip for ARM64 installed, and its window opened (confirmed by the owner);
- the boot log shows no failed service and no crash.

**Not repeated on the laptop for this build:** everything else. Desktop, input, Wi-Fi, sound, battery, shutdown, persistence and Open
Anything rest on the laptop tests of `0.2.0-alpha.1` and earlier (see its release notes).

**In the emulator (QEMU, this exact image with a test copy of the menu; no hardware evidence):** the install, power off, boot and
restore cycle, both feature runs, and the "keep files", fallback and recovery entries passed.

**In a builder container on this laptop's processor (not a hardware test of the system):** the four leaks above and a command planted
in a program's Windows registry stayed inside the sandbox; the ARM64, x64 and x86 installers and the x64 `.msi` of 7-Zip installed and
the installed program ran.

## Supported, not supported, experimental
The declared scope is unchanged: `docs/releases/SUPPORT-MATRIX-0.2.md`.

**Not supported:** external displays, HDMI and USB-C; GPU acceleration; suspend and resume; hibernation; camera, microphone array,
fingerprint reader, sensors, Bluetooth audio; installing to the internal disk; any other board or laptop; in-place update; the Hermes
workstation integration.

**Experimental (shipped, no claim of working):**
- Windows programs through Wine and FEX: nothing that needs DirectX 3D, Vulkan or anti-cheat; x86 and x64 programs are emulated and
  slow. On the laptop only the programs listed above have run.
- Microsoft 365 as web apps (internet and a Microsoft account needed). Office documents have no local viewer or editor.
- Waydroid: slow, no Google Play, ARM64 Android apps only, needs the persistent partition and several GB of memory.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, and the record mode.

## Known problems
- **The desktop user can become root without a password** (the system logs in by itself; user `live`, password `live`). A program
  you run directly, not through `fz-wine-run`, can therefore change the whole system and clear the internal disk's read-only flag.
  Run only software you trust.
- Each Windows program file gets its own Windows folder of about 950 MB, and no menu entry is made for an installed program.
- **Left and right speakers are reversed on some boots** (seen on 1 of 5 recorded boots; cause unknown). `fz-swap-lr` swaps them.
- `speaker-test` run from a terminal made no sound on the laptop on 2026-12-02, while the speaker test in System Settings worked. Use
  System Settings to test sound.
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
- The full acceptance test (`fz-accept`, both boots) was not run on the laptop for this build.
- Two rights points stay open in `RIGHTS-REVIEW.md`: the trademark and artwork terms of Helium, and independent certification of the
  Helium signing key.

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.2.0-alpha.2-chaffee-arm64-83n3.img.zst` (raw image about 1.7 GB).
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
the Waydroid project, the 7-Zip project or Helium. Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code
is GPL-2.0-or-later. Source: this repository at the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review
notes and open points: `RIGHTS-REVIEW.md`.

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose.
