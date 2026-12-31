# Support scope of the 0.5 Raptor beta (Lenovo 83N3 only) — DRAFT

**Draft of 2026-12-04. Not accepted by the owner; no 0.5 image or release exists.** `POLICY.md`
asks every release to name its declared scope and to qualify only that. The Beta label is used
only if every core row in [BETA-CRITERIA.md](BETA-CRITERIA.md) passes; otherwise 0.5 stays an
alpha. This document proposes a contract; it is not evidence.

## Status key

| Label | Meaning |
|---|---|
| **carried (main)** | Laptop evidence exists in this repository's current docs from an earlier image. It was not repeated on a 0.5 candidate and is not a 0.5 result. |
| **code only (in main, unreleased)** | The code is merged into this repository's main branch but is in no released image. Unit tests may exist; no 0.5 image contains it. |
| **emulator only** | A result from QEMU. It is never hardware evidence. |
| **laptop (0.5)** | A result from the exact 0.5 candidate on the Lenovo 83N3. None exists. |
| **planned** | No 0.5 code or test exists; the row is a proposal only. |
| **unproven** | The mechanism itself is not established, even if related code exists. |

No 0.5 build record, recipe, manifest or image is present. The only `fz-05-*` tool in main is
`fz-05-load`. The separate `fz-05-boot1`, `fz-05-boot2` and `fz-05-recovery` wrappers of the plan
are dropped: `fz-04-all --gate05 --android --recovery` already runs every leg (changed 2026-12-23).
No 0.5 candidate has run in the emulator or on the laptop. Combined test builds ran the
thermal guard, power checker, internal-disk service, backlight service, touchpad default and
Android preflight and, once, the 0.4 recovery wrapper in QEMU; those builds are not 0.5 candidates. The emulator and
builder results recorded for the 0.3 release candidate, and the earlier release results, are not
0.5 evidence. Emulator results are never hardware evidence.

## Precondition

0.5 is built on a released 0.4 and its closed safety list. 0.4 was released on
2026-12-27, but every inherited row must pass again on a 0.5 candidate. If a 0.4 safety defect is still open, 0.5
cannot be a beta; it stays an alpha until the defect is fixed or explicitly delimited by the
owner.

## Proposed beta scope after B1-B3

A row becomes a claim only when the 0.5 candidate's B1, B2 or B3 report says so, and only if the
0.4 row it depends on was released. A failed row moves to "out" with the observed reason.

