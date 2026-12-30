# fz-install 0.7 installer design

`fz-install` runs inside the live FroodzOS system and writes a second FroodzOS
to a different external USB disk (an SSD). It never writes to an internal disk
or to the USB stick it runs from. This is source and unit tests only; nothing
here has been run on a real disk.

## Layout

All offsets and sizes are whole MiB (2048 512-byte sectors). The disk gets a
new GPT with a 1 MiB gap at the start and a 1 MiB backup area at the end.

| Part | Label | Type | Filesystem | Size |
|---|---|---|---|---|
| 1 | `KESTREL_A64` | EFI system | FAT32 | system A + menu + loader, +5 % +64 MiB, rounded up |
| 2 | `FROODZ_B` | basic data | FAT32 | system files of A, +5 % +64 MiB, rounded up |
| 3 | `FROODZ_PERSIST` | Linux filesystem | ext4 | all space left after parts 1, 2 and the 1 MiB tail |

The minimum disk is part 1 + part 2 + 4 GiB of `FROODZ_PERSIST` + 2 MiB of
alignment and GPT space. A smaller disk is refused. Part 3 is not mounted by
the installer; `fz-persist` creates its folders and mounts it on first boot
with the "keep files" menu entry.

## What is copied

Source is the running boot partition (`/run/archiso/bootmnt`):

- System files: `EFI/Linux/*.efi` and `froodzos/aarch64/airootfs.sfs`.
- Menu files: everything under `boot/grub/` except `grubenv` (the menu is
  copied unchanged; a menu without the 0.6 `fz_pick_slot` logic is not
  upgraded by this installer).
- Loader: `EFI/BOOT/BOOTAA64.EFI`, written last.

Copy A gets system files and menu. Copy B gets the same system files, so both
slots start with the same complete system; B gets no menu or loader. Every
copied file is fsynced, renamed into place, read back and compared by SHA-256.
`grubenv` is not copied: its absence means slot A and no trial.

## Identifiers that must be new

- Disk GUID and the three partition GUIDs: new random UUIDs in the GPT.
- FAT32 volume IDs of `KESTREL_A64` and `FROODZ_B`: new random 8 hex digits.
- ext4 UUID of `FROODZ_PERSIST`: a new random UUID.
- machine-id: the root image ships an empty `/etc/machine-id`; systemd creates
  a new one on first start in the writable overlay. The installer copies only
  the boot partition, never the running overlay or `/etc/machine-id`.

## Same labels on stick and SSD

The menu and initramfs find partitions by label (`search --label KESTREL_A64`,
`--label FROODZ_B`, `archisolabel=KESTREL_A64` or `FROODZ_B`, and
`fz-persist` by `FROODZ_PERSIST` on the boot disk). With stick and SSD both
connected after install, two partitions answer each search. GRUB or the
initramfs can take the boot files or root image from the other disk, or start
the old stick instead of the SSD; slot B or kept files can also resolve to the
wrong copy. `fz-persist` limits itself to the boot disk, but the label search
still sees duplicates if two FroodzOS disks exist.

Smallest safe answer: never boot with two FroodzOS disks attached. During
install the installer addresses partitions by device node, never by label, and
requires a final unplug of the live stick before the SSD is started. The
installer prints that warning and does not reboot.

## Safety order and checks

`list` shows allowed and refused disks with reasons. Refused: internal or not
USB (lsblk transport and sysfs path must both say USB; missing or
contradictory data is refused), the disk the live system runs from, read-only,
mounted or in use (also swap, LVM, crypt children), too small, or more than
one disk with the same identity (size, model, serial). Before any command runs,
every disk that is not clearly a USB disk, and its partitions, must show
read-only at the block layer (`list` still shows all disks and says so) (sysfs `ro` and lsblk `ro`), the state `fz-internal-disk-ro` sets.

`install DISK --confirm "<model> <size>"` needs the exact text printed by
`plan`. It checks all refusals again immediately before the first write, in
memory, and stops if the disk identity changed. Serial numbers are read only
for that comparison and are never printed or logged. No tool is called with
`--force`; `dd` is not used. There are no firmware boot entries: the SSD
starts through the removable path `EFI/BOOT/BOOTAA64.EFI`.

## Power loss at each step

| Step | What was being written | State after power returns | Starts? |
|---|---|---|---|
| 1 | before first write | old disk contents untouched | only old disk, if any |
| 2 | `wipefs -a` on the whole disk | old signatures partly or fully gone; no new loader | no |
| 3 | new GPT via `sfdisk` | old or new table, or partial table; partitions empty | no |
| 4 | `mkfs.vfat` A, B | empty or partly formatted FAT; no loader | no |
| 5 | `mkfs.ext4` P | empty or partly formatted ext4 | no |
| 6 | copy system files to A, verify | partial or complete A files; no loader | no |
| 7 | copy system files to B, verify | partial or complete B files; no loader | no |
| 8 | copy menu files to A | partial or complete `boot/grub`; no loader | no |
| 9 | loader temp write and verify | temp file only; `BOOTAA64.EFI` absent | no |
| 10 | loader rename to `BOOTAA64.EFI` | absent or complete loader; all earlier files fsynced | only after complete rename |
| 11 | unmount | complete disk; if unmount fails the loader is removed | no on failure |

A power cut on any step before the loader rename leaves the disk not bootable
through the removable path. Running `install` again starts from a fresh GPT.

## Not covered yet

- Not proven on real hardware, firmware, USB hubs or a real SSD. No command
  was run on a real disk while making this.
- No boot entries, no Secure Boot signing, no Windows or dual-boot layout, no
  in-place update of an installed SSD, no data migration from an old stick.
- The install menu is a copy of the running menu; menu generation, keyboard
  layout and boot-entry changes are not handled.
- `FROODZ_PERSIST` stays unencrypted and is the remaining space of the SSD.
- No rollback after a successful write except reinstalling to the disk.
- No automatic handling of two attached FroodzOS disks beyond the warning;
  the user must unplug the live stick before booting the SSD.
