# GPU test A: first safe Adreno bring-up on the Lenovo 83N3

This is the first, deliberately narrow GPU test for the Lenovo IdeaPad Slim 3 15Q8X10
(83N3, Snapdragon X1-26-100 "Purwa", Adreno X1-45). It is an idle test: no benchmark, no
game, no Vulkan/EGL workload and no display takeover. It has two boots:

1. **gem** proves that `gem_noc` can be enabled on its own while `gpu`, `gmu`, `tsens2`
   and `mdss` stay disabled.
2. **gpu** enables `gem_noc`, `gpu`, `gmu` and `tsens2`, keeps `mdss` disabled, loads the
   laptop's own zap firmware from its Windows partition and lets `msm` probe the GPU with
   `msm.separate_gpu_kms=1`.

Do not combine these with display, Vulkan, DXVK or any load test. Those are later stages.

## Artifacts

Paths are relative to the builder's output folder.

Source (never modified): `uki-final2/froodzos-maverick-dspN2.efi`
SHA256 `b39e580dddcccb4eb5d2a04656424a5869cb43374bef5f84e8ffa7749593542a`.

| File | SHA256 | Bytes |
|---|---|---|
| `gputest-A/froodzos-gputest-gem.efi` | `eb01fc1b2cedf6776ae90ca7d92537b7c0b4aff2b5cf507924094dd96c44e25a` | 110174208 |
| `gputest-A/froodzos-gputest-gpu.efi` | `b7ea7f54b9d19334ef6f719492744e8605f90f25472b732ecf8efa3221e7362e` | 110174208 |

Only `.dtbauto` differs in the gem UKI. The gpu UKI differs in `.dtbauto` and `.cmdline`;
every other PE section and the section order are byte-identical to the source, and so are
the PE headers except `SizeOfInitializedData` and `SizeOfImage`, which follow the new section sizes. The evidence is in `gputest-A/section-comparison.txt`.

Variant device trees:

| File | Change | SHA256 |
|---|---|---|
| `dt/gem.dtb` | `gem_noc` status `disabled` -> `okay` only | `5b04be72afada528305986b743850dd4dc4ed633a462cdc6382337359422625c` |
| `dt/gpu.dtb` | `gem_noc`, `gpu`, `gmu`, `tsens2` `okay`; four gpuss passive trips `95000` -> `85000`; `mdss` still `disabled` | `0ca976a24d43a7fae9156d0a79475fa2b1227d804d213f1227df4454856589e2` |

No OPP, regulator, clock, power-domain or interconnect value is changed or removed. The
tool also checks that `gem_noc`'s `qcom,bcm-voters` resolves to `apps_bcm_voter`; in the
current tree it does (phandle `0x1b`), so the old wrong-voter suspicion does not apply.

## Boot entries

Each entry must carry the **whole command line in `grub.cfg`**. GRUB's `linux` command
always hands the kernel a command line of its own (it starts with `BOOT_IMAGE=`), so the
line embedded in the UKI is not used. That embedded line also still says
`archisobasedir=arch`, which is the old recovery root on the stick, not the root under test.

The two entries below are the stick's r46 record entry with the desktop off (text console)
and without the sound set-up. Change `froodzos-r46` if another root is tested. The only
difference between them is the file name and the two gpu tokens at the end of the second.

```
menuentry 'r46 - gpu test 1 (gem_noc only)' {
    terminal_output console
    set gfxpayload=keep
    linux /EFI/Linux/froodzos-gputest-gem.efi kestrel_log=1 rd.log=kmsg rd.log=file archisobasedir=froodzos-r46 archisolabel=KESTREL_A64 copytoram=n cow_spacesize=3G $platform_cmdline console=tty1 loglevel=4 panic=0 module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=0 systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1 fz_persist=1 log_buf_len=16M printk.time=1 printk.devkmsg=on fz_record=full
    boot
}
menuentry 'r46 - gpu test 2 (gpu, idle)' {
    terminal_output console
    set gfxpayload=keep
    linux /EFI/Linux/froodzos-gputest-gpu.efi kestrel_log=1 rd.log=kmsg rd.log=file archisobasedir=froodzos-r46 archisolabel=KESTREL_A64 copytoram=n cow_spacesize=3G $platform_cmdline console=tty1 loglevel=4 panic=0 module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=0 systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1 fz_persist=1 log_buf_len=16M printk.time=1 printk.devkmsg=on fz_record=full modprobe.blacklist=msm msm.separate_gpu_kms=1
    boot
}
```

Do not let a desktop start on the gpu entry. Neither entry has been booted anywhere: the
emulator has no Adreno, and this command line with these UKIs is untested.

