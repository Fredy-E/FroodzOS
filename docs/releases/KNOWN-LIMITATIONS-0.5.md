# Known limitations of FroodzOS 0.5 Raptor (Lenovo 83N3 only) — DRAFT

**Draft of 2026-12-04. Not accepted by the owner; no 0.5 image or release exists.** This is the
limitations page the plan says the beta must publish with its support matrix. It describes what a
0.5 beta would have to state, not what has been established. Rows that depend on 0.4 remain
unqualified because no 0.5 candidate exists (0.4 was released on 2026-12-27).

## Hardware and graphics

- **No GPU acceleration.** The public image uses software rendering. GPU test A is an optional
  private side track only; it is not staged, not booted and not release evidence.
- **No external display and no USB-C DisplayPort.** HDMI/eDP is not supported.
- **No suspend or hibernation, and no Wi-Fi after resume.** Suspend stays disabled.
- **Fan control only on the 83N3.** There the firmware left the fan at 0 RPM under full load, so a FroodzOS service
  drives it (`docs/FAN.md`; switch off with `fz_fan=0`). Its watchdog and fail-safes are not proven on the laptop. CPU/cpuss thermal zones have only a 115 C critical trip, no Linux passive
  trip and no cooling map. The userspace thermal guard and the 115 C critical trip are the
  backstops. The 0.4 candidate c1 kernel has the 10 s emergency power-off delay (`10000` ms); a
  forced power-off was not exercised. No 0.5 kernel exists.
- **No fingerprint reader, sensors, Bluetooth audio or camera privacy switch.**

## Installation, updates and recovery

- **Live USB only; no installer.** Installing to the internal disk is not supported. Another
  board or laptop is not supported.
- **No in-place update.** Writing a newer image erases `FROODZ_PERSIST`. Copy files off the stick
  first. A backup and a restore check are required before writing a candidate.
- **The persistent partition is unencrypted.** Saved browser passwords are not protected by KDE
  Wallet. The "keep files" entry uses only a `FROODZ_PERSIST` partition on the stick the system
  started from, and trusts that partition completely. Released 0.4 and older images trust any drive
  with this label.
- **Secure Boot must be off.**
- **The internal-disk guard is data safety, not a security boundary.** It makes `nvme*` disks and
  partitions read-only before udev, but a root program can clear the flag. Only `nvme*` devices are
  covered: an NVMe disk in a USB enclosure appears as `sd*` and is not. The USB stick stays
  writable.

## Windows programs

- **Only the declared Windows set is a claim.** The target is 7-Zip ARM64, 7-Zip x64, Notepad++
  ARM64 and SumatraPDF ARM64; the minimum is the 7-Zip pair plus one native ARM64 app. The
  7-Zip pair and SumatraPDF have laptop evidence, on 0.4 candidate c6 (2026-12-26: installed,
  started and still started after a restart). Notepad++ is untested. VLC ARM64 and LibreOffice ARM64 are experimental, not part of the beta pass/fail set.
- **The sandbox is containment, not a guarantee.** A program run with `fz-wine-run` should not read
  the user's home folder, but the Flatpak, pacman and Nix trees remain visible to it, read-only,
  through `/var` and `/nix`. The network is open by default (`fz-wine-run --no-network` turns it
  off), and the display and sound servers are shared with the program.
- **Excluded Windows software:** 32-bit x86 programs, DirectX 3D, Vulkan, DXVK/VKD3D, anti-cheat,
  DRM, MSIX/Store apps, desktop Microsoft 365, .NET/WebView2-dependent programs, Cygwin/MSYS2 and
  kernel drivers.
- **No desktop Microsoft 365.** Only Outlook and Teams web are the documented Linux cases in the
  plan; Word, Excel and PowerPoint web are not claimed. The 0.3 web result is carried, not
  re-tested. Signing in to Microsoft 365 has not been tried on the laptop in this repository's
  evidence.
- **No installer is redistributed.** The owner supplies the Windows installers on the stick.

## Android

- **Android is software-rendered and slow.** It uses Android 13 (LineageOS 20, VANILLA) through
  Waydroid 1.6.3. The Android image is a user download and is never shipped.
- **ARM64 only; no Google Play/GApps.** The expected image is `arm64_only`; it has known
  missing-OMX/media defects. Software video can fail to allocate YV12, so video, camera and media
  are not supported or claimed. Android 32-bit apps are not supported.
- **Only one FOSS app is proposed as the lifecycle test.** F-Droid plus one FOSS app must install,
  launch, reach DNS/HTTPS and keep data across a reboot before Android is a beta claim. That
  lifecycle passed for the first time on 0.4 candidate c8 (2026-12-27); the beta candidate must repeat it. Before that, on c5 (2026-12-23) the check itself failed, on c6 (2026-12-26)
  Android stopped at once because its binder devices were missing (fixed in c7), and on c7
  (2026-12-27) Android started with working DNS and HTTPS but the check could not open the apps
  (fixed in c8, see [ANDROID-0.5.md](../ANDROID-0.5.md)). On images before c7, run `sudo fz-waydroid check`
  once after every start, before opening Android. Earlier laptop results show that Android booted and displayed a window.
