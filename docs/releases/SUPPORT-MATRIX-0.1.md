# Declared support scope of the 0.1 Maverick alpha (Lenovo 83N3 only)

`POLICY.md` asks every release to name its **declared support scope** and to qualify only that. This page is the scope of
`v0.1.0-alpha.1` ("FroodzOS 0.1 Maverick — ARM64 Alpha"), accepted by the owner on 2026-12-02. `fz-accept` (see `ACCEPTANCE.md`) is
the tool that produced the laptop evidence for the "Supported" rows.

## Supported (the alpha claims these and qualifies them)
| Area | Claim | Evidence the owner must have seen | Check |
|---|---|---|---|
| Boot | Native boot from the USB stick to the desktop, internal disk untouched (read-only) | a laptop boot of the exact candidate | `identity`, `system`, `kernel`, `internal-ro` |
| Console and input | Keyboard, touchpad (clicks and pointer), desktop usable with software rendering | answers in the report | `touchpad`, `human-desktop`, `human-touchpad` |
| Network | Wi-Fi connects, stays up, downloads work | a real download and no drop during the test | `wifi`, `route`, `download`, `wifi-stayed` |
| Power and thermal | Battery readable, no sensor above 80 C during the test | the report | `battery`, `thermal`, `dsp` |
| Audio | Built-in speakers play through the "with sound setup" boot entry (firmware from the laptop's Windows partition or a `FroodzOS-firmware` folder); left/right order checked | spoken "front left" test | `sound-card`, `human-sound`, `speaker-order` |
| Brightness | Brightness control works | answer in the report | `backlight`, `human-brightness` |
| Persistence | Home, Wi-Fi profile and installed apps (Arch packages and Flatpak through `fz-app`) survive a normal reboot, with a `FROODZ_PERSIST` partition and `fz_persist=1` added to the boot entry (the released menu does not add it) | stage 2 of `fz-accept` on the same stick | `persist`, `app-*`, `home-survived`, `flatpak-survived`, `restore-*` |
| Safe shutdown | A normal shutdown leaves the stick and the partition clean | no dirty-volume message at the next boot | `prev-shutdown` |
| Recovery | A power-off or a failed boot never changes the internal disk; the live system returns to a clean state at every boot; deleting the persistence partition or the `apps` records resets the persistent state. The released image has a fallback entry and the firmware boot menu, no separate recovery system | documented | (document) |
| Open Anything and Windows layer (experimental, not a promise of compatibility) | `fz-open` classifies files; Wine starts; the Microsoft 365 web-app launchers exist | the report | `open-anything`, `wine`, `webapps` |

## Experimental (shipped, tested only as far as stated, no claim of working)
Waydroid (software rendering, no GPU), Windows programs through Wine and FEX, Microsoft 365 as web apps (needs a Microsoft account), `fz-addon` extras, the record mode.

## Not supported in 0.1 (declared out of scope, listed in the release notes)
- **Suspend and resume, and Wi-Fi after resume.** Suspend is disabled in the image since dev.9 because the Wi-Fi chip (ath12k) does not recover (error -110).
- **External displays, HDMI and USB-C.** Neither the HDMI port nor USB-C display output works: the display driver is switched off and only the built-in panel gets a picture (HDMI tried by the owner on 2026-12-02, no picture). Other USB-C alternate modes are not claimed.
- **GPU acceleration.** The desktop and Waydroid use software rendering.
- Camera, microphone array, fingerprint reader, sensors, Bluetooth audio, hibernation.
- Installing to the internal disk; any other board or laptop.
- Native Hermes workstation (parked since 2026-11-10).

## Evidence so far
- **Alpha candidate `0.1.0-alpha.1`** (root r37, 2026-12-02, owner, two boots from the project's test stick, which uses the candidate's root and boot image with its own boot menu): stage 1 ran with all five questions: 29 pass, **1 fail (external display, HDMI no picture)**, so the tool's verdict is FAIL; the failed item is outside this scope. Stage 2 passed (18 pass, 0 fail). Every check of a "Supported" row passed (the Recovery row is documentation).
- The left and right speakers were swapped on 1 of the 5 boots whose speaker test was recorded (dev.15, first boot); the cause is unknown and `fz-swap-lr` is the documented workaround. The scope keeps the row with this limitation named.
- Earlier runs: `0.1.0-dev.16` passed both stages on 2026-12-01 (26 and 18 checks).
- Not tested natively: a freshly written copy of the downloadable image, and its plain and fallback entries.

## Release decision (2026-12-02)
The owner accepted this scope and authorised the tag and the release text. The alpha is released without `POLICY.md` gate 1 (the
Hermes-track source review, not run) and with the two Helium rights points of `RIGHTS-REVIEW.md` open.
