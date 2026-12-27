# Current FroodzOS development status

Last updated 2026-12-27. Release history: [CHANGELOG.md](../../CHANGELOG.md). Declared scope: [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md).
How the laptop evidence is produced: [ACCEPTANCE.md](ACCEPTANCE.md).

## Identity

| Field | Current value |
|---|---|
| Product | **FroodzOS `0.4.0-alpha.1`** (build `viper-public-alpha-20261227.2`, released 2026-12-27 as a GitHub pre-release) |
| Selected codename | **Viper** |
| Milestone | **FroodzOS 0.4 Viper — ARM64 Alpha** (`v0.4.0-alpha.1`); before it `v0.3.0-alpha.1` Hellcat, `v0.2.0-alpha.2` and `v0.2.0-alpha.1` Chaffee and `v0.1.0-alpha.1` Maverick |
| Current state | Fourth alpha released: heat protection, an earlier read-only guard for the internal disk, Bluetooth and an automatic self-test; next is 0.5 Raptor, the first beta. |
| Next release in test | None. No 0.5 candidate is built. In the beta-gate rehearsal on the released 0.4 image (2026-12-27) rows 1, 2, 4, 5 and 6 passed and row 3 lacked only 5 GHz Wi-Fi. |
| Initial experimental board | Lenovo IdeaPad Slim 3 15Q8X10 / 83N3, Snapdragon X1-26-100 |
| Architecture | AArch64 / ARM64; no universal ARM64 support claim |
| Alpha release | `v0.4.0-alpha.1`, declared scope only, released by owner decision without policy gate 1 |

`release/current.json` still holds development metadata; it is not an admission receipt and a release does not change it.

## Scope decision for 0.1 (2026-11-10)

The owner chose the fastest route to a first 0.1: a **limited live alpha without the native Hermes
workstation integration**. Dropping that scope is an explicit owner decision under the promotion policy
(gate 3), not a silent bypass. The Hermes work is parked, not deleted; its record is in
[the history note](../history/hermes-track-status-through-20261110.md).

## Owner decisions for 0.4.0-alpha.1 (2026-12-27)

1. The scope in [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md) and the safety list in [SAFETY-0.4.md](SAFETY-0.4.md) are accepted, including
   that a forced emergency power-off was never tested.
2. The tag `v0.4.0-alpha.1` and the [release notes](RELEASE-NOTES-0.4.0-alpha.1-viper.md) are authorised for candidate c8 (`POLICY.md`, gate 6).
3. It is released without `POLICY.md` gate 1 and with the two Helium rights points open. The laptop test booted the exact image from its own
   menu; the full record is [CANDIDATES-0.4.md](CANDIDATES-0.4.md).

## Owner decisions for 0.3.0-alpha.1 (2026-12-04)

1. The scope in [SUPPORT-MATRIX-0.3.md](SUPPORT-MATRIX-0.3.md) is accepted.
2. The tag `v0.3.0-alpha.1` and the [release notes](RELEASE-NOTES-0.3.0-alpha.1-hellcat.md) are authorised (`POLICY.md`, gate 6).
3. It is released without `POLICY.md` gate 1 and with the two Helium rights points open. The laptop test booted the root file system
   and boot image from the project's test menu, not from the release image's own menu.

## Owner decisions for 0.2.0-alpha.2 (2026-12-03)

1. The tag `v0.2.0-alpha.2` and the [release notes](RELEASE-NOTES-0.2.0-alpha.2-chaffee.md) are authorised (`POLICY.md`, gate 6), as a security update with the
   unchanged scope of [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md).
2. The laptop evidence for this build is a short check of the Windows launcher only; the full acceptance test was not repeated.
3. It is released without `POLICY.md` gate 1 and with the two Helium rights points open.

## Owner decisions for 0.2.0-alpha.1 (2026-12-02)

1. The scope in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md) is accepted.
2. The tag `v0.2.0-alpha.1` and the [release notes](RELEASE-NOTES-0.2.0-alpha.1-chaffee.md) are authorised (`POLICY.md`, gate 6).
3. It is released without `POLICY.md` gate 1 and with the two Helium rights points open. The laptop test booted the root file system and
   boot image from the project's test menu, not from the release image's own menu.

## What is established (evidence classes are kept apart)

"Native" means the owner booted the image on the Lenovo 83N3 and the `fz-accept` report or the owner's answer says so.
"Emulator" means QEMU TCG; it is never hardware evidence.