- **Storage and data locations.** The extracted images are about 2.3 GB; 16 GB of persistence is
  recommended and 8 GB is the absolute minimum. Images live under `/var/lib/waydroid`; app data
  lives under `~/.local/share/waydroid/data`. A hard power cut can corrupt Android data; stop the
  session and container cleanly before poweroff.
- **No video, camera, sensors, 3D, Google Play or 32-bit Android claim.**

## Network, power and battery

- **5 GHz was reached on 2026-12-14** (candidate c3: 5240 MHz, channel 48, -57 dBm, downloads
  worked, 0 disconnects); the beta candidate must repeat it. **2.4 GHz was reached on
  2026-12-18** (candidate c4: 2457 MHz, channel 10, -69 and -63 dBm, 104 MBit/s, downloads 1.9 and
  2.4 MB/s, 0 disconnects) after limiting the stick's saved profile to 2.4 GHz for the test; the
  beta candidate must repeat it. The stick joins its own saved network, so a band test needs
  that saved profile limited to the band. The per-band count was refused ("not permitted") on c3
  and now reads cached results (c4); it showed 7 and 6 access points on 2.4 GHz in this run.
- **USB Ethernet is claimed only if the owner supplies an adapter.** Otherwise it is out, not a
  failure.
- **The 45-minute all-core load passed five times, on 0.4 candidates: c3 (2026-12-14, maximum
  90.0 C), c5 (2026-12-18, maximum 91.5 C, and 2026-12-23, maximum 90.7 C), c6 (2026-12-26,
  maximum 90.7 C) and c8 (2026-12-27, maximum 90.7 C).** The thermal guard
  capped the CPU in 94 %, 98 %, 96 %, 96 % and 97 % of the samples (lowest cap reached 2.38, 1.44, 2.19,
  2.19 and 2.19 GHz of 2.96), so the load did not show
  full-speed behaviour. With the FroodzOS fan control the 0.5 test image d10 reached 83.6 C at most in 45 minutes
  (2026-12-31; capped in 88 % of the samples, lowest cap 2.61 GHz). The beta candidate must pass it again. A load that
  reaches 95 C is a failed check. The beta is not a beta if the load fails.
- **Battery life and charge limiting are not characterised.**
- **The left/right speaker swap remains on some boots.** `fz-swap-lr` swaps it back. Sound output
  is not re-tested.
- **The fan is heard more than in 0.4.** The firmware kept it off; the service runs it at about 3,100 RPM under full load.

## Input and desktop

- **Touchpad gestures, volume keys and brightness persistence** are claims only if the 0.4 input
  work passes. Only pointer/click and brightness-key behaviour are carried from
  earlier laptop evidence; three-finger gestures are not implemented. The 0.4 B1 human questions
  were answered yes on 0.4 candidate c2 (2026-12-13); they are 0.4 evidence only and not a 0.5
  claim until the 0.5 candidate repeats them. Brightness persistence across a restart was never
  asked.
- **The fallback touchpad entry is used only if the primary pad fails.** Not every menu entry is
  booted on every release.
- **No guarantee that installed Windows programs appear in the menu** until the 0.5 menu work is
  merged and run on the laptop.
- **Nobody has confirmed seeing the first-run help.** It is in the 0.4 candidates since c2, and the
  laptop journal shows it starting at the desktop login (c2, 2026-12-13; it kept running until the
  restart about three minutes later). No person has confirmed the window or its text.

## Diagnostics and evidence

- **One command per boot is the evidence model.** B1-B3 reports must name the board, the evidence
  class and every check. There are no separate 0.5 boot wrappers: the 0.5 run uses
  `fz-04-all --gate05 --android --recovery`, which runs `fz-04-boot1`, `fz-04-boot2`, `fz-05-load`,
  the Android check and `fz-04-recovery`. All except the Android check have passed on the laptop on
  0.4 candidates; none is in a release.
- **Emulator results are never hardware evidence.** A QEMU pass does not establish a radio, a
  thermal response, a camera, a microphone, a jack or a touchpad gesture.
- **A skipped required human check is INCOMPLETE, never PASS.**

## Security

- **Any program you run can become administrator without a password**, as in 0.4 (user `live`,
  password `live`). A password of your own is planned for 0.9.
- **Unencrypted persistence.** Whoever holds the stick can read it. Encryption stays in the plan for
  0.9-1.0.
- **Released 0.4 and older images** also have no firewall and trust any drive labelled
  `FROODZ_PERSIST`. 0.5 fixes both; on the laptop both came up, their refusals are not tested there.
