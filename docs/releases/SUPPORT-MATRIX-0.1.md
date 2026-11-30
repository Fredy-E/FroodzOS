# Declared support scope for a future 0.1 Maverick alpha (Lenovo 83N3 only)

`POLICY.md` asks every release to name its **declared support scope** and to qualify only that. This page is the proposed scope for a
first qualified alpha (`v0.1.0-alpha.1`, display "FroodzOS 0.1 Maverick — ARM64 Alpha"). It is a proposal until the owner accepts it and
the evidence below exists; it does not create a tag, a release or a qualification by itself. `fz-accept` (see `ACCEPTANCE.md`) is the
tool that produces the laptop evidence for the "Supported" rows.

## Supported (the alpha claims these and qualifies them)
| Area | Claim | Evidence the owner must have seen | Check |
|---|---|---|---|
| Boot | Native boot from the USB stick to the desktop, internal disk untouched (read-only) | a laptop boot of the exact candidate | `identity`, `system`, `kernel`, `internal-ro` |
| Console and input | Keyboard, touchpad (clicks and pointer), desktop usable with software rendering | answers in the report | `touchpad`, `human-desktop`, `human-touchpad` |
| Network | Wi-Fi connects, stays up, downloads work | a real download and no drop during the test | `wifi`, `route`, `download`, `wifi-stayed` |
| Power and thermal | Battery readable, no sensor above 80 C during the test | the report | `battery`, `thermal`, `dsp` |
| Audio | Built-in speakers play; left/right order checked | spoken "front left" test | `sound-card`, `human-sound`, `speaker-order` |
| Brightness | Brightness control works | answer in the report | `backlight`, `human-brightness` |
| Persistence | Home, Wi-Fi profile and installed apps (Arch packages and Flatpak through `fz-app`) survive a normal reboot | stage 2 of `fz-accept` on the same stick | `persist`, `app-*`, `home-survived`, `flatpak-survived`, `restore-*` |
| Safe shutdown | A normal shutdown leaves the stick and the partition clean | no dirty-volume message at the next boot | `prev-shutdown` |
| Recovery | A power-off or a failed boot never changes the internal disk; the live system returns to a clean state at every boot; deleting the persistence partition or the `apps` records resets the persistent state | documented, plus the recovery boot entry | (document) |
| Open Anything and Windows layer (experimental, not a promise of compatibility) | `fz-open` classifies files; Wine starts; the Microsoft 365 web-app launchers exist | the report | `open-anything`, `wine`, `webapps` |

## Experimental (shipped, tested only as far as stated, no claim of working)
Waydroid (software rendering, no GPU), Windows programs through Wine and FEX, Microsoft 365 as web apps (needs a Microsoft account), `fz-addon` extras, the record mode.

## Not supported in 0.1 (declared out of scope, listed in the release notes)
- **Suspend and resume, and Wi-Fi after resume.** Suspend is disabled in the image since dev.9 because the Wi-Fi chip (ath12k) does not recover (error -110).
- **USB-C display output and alternate modes**, external displays are not claimed (the display driver for them is still disabled).
- **GPU acceleration.** The desktop and Waydroid use software rendering.
- Camera, microphone array, fingerprint reader, sensors, Bluetooth audio, hibernation.
- Installing to the internal disk; any other board or laptop.
- Native Hermes workstation (parked since 2026-11-10).

## Evidence so far
One laptop run of dev.14 (2026-11-30) supports the Boot, Console and input, Network, Power and thermal, Audio, Brightness and Open Anything rows and the Flatpak speed claim (see `ACCEPTANCE.md`). **Still missing: the reboot half of the Persistence row (stage 2) and a clean `prev-shutdown` record on the same boot pair**, both on the exact candidate image.

## What still has to happen before the tag
1. The owner boots the exact candidate, runs `fz-accept` before and after a reboot, and sends the two reports (every "Supported" row green, or the scope narrowed in writing).
2. Signing, rights review, privacy and log-leak scans pass for that exact release (they do for every dev release).
3. The owner explicitly authorises the tag and the release text (`POLICY.md`, gate 6).
