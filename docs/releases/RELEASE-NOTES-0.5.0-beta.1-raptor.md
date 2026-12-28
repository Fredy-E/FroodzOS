# FroodzOS 0.5 Raptor — ARM64 Beta (`0.5.0-beta.1`, Lenovo 83N3 only) — DRAFT

> **Draft of 2026-12-11; nothing is built or released.** No 0.5 image, candidate, manifest,
> checksums, signature, tag, emulator run or laptop evidence exists. 0.4 Viper is released
> (2026-12-27), but the gates in [BETA-CRITERIA.md](BETA-CRITERIA.md) need a 0.5 candidate;
> until they pass, 0.5 stays an alpha. Do not publish this file as release notes before the owner has authorised the
> release (`POLICY.md`, gate 6) and every beta gate has passed.

**A beta target for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon
X1-26-100). The name Raptor is selected; the Beta label and `v0.5.0-beta.1` tag are targets, not
results. No 0.5 build exists to boot on this or any other machine.

> **Security warning expected to carry from 0.4: "keep files" trusts any drive labelled
> `FROODZ_PERSIST`.** The "keep files" boot entry (and the option `fz_persist=1`) takes a partition
> with that label from **any attached drive** and trusts what is on it. The owner
> decided on 2026-12-27 that this must be fixed before the beta. It is not built yet, and no 0.5
> image exists to test it. Remove this warning only after the fix has passed on the laptop.

## What 0.5 proposes to change since 0.4

The four items below are **merged into main** and are in the 0.4 candidate images since c2. What ran
on the laptop is stated per item. Nothing here is 0.5 evidence.

- **`fz-05-load`, the 45-minute load gate:** defaults to 45 minutes and an abort at 95 C, refuses
  to start without an online charger or inside a desktop, and writes a `B5-load` report. It reuses
  `fz-powercheck` and changes no thermal, cooling, cpufreq or power setting. Code merged; unit
  tests, plus 45-minute runs on the 0.4 candidates c3 (2026-12-14: PASS, maximum 90.0 C) and c5
  (2026-12-18: PASS, maximum 91.5 C; 2026-12-23: PASS, maximum 90.7 C) and c6 (2026-12-26: PASS,
  maximum 90.7 C); no 0.5 image contains it.
- **SumatraPDF 3.6.1 ARM64, the third pinned Windows app:** `fz-accept` pins the optional
  `SumatraPDF-3.6.1-arm64-install.exe`, installs it with `-install -silent`, checks that its
  window opens and stays open, and checks survival after a restart. On 0.4 candidate c5
  (2026-12-23) it installed, but the start line failed: the check gave the viewer no display. With
  the corrected check it installed, started and still started after a restart on c6 (2026-12-26),
  as did the 7-Zip pair.
- **First-run help:** a KDE autostart entry shows `fz-help` once at the first Plasma login, guarded
  by a per-user marker in the home folder (a RAM-only home shows it again after power-on). Code
  merged with unit tests; it started at the desktop login on 0.4 candidate c2 (2026-12-13,
  journal), but nobody confirmed the window.
- **`fz-waydroid lifecycle`:** a two-phase `--before`/`--after` check that an app installs,
  launches, reaches DNS/HTTPS, is ARM64 and keeps its data across a restart. It downloads nothing
  and refuses Google apps. Its first laptop run (c5, 2026-12-23) failed before installing
  anything, because of faults in the check itself; see [ANDROID-0.5.md](../ANDROID-0.5.md). On
  c6 (2026-12-26) the session started, but Android stopped at once because its binder devices were
  missing. On c7 (2026-12-27), with that fixed, Android started in both boots with working DNS and
  HTTPS, but the check could not open the apps. On c8 (2026-12-27), with that fixed, it passed.

The other 0.5 rows in [BETA-CRITERIA.md](BETA-CRITERIA.md) and
[SUPPORT-MATRIX-0.5.md](SUPPORT-MATRIX-0.5.md) stay planned or carried. The separate 0.5
wrappers named by the plan are dropped; `fz-04-all --gate05 --android --recovery` runs every leg.

## What exists today

