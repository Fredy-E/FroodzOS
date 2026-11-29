# FroodzOS 0.1.0-dev.12 "Maverick" — Windows programs (experimental) and Microsoft 365 as web apps (Lenovo 83N3 only)

**Early development image, for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on
other machines. Use it from a USB stick. The internal disk is visible to the live system, **read-only**; nothing in this image writes to it. It follows `0.1.0-dev.11`.
Build id `maverick-public-dev-20261129.2`.

## What is new since 0.1.0-dev.11
- **A hybrid way to run Windows programs (experimental).** `fz-wine-run` looks at what a Windows file really is and picks a layer instead of forcing everything into Wine: a Windows ARM64 program runs natively on **Wine 11.16** (a Hangover build, installed in `/opt/wine`); an x64 program runs on the same Wine through the **FEX-Emu** x64 DLL (`libarm64ecfex.dll`); an x86 (32-bit) program through `libwow64fex.dll`; an installer named like Office or Teams is sent to the web apps below instead of failing in Wine; an `.apk` goes to Waydroid. Every program gets its own Wine prefix and runs inside a bubblewrap sandbox (home hidden, only that prefix and the program's folder visible); it refuses to run as root, asks before running anything from a Downloads folder, and leaves a log in `~/.local/state/fz-wine/logs`. There is no `binfmt_misc` rule, so a Windows file is never started by accident. Start it from the file manager ("Open with Windows program") or in Konsole: `fz-wine-run --explain program.exe` shows which layer would run it, `fz-wine-run --confirm program.exe` runs it.
- **Microsoft 365 as web apps.** Seven menu entries (Word, Excel, PowerPoint, OneNote, Outlook, Teams, OneDrive, each marked "(web)") open the Microsoft 365 web apps in their own window (`fz-webapp`, the Helium browser in app mode with its own profile). This is as native as Office and Teams get on an ARM64 Linux laptop: Microsoft ships no Office or Teams for Linux, Edge has no Linux ARM64 build, and Office 365 and Teams do not run reliably under Wine. You sign in with your own Microsoft account; nothing from Microsoft is in the image.
- **Optional extras on request (`fz-addon`, needs internet).** `sudo fz-addon install cosmic` (the COSMIC desktop as a second login session, software rendering), `debian` (a Debian arm64 container for vendor `.deb` programs), `nix`, `distrobox`. Nothing is installed by default; on the live system the files live in memory unless you have a persistent partition.
- **Two record fixes from the first dev.11 laptop logs:** the record-kernel unit can no longer fail when `printk_devkmsg` is locked, and the UI-capture service treats SIGTERM as a normal stop and drops the Qt frame debug lines.
- The image grew by about 1.0 GB (Wine and the FEX DLLs); the package set from Arch Linux ARM is unchanged. Version strings `0.1.0-dev.12`; the boot images are unchanged.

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
**Emulator (QEMU, see `maverick-public-dev-20261129.2.json`):** this image boots to the multi-user target; `/opt/wine/bin/wine --version` reports 11.16 (Hangover); no Windows file type is registered with `binfmt_misc`; the router names Wine native for an ARM64 test program; an ARM64 test program and an x64 test program (through FEX) run inside the sandbox and their exit codes come back; `fz-webapp --list` names the eight Microsoft 365 apps. In the builder an x86 test program also ran. All other checks of dev.11 (login, no Firefox or Arch logos, recorder running, internal disk read-only, Waydroid tools) still pass. Record mode (balanced) was run in the emulator on the previous root (r24); the record services are unchanged in this image.
**Tested on the laptop:** nothing of this exact image and none of the Windows features. The two record fixes were tested on the laptop in a stick-only build (root r24, the same record files; owner, 2026-11-29): the balanced record entry started in 25.9 s (the loud entry needed 2 min 22 s) and stopped in 2 s, terminal commands were recorded with the password masked, and no record unit failed. The previous release (dev.11) booted fine on the laptop with the dev.10 record entry (owner, 2026-11-28).
**Not tested at all:** any real Windows program (Notepad++, 7-Zip and similar are the first candidates; games, Office and Teams are not expected to work), signing in to Microsoft 365 in the app windows, `fz-addon install` of any extra, COSMIC on this laptop, the idle Wi-Fi check over 15 minutes, a real power cut.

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
- **Windows programs are experimental.** Only ARM64 and x64/x86 programs without DirectX 3D, Vulkan or anti-cheat have any chance; the CPU is emulated for x86 and x64 (slow), there is no GPU acceleration, and Office 365 and Teams are not expected to run (use the web apps). A Windows KVM virtual machine is not possible: the laptop starts Linux under the Gunyah hypervisor at EL1 (`HYP mode not available`). QEMU is not in this build. Boot loader and kernel are unsigned: **Secure Boot must be off.**

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.1.0-dev.12-maverick-arm64-83n3.img.zst` (raw image about 2.1 GB).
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
