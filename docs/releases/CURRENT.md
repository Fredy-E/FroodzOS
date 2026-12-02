# Current FroodzOS development status

Last updated 2026-12-02. Release history: [CHANGELOG.md](../../CHANGELOG.md). Declared 0.1 scope: [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md).
How the laptop evidence is produced: [ACCEPTANCE.md](ACCEPTANCE.md).

## Identity

| Field | Current value |
|---|---|
| Product | **FroodzOS `0.1.0-alpha.1`** (build `maverick-public-alpha-20261201.1`, released 2026-12-02 as a GitHub pre-release) |
| Selected codename | **Maverick** |
| Milestone | **FroodzOS 0.1 Maverick — ARM64 Alpha** (`v0.1.0-alpha.1`) |
| Current state | First alpha released for the declared scope; next is 0.2 Chaffee. |
| Initial experimental board | Lenovo IdeaPad Slim 3 15Q8X10 / 83N3, Snapdragon X1-26-100 |
| Architecture | AArch64 / ARM64; no universal ARM64 support claim |
| Alpha release | `v0.1.0-alpha.1`, declared scope only, released by owner decision without policy gate 1 |

`release/current.json` still holds development metadata; it is not an admission receipt and a release does not change it.

## Scope decision for 0.1 (2026-11-10)

The owner chose the fastest route to a first 0.1: a **limited live alpha without the native Hermes
workstation integration**. Dropping that scope is an explicit owner decision under the promotion policy
(gate 3), not a silent bypass. The Hermes work is parked, not deleted; its record is in
[the history note](../history/hermes-track-status-through-20261110.md).

## What is established (evidence classes are kept apart)

"Native" means the owner booted the image on the Lenovo 83N3 and the `fz-accept` report or the owner's answer says so.
"Emulator" means QEMU TCG; it is never hardware evidence.

| Capability / gate | What is actually established |
|---|---|
| Native boot to the desktop | Native: the alpha candidate `0.1.0-alpha.1` (root r37) booted twice on 2026-12-02: `fz-accept --full` stage 1 29 pass, 1 fail (external display, outside the declared scope), stage 2 18 pass, 0 fail. Software rendering. |
| Keyboard, touchpad, brightness | Native, answered yes on the alpha candidate (2026-12-02). |
| Wi-Fi | Native: connects, no disconnect during tests, real downloads (0.5 to 4.3 MB/s); the saved network reconnected by itself after a reboot on the candidate. Wi-Fi after suspend does not recover; suspend is disabled in the image. |
| Sound, internal speakers | Native: plays on every recorded boot, left and right correct on the candidate. Reversed on 1 of the 5 boots whose speaker test was recorded (dev.15, first boot), cause unknown. `fz-swap-lr` swaps them. |
| Battery, thermal | Native: battery readable (percent, status), hottest sensor 38 to 44 C during tests. |
| Persistence | Native, candidate stage 2: the home folder, an Arch package (`htop`) and a Flatpak app (Calculator) came back after a normal reboot through `fz-app` and `fz-app-restore.service`. Needs a `FROODZ_PERSIST` partition and `fz_persist=1`. Different-boot HOME persistence was accepted earlier and is not repeated. |
| Safe shutdown | Native: the next boot reports no dirty-volume or file-system message (`prev-shutdown`), on the dev.15, dev.16 and candidate boots. |
| Internal disk | Read-only at the device level; all five nodes read-only in every report. |
| Windows layer, Microsoft 365 web apps | Experimental. Wine 11.16 (Hangover) starts and eight web-app launchers exist (native, `fz-accept`). Real Windows programs and the Microsoft sign-in were not tested natively. |
| Waydroid | Experimental; owner-tested natively on earlier images; software rendering. |
| Graphics acceleration, camera, external displays (HDMI, USB-C), suspend | Not working or not accepted; declared out of scope in the support matrix. HDMI tried on the candidate: no picture (display driver switched off). |
| Native Hermes install/authentication | Out of the 0.1 scope (parked). |
| Rights for the public image | Reviewed for every release in [RIGHTS-REVIEW.md](RIGHTS-REVIEW.md): firmware-free image, packages from the Arch Linux ARM repositories unmodified plus the project-built kernel and Wine tree, source offer in [SOURCE-OFFER.md](SOURCE-OFFER.md). Open points are listed in that review (trademark and artwork terms of Helium, certification of the Helium signing key). |

## Owner decisions for the alpha (2026-12-02)

1. The scope in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md) is accepted.
2. The tag `v0.1.0-alpha.1` and the [release notes](RELEASE-NOTES-0.1.0-alpha.1-maverick.md) are authorised (`POLICY.md`, gate 6).
3. The alpha is released without `POLICY.md` gate 1 (the staged source review written for the Hermes track) and with the two Helium rights
   points open.

## Known limits and next work
The intermittent left/right swap, no suspend, no GPU acceleration, no external display, no `fz_persist=1` or recovery entry in the
released menu, and no in-place update. `fz-accept --full` counts the external-display question as a failure although it is outside the
scope; that is to be fixed in the next version.

No firmware, driver or security-setting action accompanies this page. Private captures, raw failure evidence and extracted vendor
firmware are not published.