| Item | State |
|---|---|
| 0.5 build recipe, image, manifest, checksums, signature, tag | None. No 0.5 build record, recipe, manifest, image or tag exists; there is no candidate. |
| `fz-05-load` | Code merged in main with unit tests. Passed on the 0.4 candidates c3 (2026-12-14, maximum 90.0 C, CPU capped in 94 % of samples) and c5 (2026-12-18, maximum 91.5 C, capped in 98 %; 2026-12-23, maximum 90.7 C, capped in 96 %). No 0.5 image contains it. |
| SumatraPDF pin | Code merged in `fz-accept` with unit tests; in the 0.4 candidates since c2. Installed, started and still started after a restart on the laptop on c6 (2026-12-26). |
| First-run help | Code merged with unit tests; in the 0.4 candidates since c2. Started at the desktop login on c2 (journal, 2026-12-13); the window was not confirmed by a person. |
| `fz-waydroid lifecycle` | Code merged with unit tests against a fake `waydroid`; in the 0.4 candidates since c2. First laptop run on c5 (2026-12-23): FAIL, session not started (fault in the check, fixed after c5). Second run on c6 (2026-12-26): FAIL, Android stopped at once (binder devices missing, fixed in c7). Third run on c7 (2026-12-27): Android started in both boots with DNS and HTTPS, FAIL because the check could not open the apps (fixed in c8). Fourth run on c8 (2026-12-27): PASS. |
| 0.4 Viper | Released on 2026-12-27 as `v0.4.0-alpha.1` with an accepted safety list. |
| 0.5 test command | `fz-04-all --gate05 --android --recovery`. Without `--android` it passed on 0.4 candidates c3 and c5; with it, c5 (2026-12-23), c6 (2026-12-26) and c7 (2026-12-27) failed on the Android row; c8 (2026-12-27) passed with every leg. No separate 0.5 wrappers are planned. |
| Android today | An earlier image booted Android on the laptop (owner test, 2026-11-25, about 16 s, carried). 0.4 candidate c7 started it in both boots (31 s and 34 s) with DNS and HTTPS (2026-12-27). c8 opened F-Droid and Notes in both boots and kept their data across a restart (2026-12-27). |

## Test results

### No 0.5 candidate

No 0.5 candidate has run in the emulator or on the laptop. No B1, B2 or B3 report exists for 0.5.
The four merged changes have unit tests only; emulator and builder results are never hardware
evidence. The 0.4 decision to skip B1's human questions applies to 0.4 only and creates no 0.5
evidence.

### Not proven on hardware

- The 45-minute load on the beta candidate (`fz-05-load` passed on the 0.4 candidates c3, c5, c6 and c8).
- SumatraPDF on the beta candidate (it passed on the 0.4 candidate c6, 2026-12-26).
- A person's confirmation of the first-run help window (it started at login on c2).
- The Android app check on the beta candidate (it passed on the 0.4 candidate c8, 2026-12-27).
- 5 GHz (reached on c3, 2026-12-14) and 2.4 GHz (reached on c4, 2026-12-18, by band record) on the
  beta candidate, USB Ethernet when no adapter is supplied and a forced power-off during a
  one-time start.
- Every inherited 0.4 row. B1's human questions were answered yes on 0.4 candidate c2
  (2026-12-13) and are 0.4 evidence only; the still-unproven 0.4 items (brightness persistence,
  three-finger gestures) stay unproven, and none of that is a 0.5 claim.

### Release status

No tag and no release. Nothing is built. 0.4 Viper is released (2026-12-27), but no 0.5 candidate exists.
No B1-B3 evidence, rights closure, source offer, signed `SHA256SUMS`, release checks or owner
authorisation exists. `v0.5.0-beta.1` is a target name only.

## Supported, not supported, experimental

The proposed scope is [SUPPORT-MATRIX-0.5.md](SUPPORT-MATRIX-0.5.md) (not accepted by the owner).
The beta gates are [BETA-CRITERIA.md](BETA-CRITERIA.md) and the limits page is
[KNOWN-LIMITATIONS-0.5.md](KNOWN-LIMITATIONS-0.5.md); neither is accepted. No 0.5 row is a claim
today, and every inherited 0.4 row must pass again on a 0.5 candidate.

The beta target still excludes GPU acceleration, external displays and USB-C DisplayPort, suspend
and hibernation, fan control and a tachometer, an installer and in-place update, other boards, and
security work beyond the firewall and "keep files" only from the own stick, which the beta
requires (the rest is planned for 0.9-1.0). Windows claims stay limited to the declared set; Android
video, camera, media, Google Play and 32-bit apps stay out; 5 GHz and USB Ethernet are claimed only
if tested, otherwise out. VLC ARM64, LibreOffice ARM64, other Windows programs, the Microsoft 365
web apps and the Nix/Debian/COSMIC add-ons remain experimental.

## Known problems to carry

Expected to carry from the unreleased 0.4 draft, with no 0.5 re-test: passwordless root (a password
of the user's own is planned for 0.9); the
sandbox as containment, not a guarantee; the internal-disk guard as data safety, not a security
boundary; no fan control or tachometer; no suspend or Wi-Fi after resume; no in-place update;
unencrypted persistence; Secure Boot must be off; the left/right speaker swap; and touchpad
gestures, microphone, headphone jack and Bluetooth pairing unproven.

The full limitation list is [KNOWN-LIMITATIONS-0.5.md](KNOWN-LIMITATIONS-0.5.md). It is a draft and
describes what a beta would have to state, not what has been established.