| Capability / gate | What is actually established |
|---|---|
| Native boot to the desktop | Native: the `0.2.0-alpha.1` root (r40) booted three times on 2026-12-02 from the test menu: `fz-accept` stage 1 29 pass, 1 fail (Open Anything question answered without using Dolphin), stage 2 21 pass, 0 fail, third boot Open Anything works. Software rendering. |
| Keyboard, touchpad, brightness | Native, answered yes on the 0.1.0-alpha.1 candidate (2026-12-02); not asked again on 0.2.0-alpha.1. |
| Wi-Fi | Native: connects, no disconnect during tests, real downloads (0.5 to 4.3 MB/s); the saved network reconnected by itself after a reboot on the candidate. Wi-Fi after suspend does not recover; suspend is disabled in the image. |
| Sound, internal speakers | Native: plays on every recorded boot; left and right correct on the 0.1.0-alpha.1 candidate, not recorded on 0.2.0-alpha.1 (owner: the System Settings speaker test works; `speaker-test` from a terminal was silent). Reversed on 1 of the 5 boots whose speaker test was recorded (dev.15, first boot), cause unknown. `fz-swap-lr` swaps them. |
| Battery, thermal | Native: battery readable (percent, status), hottest sensor 38 to 44 C during tests. |
| Persistence | Native, 0.2.0-alpha.1: the home folder, an Arch package (`htop`), a Flatpak app (Calculator) and a test AppImage came back after a normal reboot through `fz-app` and `fz-app-restore.service`. Needs a `FROODZ_PERSIST` partition and `fz_persist=1` (menu entry "keep files, with sound"). Nix and Debian add-ons never ran on the laptop. |
| Safe shutdown | Native: the next boot reports no dirty-volume or file-system message (`prev-shutdown`), on the dev.15, dev.16, 0.1.0-alpha.1 and 0.2.0-alpha.1 boots. |
| Internal disk | Read-only at the device level; all five nodes read-only in every report. |
| Windows layer, Microsoft 365 web apps | Experimental. Wine 11.16 (Hangover) starts and seven web-app menu entries exist, from eight `fz-webapp` service names including the Microsoft 365 hub (native, `fz-accept`). On `0.2.0-alpha.2` (2026-12-03) two test programs and 7-Zip for ARM64 (install and window) ran on the laptop and a sandbox probe could reach neither the session bus nor the home folder. Other programs were not tested natively. On `0.3.0-alpha.1` both 7-Zip builds installed, started and survived a restart, and signing in to Word for the web worked (owner's report, 2026-12-04). |
| Waydroid | Experimental; owner-tested natively on earlier images; software rendering. |
| Graphics acceleration, external displays (HDMI, USB-C), suspend | Not working or not accepted; declared out of scope in the support matrix. HDMI tried on the 0.1 candidate: no picture (display driver switched off). |
| Native Hermes install/authentication | Out of the 0.3 scope (owner decision 2026-12-02); not scheduled. |
| Rights for the public image | Reviewed for every release in [RIGHTS-REVIEW.md](RIGHTS-REVIEW.md): firmware-free image, packages from the Arch Linux ARM repositories unmodified plus the project-built kernel and Wine tree, source offer in [SOURCE-OFFER.md](SOURCE-OFFER.md). Open points are listed in that review (trademark and artwork terms of Helium, certification of the Helium signing key). |

0.3 test images (0.3.0-dev.1 r43/r44) were also booted on the laptop on 2026-12-03 from the test menu: both
`fz-accept` stages passed (34 and 23, no failure) and both pinned 7-Zip programs survived the restart. These are test
images, not release candidates. The 0.3 release candidate (r46, build `hellcat-public-alpha-20261203.2`) passed both
stages on the laptop on 2026-12-04 from the test menu (34 and 23 passed, none failed). It was released the same day as
`v0.3.0-alpha.1`; no release-menu boot has been done for 0.3.

The 0.4 candidates c1 to c8 ran on the laptop between 2026-12-08 and 2026-12-27. The last, c8, was released as `v0.4.0-alpha.1`: all checks of
its hands-off run passed, from the image's own menu, including the 45-minute load (maximum 90.7 C), the Android app check and the recovery
console. Camera picture, Bluetooth pairing, microphone and jack rest on the owner's answers on candidate c2.

## Owner decisions for 0.1.0-alpha.1 (2026-12-02)

1. The scope in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md) is accepted.
2. The tag `v0.1.0-alpha.1` and the [release notes](RELEASE-NOTES-0.1.0-alpha.1-maverick.md) are authorised (`POLICY.md`, gate 6).
3. The alpha is released without `POLICY.md` gate 1 (the staged source review written for the Hermes track) and with the two Helium rights
   points open.

## Known limits and next work
The intermittent left/right swap, no suspend, no GPU acceleration, no external display, and no in-place update. Neither the release menu of
0.2.0-alpha.1 nor that of 0.2.0-alpha.2 was booted on the laptop, and the full acceptance test was not repeated on 0.2.0-alpha.2.
Starting a Windows program is slower since 0.2.0-alpha.2. Next milestone: 0.5 Raptor ([ROADMAP.md](ROADMAP.md)).

No firmware, driver or security-setting action accompanies this page. Private captures, raw failure evidence and extracted vendor
firmware are not published.
