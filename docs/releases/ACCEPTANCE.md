# One-command acceptance test (`fz-accept`)

`fz-accept` is the single command that produces the laptop evidence the promotion gates ask for (`POLICY.md`, gates 2 and 3). The owner
boots one menu entry, runs it, shuts down, boots the **same** entry again and runs it once more. Both runs write a report to the stick
(`Logs/boot-<id>/accept-stage<N>-<time>.json` and `.txt`, readable from Windows) and to the persistent partition. Nothing is installed or
changed except through `fz-app`, and no setting of the machine is touched.

```
fz-accept            # first boot: checks, installs, a few questions; second boot: restore checks
fz-accept --no-flatpak --no-prompts   # automatic checks only (used by the emulator test)
```

It also exists in the application menu as "FroodzOS acceptance test".

## What it checks and which gate it feeds

| Check | Gate in `POLICY.md` | Evidence class it can give |
|---|---|---|
| image identity, running on the Lenovo 83N3 | 2 | laptop (the report says when the machine is not the target) |
| systemd running, no unexpected failed unit (only `iio-sensor-proxy` is allowed), no kernel oops/BUG/panic/lockup, internal disk read-only, recorder running | 2 | laptop |
| Wi-Fi connected, default route, a real download with its speed, Wi-Fi did not drop during the test | 2 (network workflow) | laptop |
| battery readable, hottest sensor below 80 C, ADSP running | 2 (power and thermal limits) | laptop |
| sound card, backlight, touchpad, Bluetooth, display outputs | 2 | laptop |
| persistent partition mounted with its binds, `fz-app install` of an Arch package, the record readable without sudo, optional Flatpak install | 3 | laptop |
| home marker file, the installed package and the Flatpak app **after the reboot**, restore unit result, restore log, Wi-Fi back by itself | 3 (declared persistent features survive the required reboot) | laptop, needs the second run |
| `fz-open` classifies a zip, a text file and a Windows program; Wine prints its version; the eight Microsoft 365 launchers exist | main goal | laptop |
| five questions only a person can answer: desktop usable, touchpad buttons right, sound heard, brightness keys, external display | 2 | laptop (answers are recorded as given; "skip" is never counted as a pass) |

## What it cannot show

- Safe shutdown is proven by the second boot not asking for a file-system check and by the stick logs of the first boot ending cleanly; read both from `Logs/`.
- Suspend and Wi-Fi after resume (suspend is disabled in this image), USB-C display (only recorded if the owner has a screen to plug in), GPU acceleration, a real Windows program, signing in to Microsoft 365: these stay in the release notes as untested until someone tests them.
- Gate 6 (owner authorisation) and the signing and rights gates are not part of this tool.
- Which of these a 0.1 alpha would claim, call experimental or leave out is proposed in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md).

## Emulator coverage

`builder/public-image/qemu-cycle.py` runs the real install, power-off, boot, offline restore sequence of the same image in QEMU and drives
`fz-accept` through both stages (stage detection, report, restore checks). It proves the tool and the path, not the laptop.