## Owner commands: one command per boot

Boot **gpu test 1**, log in on the text console and run:

```
sudo sh /run/archiso/bootmnt/gpu1
```

Power off normally. Boot **gpu test 2** and run:

```
sudo sh /run/archiso/bootmnt/gpu2
```

`gpu1` and `gpu2` are two-line files at the top of the stick, written at staging time:
`exec python3 /run/archiso/bootmnt/FroodzOS-addons/test-tools/fz-gpu-test gem` (or `gpu`).
Remove them with the test entries afterwards. Run the command on the
matching entry only; the script checks the command line and the live device tree and
refuses the wrong boot. Do not run the gpu command on the gem entry or the gem command on
the gpu entry. Exit code 0 means PASS; 1 means FAIL or a refused/reboot-required run.
The report is written either way.

The gpu command reads `qcdxkmsucpurwa.mbn` from the laptop's own Windows installation,
read-only, into `/usr/lib/firmware/updates/qcom/x1p42100/LENOVO/83N3/` in the live
system's RAM overlay. It is never written to the stick or to any image, and it disappears
at power-off.

Before mounting, the command sets the partition read-only with `blockdev --setro`, mounts
it with the kernel `ntfs3` driver read-only (there is no `ntfs-3g` fallback), and checks
`/proc/self/mountinfo` that the mount really is read-only. If any step fails, it reports
the reason, unmounts and stops. The mount is also removed on errors and Ctrl-C. If the
partition cannot be unmounted, the command says so and stops before loading any driver.

Windows must be fully shut down, not hibernated. **BitLocker must be off (fully
decrypted)** before booting the test. Unlocking BitLocker in Windows does not persist
across a reboot. Suspending BitLocker removes the pre-boot recovery prompt but leaves the
volume encrypted, so the Linux `ntfs3` driver still cannot read it; suspending is not
enough for this test. If BitLocker cannot be turned off, the gpu command cannot read the
firmware and will stop with a clear message.

## What success looks like

**gem**

- The laptop stays up; there is no reset.
- The script samples every thermal zone for 60 s and prints `RESULT: PASS`.
- The live device tree shows `gem_noc = okay` and `gpu`, `gmu`, `tsens2`, `mdss` still
  `disabled`.
- The report is at `Logs/boot-<short-id>/gpu-test-<utc>.txt` on the stick. If the stick cannot
  be written, it is under `/run/fz-persist/gpu-test/` or `/run/fz-gpu-test/`. The same file
  is rewritten at every 5 s sample, so the last sample survives a sudden reset. The report
  file is flushed every time; the slower filesystem-wide sync runs in the background so it
  does not delay temperature sampling.
- No GPU, SMMU, GMU, `gem_noc` or `gpucc` error line appears in `dmesg` since boot.

**gpu**

- `msm` was not already loaded at the start; if it was, the command says `RESULT: REBOOT
  REQUIRED` and does not pretend the run passed or failed.
- All four `gpuss-0..3-thermal` zones are present and readable with plausible values before
  `msm` is loaded. Otherwise the command refuses to load `msm`.
- `dmesg` shows the `msm`/Adreno probe, the GMU firmware load and no zap, SMMU, GMU,
  `gem_noc`, `gpucc` or firmware errors. The expected marker is `Loaded GMU firmware`
  (the version can differ).
- `/dev/dri/` contains the existing simpledrm card and a new `renderD*` node.
- The script samples every zone for 60 s with no GPU load and prints `RESULT: PASS`.
- No zone reading is lost during the sample. Losing a reading aborts the run.
- The report path is the same as for gem.

## What failure looks like

- **Reset or black screen during the gem boot.** The old diagnostics saw a reset at about
  0.5 s in this test; nothing is mounted at that point, so there is no log and the screen
  is the only evidence. Stop: do not boot the gpu entry. Photograph the last screen and
  report it.
- **Wrong boot or wrong board.** The script prints `RESULT: FAIL` before it reads
  firmware or loads `msm`.
- **The Windows partition cannot be mounted read-only with `ntfs3`.** `RESULT: FAIL` with
  the mount error; there is no `ntfs-3g` fallback. A BitLocker volume, hibernated Windows
  or a failed `blockdev --setro` stops the test.
- **Firmware not found.** `RESULT: FAIL` with the reason; nothing is loaded.
- **`msm` was already loaded in this boot.** The script prints `RESULT: REBOOT REQUIRED`;
  reboot and run the gpu command once on the fresh boot.
- **A `gpuss-*` zone is missing or unreadable before load.** The script refuses to load
  `msm` and prints `RESULT: FAIL`.
