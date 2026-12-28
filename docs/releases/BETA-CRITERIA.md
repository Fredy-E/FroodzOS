# FroodzOS 0.5 Raptor beta criteria — DRAFT

**Draft of 2026-12-04. Not accepted by the owner; no 0.5 image or release exists.** This document
defines what would have to be true before 0.5 may carry the Beta label and the
`v0.5.0-beta.1` tag. It is a gate proposal, not a result.

## Preconditions

1. 0.4 Viper is released and its safety list is closed.
2. No critical safety or data-loss defect is open. A defect that is explicitly delimited by the
   owner does not count as closed.
3. The owner accepts the beta target, the support matrix, the known-limitations page and the
   thresholds below.

4. Two security items are in the candidate and tested on the laptop: a firewall that refuses incoming connections, and "keep files"
   accepting only the partition on the stick the system started from. Finish lines: [ROADMAP.md](ROADMAP.md). Both are built; on the
   laptop both came up, their refusals are not tested there. The third item, the user's own password, went back to 0.9 (owner, 2026-12-28),
   so the beta must state plainly that programs can become administrator without a password.

If a precondition fails, 0.5 stays an alpha even if other rows pass.

## Core rows that must pass

The beta requires all core rows. A failed core row keeps the version at `0.5.0-alpha.x`; the
Raptor name does not force Beta.

1. **Inherited safety.** The 0.4 safety closure passes again on the 0.5 candidate: the built
   kernel's emergency-poweroff setting is recorded. Candidate c1's 0.4 kernel has `10000` (a 10 s
   delay), but a forced power-off was not exercised; no 0.5 kernel exists yet. The pre-udev
   internal-NVMe guard wins before udev, the read-only flag is present on the laptop, and recovery
   still gives a text console with the USB stick writable.
2. **Critical input.** The 0.4 input set is verified by automated checks. A human question is not
   repeated unless the input stack changed. Touchpad gestures, volume keys and brightness
   persistence count only if 0.4 claimed them.
3. **Critical network.** Wi-Fi 2.4 GHz works. 5 GHz is tested or explicitly declared out with the
   observed reason. Reconnect and a real download work. USB Ethernet is tested only if the owner
   supplies an adapter; otherwise it is explicitly out, not failed.
4. **Critical power and thermal.** Battery and AC are readable. A 30-60 minute all-core load stays
   below the written limit; 95 C is an abort and a **fail**. Fan/thermal response is recorded
   (temperatures, no tachometer and no fan control). Shutdown and recovery are clean.
5. **Windows set.** At least the 7-Zip ARM64/x64 pair plus one native ARM64 app install, run and
   still start after a restart. The exact set is named in the matrix. Accept MSI exit 0 or 3010.
   The containment claim is narrowed to what the sandbox hides: the home folder, not `/var` or
   `/nix`.
6. **Android.** F-Droid and one FOSS app install, launch and keep data across a reboot. DNS/HTTPS
   work. `arch=arm64_only` is recorded. No video, camera, media or Play Store claim. If the app
   lifecycle fails, the Android row is out and 0.5 stays alpha unless the row is fixed or the owner
   redefines the gate.

## Workflow and publication rows

7. **Workflow.** Persistence works for the declared set; installed Windows programs get menu
   entries; update/data-loss and partial-upgrade warnings are present; first-run help exists; the
   Waydroid session starts only after an initialised install.
8. **Publication.** The support matrix and the known-limitations page are published with the beta
   and accepted by the owner.
9. **Release gates.** Rights closure (Helium trademark/artwork and signing key), source offer,
   signed `SHA256SUMS`, the release checks, owner authorisation and the tag
   `v0.5.0-beta.1` as a GitHub pre-release. The tag is created only after the exact candidate has
   passed B1-B3.

## Thresholds and records

- The load is 30-60 minutes, all cores, with the owner present, the charger connected, the lid open
  and the laptop on a hard surface. `fz-05-load` (45 minutes, abort 95 C) is the form. It passed
  on the 0.4 candidates c3 (2026-12-14, maximum 90.0 C), c5 (2026-12-18, maximum 91.5 C) and c6
  (2026-12-26, maximum 90.7 C); the
  beta candidate must still pass it itself. The exact minutes used are recorded.
- The thermal check requires 20 readable CPU/cpuss zones; 32 active zones are expected when every
  sensor validates. Fewer than 20 is a fail.
- B1-B3 are the release evidence as well as the test evidence. The exact candidate is written once,
  after a verified backup. The wrappers write one JSON and one text report per boot.
- Emulator results are labelled as emulator and are never hardware evidence. The same applies to
  builder results.
- A skipped required human check makes the run INCOMPLETE, never PASS.
- If a code fix changes the image, rebuild and re-run B1-B3 on the new bytes. Do not retag and do
  not reuse a build id.
- If only a runtime row (an app or a device check) fails and is moved to "out", the image is
  unchanged and the remaining B1/B2 evidence stands.
- No second rewrite after a passing run. No separate release-candidate image.

## Not required for Beta

- GPU acceleration, GPU display, external displays or USB-C DisplayPort.
- Suspend, hibernation or Wi-Fi after resume.
- USB Ethernet when no adapter is supplied.
- 5 GHz when it is explicitly out with the observed reason.
- Fan control or a fan tachometer.
- Security work beyond precondition 4, such as encryption of kept files (0.9-1.0 in the plan).
- A Windows VM, DXVK/VKD3D, Vulkan or hardware video decode.

## Evidence that would make the beta invalid

- A core row 1-6 fails.
- The load reaches 95 C.
- The exact candidate was not booted from its own menu.
- The safety closure was not re-verified on the 0.5 base.
- The published matrix or known-limitations page does not match the measured rows.
- A report claims hardware evidence from an emulator or a builder run.
