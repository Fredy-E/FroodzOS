<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
# Persistent apps: software that survives a reboot

FroodzOS runs from a read-only squashfs root with a RAM overlay, so every change is
forgotten at power-off unless it is stored on a partition labelled `FROODZ_PERSIST`.
That partition is opt-in: nothing is mounted from it unless the kernel command line
contains `fz_persist=1`.

## Warnings

- **No in-place update.** Re-writing the stick erases everything on it, including the
  `FROODZ_PERSIST` partition and the kept files there. Copy your files off first.
- **Without the keep-files boot entry** (it carries `fz_persist=1`), the session is RAM-only:
  files, settings and apps are lost at power off.
- **Partial upgrades are unsupported.** Do not run `pacman -Sy` and then install packages.
  `fz-app` and `fz-addon` can refresh the package databases before installing in a live
  session; that can break running apps until the next boot.

## What persists and what does not

| What | Kept in | Comes back because |
|---|---|---|
| Home directory: files, browser profiles, sign-ins | `home/<user>` | `fz-persist` bind-mounts it over the live home |
| Saved Wi-Fi networks and their passwords | `nm-connections` | `fz-persist` bind-mounts it over `/etc/NetworkManager/system-connections` |
| Waydroid Android image (about 1 GB to download; reported about 2.3 GB once unpacked) | `waydroid` | `fz-persist` bind-mounts it over `/var/lib/waydroid` |
| Flatpak applications and runtimes | `flatpak` | `fz-persist` bind-mounts it over `/var/lib/flatpak`; `fz-app restore` reinstalls a missing one |
| Downloaded Arch packages | `pacman-pkg` | `fz-persist` bind-mounts it over `/var/cache/pacman/pkg` |
| Arch packages installed with `fz-app install` | `apps/pacman.list` | `fz-app restore` reinstalls them from that cache |
| Nix store (when Nix is installed) | `nix` | `fz-persist` bind-mounts it over `/nix` |
| Debian container made by `fz-addon install debian` | `stratum/debian` | `fz-addon enter debian` (the directory is only created, not mounted) |
| AppImages copied with `fz-app appimage` | `~/Applications` (inside the home) | nothing to do, the home is persistent |
| Records and the restore log | `apps/` | used by `fz-app` |

Not persistent: everything else in the root file system. Changes under `/usr`,
`/etc`, systemd units, kernel modules and so on live in RAM whatever the partition
says; only the directories in the table are bind-mounted. Packages installed by hand
with `pacman -S` (without `fz-app`) are not recorded either: they are gone at
power-off even though their downloaded files stay in the cache.

## Create the partition

Use a dedicated partition on the stick, not the whole device: the image already owns
the beginning of the disk. Check the device name twice, `mkfs.ext4` destroys what is
on it.

```
lsblk -f                     # find the stick and a free partition number
sudo mkfs.ext4 -L FROODZ_PERSIST /dev/sdX3
```

The label must be exactly `FROODZ_PERSIST` (upper case, no space) and the file system
must be ext4. `fz-persist` only uses a partition on the same physical disk as the stick
the system booted from, and mounts it with `errors=remount-ro`. A partition with the
same label on another attached disk is ignored (labels can be copied; the parent disk
cannot). Keep the partition on the boot stick itself.

## Enable it at boot

From `0.2.0-alpha.1` on, boot the menu entry "keep files, with sound (needs
FROODZ_PERSIST)": it already carries the option. On older images, or to add it to
another entry, add `fz_persist=1` to the kernel command line: in the GRUB menu press
`e` on the FroodzOS entry, append `fz_persist=1` to the line that starts with `linux`
(or `linuxefi`) and boot with Ctrl-X. To keep it, edit that entry in the boot
configuration on the boot partition. Without the option, or when the partition is
missing, the boot continues normally and the session stays RAM-only.

## Using fz-app

```
fz-app status                  # persistent? which directories are bound, how many apps are recorded
fz-app list                    # pacman:NAME / flatpak:APPID lines
sudo fz-app install pacman:gimp pacman:inkscape flatpak:org.gimp.GIMP
sudo fz-app remove pacman:gimp
fz-app appimage ~/Downloads/Tool.AppImage
sudo fz-app restore            # normally done at boot; --quiet for the boot service
```

`install` runs `pacman -S --needed --noconfirm` or
`flatpak install --noninteractive flathub`, then appends the name to
`<partition>/apps/pacman.list` or `flatpak.list` (sorted, no duplicates). It uses
`sudo` only when it is not already root. In a session without the partition it
refuses with exit code 4 and changes nothing; `--ram` installs for the current
session only, writes no record and says so, because that install is lost at
power-off.

`remove` uninstalls the app and then removes it from the record. `appimage` copies
the file to `~/Applications`, makes it executable and writes a minimal menu entry
under `~/.local/share/applications`; it never runs the file, and it refuses anything
that does not start with the ELF header.