- **`modprobe msm` fails or exceeds its deadline.** A real failure prints `RESULT: FAIL`;
  a deadline reports the wait and the test continues without waiting forever.
- **No new `renderD*` node or a fatal kernel line.** The script still completes the 60 s
  idle sample and prints `RESULT: FAIL` with the reason. A `gpuss-*` reading that
  disappears during the sample aborts it (see below).
- **Ctrl-C or an unexpected error.** The report ends with `ABORT: interrupted by ...` and
  `RESULT: FAIL`, and a loaded `msm` is unloaded.
  The `gem` stage scans the whole boot's `dmesg` for anchored GPU, SMMU/IOMMU, `gem_noc`
  and `gpucc` faults, so a fault storm before the script starts is still caught.
- **A thermal zone above 80000 mC, or a temperature reading lost during the sample.** The
  script writes and flushes the report and prints
  `ABORT: ... POWER OFF NOW` **before** it tries to unload `msm`, then writes
  `RESULT: FAIL`.

## When to power off

- On any reset, black screen, fault storm or suspected GPU/SMMU fault: power off and do
  not retry the same entry unchanged.
- On the thermal abort message, or an abort that says a temperature reading was lost: power
  off immediately and let the laptop cool down.
- After a PASS: power off normally and keep the report. Do not follow with a benchmark or
  a desktop login on the same boot.

## Risks and limits

- **Early reset.** The gem entry is the canary. Old diagnostics recorded a reset at about
  0.5 s; at that point the live root is not mounted, so no report can survive. This is the
  main reason the gem test exists and must pass first.
- **Thermal.** The GPU passive trip is lowered from 95 C to 85 C but the 115 C critical
  trip is kept. The embedded controller fan driver is not built, so Linux cannot command
  the fan; the userspace 80 C stop is the real protection. The test is idle only. CPU
  passive trips at 75 C were **not** added: SCMI cpufreq cooling registration is
  unverified on this firmware, the tree has no CPU thermal cooling maps and there is no
  defined mapping from the top/btm sensors to individual CPU cooling devices, so a
  guessed map could throttle the wrong core. The script's all-zone 80 C stop covers the
  CPU and GPU zones instead.
- **Hardware.** Enabling power domains, clocks and the GPU can still reset or damage a
  board that is not wired as expected. No OPP, regulator or interconnect values are
  changed to reduce that risk.
- **Display.** `mdss` stays disabled, so there is no display takeover. The internal panel
  remains on the firmware framebuffer/simpledrm; a second DRM card may appear.
- **Firmware.** The zap firmware is vendor-signed for this machine. It is read from
  Windows and kept in RAM only. It is never in a UKI, a rootfs, this repository or a
  published image.
- **No GPU load.** The script does not run Vulkan, EGL, a compositor workload or a
  benchmark. Do not start one while testing.
- **The stick and GRUB are not changed by this work.** Staging is a separate maintainer
  action.

## Maintainer staging checklist (not executed here)

1. Verify the two UKI hashes and the source hash above.
2. Check the stick before writing: dirty flag, free space and a backup of the current
   `/EFI/Linux` files and `grub.cfg`. Do not repair or clear a dirty flag silently.
3. Copy `froodzos-gputest-gem.efi` and `froodzos-gputest-gpu.efi` to `/EFI/Linux/`.
4. Add the two menu entries above and check the menu with `grub-script-check`. Keep the
   existing default, fallback and recovery entries unchanged. Write the `gpu1` and `gpu2`
   files at the top of the stick with LF line endings.
5. Copy `builder/public-image/test-tools/fz-gpu-test` to
   `FroodzOS-addons/test-tools/fz-gpu-test` on the stick and make it executable
   (`chmod 0755`). On FAT32 the executable bit is ignored; the commands use `python3`.
6. Confirm the stick has room for the reports and that `Logs/` is writable.
7. Boot **gem** first, run the gem command, confirm `RESULT: PASS`, copy the report and
   power off.
8. Only after a gem PASS, boot **gpu**, run the gpu command, copy the report and power off.
9. Keep the working fallback entry available at every step. Do not remove it.
10. Do not publish an image or a log that contains vendor firmware. The report contains
    only paths, hashes and kernel text.

## Not covered by test A

- Turnip/Vulkan (`vulkan-freedreno`), `vulkaninfo`, `eglinfo`, `glxinfo`, `vkmark`,
  `glmark2`.
- Any sustained GPU load or benchmark.
- `mdss`, eDP, backlight, KWin or any display takeover.
- DXVK/VKD3D or Wine Vulkan.
- Suspend/resume, HDMI/USB-C display.
