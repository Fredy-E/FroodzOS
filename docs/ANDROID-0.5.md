<!-- SPDX-License-Identifier: GPL-2.0-or-later -->
# Android preflight for 0.5

Run these two commands on the laptop, in the keep-files ("with sound") entry:

```
sudo modprobe configs
sudo fz-waydroid selftest --report /var/log/fz-waydroid-selftest.txt
```

`sudo modprobe configs` is only there to expose the kernel's build options as
`/proc/config.gz` (FroodzOS builds `CONFIG_IKCONFIG=m`, so the file is absent
until the module is loaded); it changes no setting. The selftest itself never
loads it.

Apart from the report file, the selftest changes nothing: it does not download an
image, run `waydroid init`, start a session or change a setting. It refuses a
report path that is a symlink, is not a regular file, or is non-empty and does not
start with `fz-waydroid selftest:`. An absent, empty or earlier report file is
rewritten, so the command can be re-run with the same path. The new report is
written beside it and renamed over it, so an interrupted run leaves the old file.

Exit codes: `0` ready (with or without warnings), `1` a blocker, `2` usage or an
unsafe report path. Each line starts with `fz-waydroid selftest:` and the last line
is `RESULT: READY`, `RESULT: READY (n warning(s))` or
`RESULT: BLOCKED (n blocker(s))`.

Warnings do not fail the test: images present but incomplete, images on the
keep-files partition that are not bound over `/var/lib/waydroid`, kernel options not
verified (no readable config; run `sudo modprobe configs` and re-run), less than
4 GB free when the images are already initialised, and no Wayland socket.

Checks: page size 4096; binder in `/proc/filesystems` or a non-empty `binder_linux.ko` file;
PSI at `/proc/pressure/memory`; cgroup v2 with the `memory pids cpuset` controllers
(the kernel-config check covers `CONFIG_CGROUP_FREEZER`); the
tools `waydroid`, `lxc-start`, `dnsmasq`, `nft`, `python3`; the required kernel
config options when a config file is readable and non-empty; the keep-files
partition at `/run/fz-persist`, with free space measured on `/var/lib/waydroid`
when that is a mount point and otherwise on `/run/fz-persist` (that filesystem
must be writable, and 4 GB is required before init); and whether `system.img` and
`vendor.img` already exist under `/var/lib/waydroid/images`.

`arch=` is read from `/var/lib/waydroid/waydroid.cfg` only when that file exists;
otherwise it is predicted by trying the `PER_LINUX32` personality. This prediction
is not the same as Waydroid's own probe, and any failure of the probe is reported
as `arm64_only`. The expected value is **`arm64_only`**; the normal `arm64` image is
larger. If the output says `arch=arm64` or `STOP`, do not run `fz-waydroid init`:
ask the owner before any larger download.

Android app data lives in `~/.local/share/waydroid/data` (persistent home), while
the images live in `/var/lib/waydroid` (the `FROODZ_PERSIST` partition). The test
does not prove Android boots, an app installs or launches, network works, or data
survives a reboot; those need the laptop.