| Area | Proposed claim after B1-B3 | Status today | Evidence / planned check |
|---|---|---|---|
| Declared target | One Lenovo IdeaPad Slim 3 15Q8X10 / 83N3, live USB only | planned; no 0.5 image | B1 identity and board record |
| Desktop and input | The 0.4 input set on the beta base; confirmed input checked automatically, not re-asked unless the input stack changed | planned; 0.4 is released. Earlier laptop evidence exists only for the carried desktop, keyboard, pointer, clicks and brightness keys. Touchpad gestures, volume keys and brightness persistence are unproven or planned. | `libinput`, key checks, B1/B2; no human re-ask unless the stack changes |
| Critical network | Wi-Fi 2.4 GHz and 5 GHz, reconnect and a real download; USB Ethernet only if the owner supplies an adapter | 2.4 GHz was reached on the 0.4 candidate c4 on 2026-12-18 (2457 MHz, channel 10, -63 dBm, downloads 1.9 and 2.4 MB/s, 0 disconnects, by band record, with the stick's saved profile limited to 2.4 GHz for the test); not yet on a 0.5 candidate. 5 GHz was reached on the 0.4 candidate c3 on 2026-12-14 (5240 MHz, channel 48, -57 dBm, downloads worked, 0 disconnects); not yet on a 0.5 candidate. USB Ethernet is unproven and out if no adapter is supplied. | B1 association and download; 5 GHz or explicitly out; wired check or out |
| Critical power and thermal | Battery/AC; a 30-60 minute all-core load below the written limit; fan/thermal response recorded; clean shutdown and recovery | battery readable is carried (main); the 45-minute gate (`fz-05-load`) passed once on the 0.4 candidate c3 on 2026-12-14 (maximum 90.0 C, CPU capped in 94 % of samples) and again on the 0.4 candidate c5 on 2026-12-18 (maximum 91.5 C, capped in 98 %, lowest cap 1440000 kHz) and 2026-12-23 (maximum 90.7 C, capped in 96 %, lowest cap 2188800 kHz) and on c6 on 2026-12-26 (the same three figures) and on c8 on 2026-12-27 (90.7 C, 97 %, 2188800 kHz), but no 0.5 beta candidate has run it. The 0.5 test image d10 stayed at 83.6 C at most in 45 minutes of full load (2026-12-31, processor limit never below 88 %), with the FroodzOS fan control on (about 3,100 RPM) | `fz-05-load` on the beta candidate; B1/B2; 95 C is a fail |
| Persistence | Home, Wi-Fi, settings, installed apps, the declared Windows programs and Android app data survive a reboot | home, Wi-Fi and installed apps are carried (main, 0.2 alpha). The 7-Zip pair and SumatraPDF survived a restart on the 0.4 candidate c6 (2026-12-26). Android app data survived a restart on the 0.4 candidate c8 (2026-12-27). | B2; `windows-survived-*`; Waydroid app and data check |
| Windows set (target four) | 7-Zip ARM64, 7-Zip x64, Notepad++ ARM64 and SumatraPDF ARM64 install, run and survive a restart; at least the 7-Zip pair plus one native ARM64 app must pass | the 7-Zip pair and SumatraPDF ARM64 passed install, start and restart on the 0.4 candidate c6 (2026-12-26); not yet on a 0.5 candidate. Notepad++ is untested. `fz-accept` pins the 7-Zip pair plus SumatraPDF 3.6.1 ARM64 (its installer is optional on the stick). Notepad++ is not pinned. | `windows-install-*`, `windows-run-*`, `windows-survived-*`; hashes from the vendor or computed locally; installer exit 0, 3010 or 1641 |
| Windows containment | A program run with `fz-wine-run` cannot read the user's home folder; `/var` and `/nix` trees remain visible read-only | carried (main): the sandbox probe on `0.2.0-alpha.2` could reach neither the session bus nor the home folder. This is containment, not a guarantee. Menu-generation code is in main but unreleased. | unit tests and a laptop probe; no 0.5 run |
| Android | Android 13 (LineageOS 20, VANILLA) through Waydroid 1.6.3; F-Droid plus one FOSS app installs, launches and keeps data across a reboot; DNS/HTTPS works; software rendering; ARM64 only; no Google Play | Android boot on an earlier image was owner-tested on the laptop (about 16 s, main docs). The F-Droid/app lifecycle, with data persistence, passed on the 0.4 candidate c8 (2026-12-27); not yet on a 0.5 candidate. `fz-waydroid selftest` is code only (in main, unreleased) and unit-tested; it is read-only and does not prove Android boots. `fz-waydroid lifecycle` is in the 0.4 candidates since c2 and unit-tested with a fake `waydroid`; its first laptop run (c5, 2026-12-23) failed before installing anything, through faults in the check that are fixed since; its second (c6, 2026-12-26) failed because Android stopped within a second, its binder devices missing. Android had stopped the same way on c5 on 2026-12-18. That is fixed in c7: Android started in both boots with working DNS and HTTPS (2026-12-27), but the check could not open the two apps, through a fault that is fixed in c8. Expected image: `arm64_only`. | `fz-waydroid selftest`, `fz-waydroid lifecycle`, `getprop`, `waydroid app list`, a screenshot, reboot data check |
| Workflow | Installed Windows programs get menu entries; update/data-loss and partial-upgrade warnings; first-run help; the Waydroid session starts only after an initialised install | menu generation, `fz-help` and the update/partial-upgrade warnings are in the 0.4 candidates, not checked on the laptop by a person; first-run help started at the desktop login on c2 (2026-12-13, journal), but nobody confirmed the window. The Waydroid container starts only when the Android images exist: on c5 (2026-12-18) it started on the keep-files boot and was skipped on the recovery boot, which has no images (journal) | menu check, warning text, B1/B2 |
| Diagnostics | One command per boot writes JSON and text to the stick | `fz-04-all` with `fz-04-boot1`, `fz-04-boot2`, `fz-05-load` and `fz-04-recovery` ran and wrote its reports on 0.4 candidates c3 and c5 (PASS). The `--android` leg ran on c5 (2026-12-23), c6 (2026-12-26) and c7 (2026-12-27) and failed each time, and passed on c8 (2026-12-27), see the Android row. No separate 0.5 wrappers are planned. | B1/B2/B3 reports; no 0.5 image |

## Experimental (shipped only if an image is built, no claim of working)

- VLC ARM64: picture only, no audio judgement. LibreOffice ARM64: a separate manual trial, MSI
  exit 0 or 3010, not a beta claim.
- Any Windows program outside the declared set; 32-bit x86 programs.
- Microsoft 365 web: Outlook and Teams are the documented Linux cases in the plan; Word, Excel and
  PowerPoint web are not claimed; no desktop Office in Wine. The 0.3 result is carried, not
  re-tested.
- Android media, camera, sensors, 3D, video, Google Play and 32-bit apps are not claimed. The
  `arm64_only` image has known missing-OMX/media defects.
- GPU acceleration and external display are **not shipped and not claimed**.
- DXVK/VKD3D, hardware video decode, GApps/Google Play and the Nix/Debian/COSMIC add-ons.

## Not supported

- Suspend, hibernation and Wi-Fi after resume (suspend stays disabled); USB-C DisplayPort,
  external displays and GPU acceleration.
- Fan control on any board but the 83N3; Linux CPU/cpuss passive throttling.
- Fingerprint reader, sensors, Bluetooth audio and the camera privacy switch.
- Installing to the internal disk; in-place update; any other board or laptop.
- Windows VM, DirectX 3D, Vulkan, DXVK/VKD3D, anti-cheat, DRM, MSIX/Store apps, desktop Microsoft
  365 and 32-bit-only programs.
- Android 32-bit apps, Android video/camera/media, Google Play/GApps.
- Encryption of the persistent partition. (The firewall and "keep files" only from the own
  stick are built and came up on the laptop; their refusals still need a laptop check.)
- A password of the user's own: planned for 0.9 (owner, 2026-12-28). Programs can become administrator without a password.
  The internal-disk guard is data safety, not a security boundary.

## Known limits

The beta must publish the limits in [KNOWN-LIMITATIONS-0.5.md](KNOWN-LIMITATIONS-0.5.md). The
short form:

- no GPU, no external display, no USB-C DP and no suspend;
- no in-place update; re-imaging erases `FROODZ_PERSIST`;
- the declared Windows set is the only Windows claim, and the sandbox does not hide `/var` or
  `/nix`;
- Android is software-rendered, ARM64-only and has no Google Play; video, camera and media are
  unsupported;
- 5 GHz and USB Ethernet are claimed only if tested; otherwise the matrix says out;
- the persistent partition is unencrypted and Secure Boot must be off.

## Evidence so far

- No 0.5 laptop evidence, no 0.5 build and no 0.5 candidate emulator run exist. The combined test
  builds are not 0.5 candidates.
- 0.4 is released and its safety list accepted (2026-12-27). That is 0.4 evidence, not 0.5.
- The 0.4 candidates are the rehearsal: c5 (2026-12-18) passed both `fz-accept` stages with the
  pinned 7-Zip pair, the 45-minute load and the recovery check. That is 0.4 evidence, not 0.5.
- USB Ethernet has never run on the laptop. A third Windows app (SumatraPDF)
  passed on the 0.4 candidate c6 (2026-12-26). The F-Droid app lifecycle failed on c5, c6 and c7 and passed on c8 (2026-12-27).
- The GPU test A branch has unit tests only; it is not staged, not booted and is not 0.5 evidence.

## Still open before a 0.5 beta

1. Done for 0.4: released, safety list accepted (2026-12-27). Still needed: no open critical safety or data-loss defect.
2. The owner accepts this matrix, the known-limitations page and the beta thresholds.
3. The declared Windows set is selected, licensed for testing, hash-verified and run on the
   laptop; at least the 7-Zip pair plus one native ARM64 app must pass.
4. F-Droid and one FOSS app install, launch and keep data across a reboot; storage is sized for
   the Android images.
5. 5 GHz and USB Ethernet are tested or explicitly declared out.
6. Rights closure, source offer, signature, the release checks and the owner's authorisation pass.