`restore` reads the two record files and installs only what is missing. For a pacman
package it first tries the persistent cache, offline, with
`--cachedir <partition>/pacman-pkg`; if that fails and a default route exists it
retries from the repositories. Flatpak apps are installed from flathub only when they
are gone. **Flatpak cost (measured on the laptop, dev.13):** `org.gnome.Calculator` pulled the GNOME runtime
(about 550 MB of downloads, roughly 3 GB written to the USB stick) and took 35 minutes; `pacman:htop` took 21 seconds.
The first Flatpak app pays for its runtime, later apps with the same runtime do not. Prefer `pacman:` for small tools. From dev.14 `fz-app` sets `fsync=false` in the Flatpak repository on the partition and runs one `sync` after the install (the stick manages about 42 synced small files per second, 9 MB/s for one big file); if the stick is pulled during an install, `flatpak repair` may be needed and the record file reinstalls the app at the next boot.
One failing app never stops the others. Each app gets one line in
`<partition>/apps/restore.log`, which is trimmed to the last 200 lines; the detailed
package manager output goes to `<partition>/apps/restore-detail.log`. Exit code 6
means that at least one app failed, 5 that the package manager itself failed during
`install` or `remove`, 3 that the app is unknown or not recorded (or that the file
given to `appimage` is not an ELF), 2 a usage error.

The restore runs at boot from `fz-app-restore.service`: a oneshot unit ordered after
`fz-persist.service` and `network-online.target`, with a 15 minute timeout and low
priority. It is deliberately not ordered before the display manager, so a slow
restore never holds up the desktop; apps may appear a minute or two after login.
Enabling it is a build step: `build-root.sh` must link it into
`multi-user.target.wants` (the same way it links `fz-persist.service`) and install
`/usr/local/sbin/fz-app` with mode 755. This repository cannot carry that symlink,
because it is maintained on Windows, where such a link cannot be created.

`pacman -Syu` is not run by `restore`; the base image stays as shipped.

## Security

The partition is plain ext4 with no encryption: anyone who has the stick can read
everything on it, including Wi-Fi passwords, browser sessions and tokens, personal
files and the package cache. Use it only on media you control, and change passwords
if the stick is lost. The record files themselves contain package and application
names only.

**The partition is also trusted completely.** `fz-persist` only accepts a partition
labelled `FROODZ_PERSIST` that is on the same physical disk as the booted medium
(`/run/archiso/bootmnt`), checked through the block-device parent disk (sysfs/lsblk),
not through `/dev/disk/by-label`. A labelled partition on any other attached drive is
ignored and the session stays RAM-only. Labels and file system UUIDs can be copied, so
the parent disk is what stops a drive prepared by someone else from running programs
with administrator rights. If the boot medium cannot be determined or its source is not
a block device, `fz-persist` refuses and stays RAM-only. The explicit kernel option
`fz_persist_uuid=<filesystem uuid>` is only for the emulator test harness (it accepts
exactly one labelled partition or disk with that UUID on another disk, refuses zero or
two matches, and rejects malformed values); no shipped menu entry uses it, and only the
person at the keyboard controls the boot line. **This rule has not yet been tested on
the laptop**; so far only unit tests with simulated disk lists cover it. The partition is still
unencrypted.

## Size

4 GB is the minimum for a usable partition, 8 GB is comfortable for the home plus
Waydroid plus a few Flatpak apps, and 16-32 GB leaves room for the Nix store and a
large package cache. The pacman cache grows with every install and is what makes an
offline restore possible, so do not empty it while you rely on that. If space runs
out, remove apps you no longer need with `fz-app remove` first, then delete old
packages from `<partition>/pacman-pkg` (and the matching lines in the record) rather
than the whole directory.

## Honest limitation

Reinstalling pacman packages into a running live system is a partial upgrade. The
cache holds the versions that were installed before, so a normal restore puts back
exactly those builds, but any package that replaces a library the running desktop or
another app already uses can fail to install or break that app until the next boot,
and a package whose cached version no longer matches a newer base image can conflict
with it. It is safe for leaf programs without library conflicts; expect to reboot
after a large restore and check `fz-app list` and the restore log if something is
missing. Flatpak applications are self-contained and do not have this problem.

## Troubleshooting

- `fz-app status` prints `persistent: no`: the stick was booted without
  `fz_persist=1`, the label is wrong (`lsblk -f`), the partition is on another disk, or
  the mount failed (`journalctl -u fz-persist`).
- `install` exits 4: nothing is mounted at `/run/fz-persist`; use `--ram` or fix the
  boot option.
- `restore` exits 6: read `<partition>/apps/restore.log`; `pacman:NAME FAILED` means
  the package was not in the cache and either the network was down or the package no
  longer exists.
- `fz-app remove` exits 3: the name is not in the record (it was installed by hand,
  or with `--ram`).
- `fz-app appimage` exits 3: the file is missing or does not start with the ELF
  header (a plain shell script, a zip or a .deb is not an AppImage).
- A wrong or missing display of bound directories in `status` only reflects what is
  mounted in the running session; it does not modify anything.
