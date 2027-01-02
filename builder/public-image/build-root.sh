#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Root build of dev.2: Phase 1 root minus Falkon, plus the fixes from the first laptop test (rootfs-overlay/), without unpacking to disk.
#   public root squashfs (read-only) + overlay (upper layer in a loop-mounted file) -> pacman installs the packages -> mksquashfs of the merged view.
# Output: D:\FroodzOS-build\airootfs-${OUTNAME:-r4}.sfs. Needs sudo, an ARM64 builder, network access to the Arch Linux ARM mirror.
set -euo pipefail
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IDENTITY="$SCRIPT_DIR/release_identity.py"
EPOCH_SET=0
case "${FZ_EPOCH:-}" in
  '') ;;
  *[!0-9]*) echo "FZ_EPOCH must be digits only (seconds since 1970)"; exit 2 ;;
  *) EPOCH_SET=1 ;;
esac
if [ "$EPOCH_SET" = 1 ]; then
  sq_help=$(mksquashfs -help-all 2>&1 || true)
  case "$sq_help" in
    *'-mkfs-time'*) ;;
    *) echo "mksquashfs lacks -mkfs-time (checked mksquashfs -help-all); upgrade squashfs-tools or unset FZ_EPOCH"; exit 2 ;;
  esac
fi
OUTDIR=/mnt/d/FroodzOS-build
LOWERSFS=${LOWERSFS:-$OUTDIR/airootfs-phase1.sfs}
PINSHA=${PINSHA:-22dde19c5a9e0b2a6e00f30cce7d0866d08159e1127871793553cd0478d1aacf}
# PKGS: extra packages for this build (space separated).  The 0.4 device-check additions are listed,
# one package per line with a reason, in pkgs-0.4-extra.txt next to this script; use them with
#   PKGS="$(sed 's/#.*//' "$SCRIPT_DIR/pkgs-0.4-extra.txt" | xargs)" FZ_ADD_ONLY=1 ...
PKGS="${PKGS:-}"
VER_ID=${VER_ID:-0.1.0-dev.2}
BUILD_ID=${BUILD_ID:-maverick-public-dev-20261113.3}
test "$(sha256sum "$LOWERSFS" | cut -d' ' -f1)" = "$PINSHA" || { echo "input root does not match the pin"; exit 2; }
BASE=/home/builder/ovl-$(date +%s); mkdir -p "$BASE"/{lower,tmp,merged,gnupg}
cleanup() {
  for m in merged/dev merged/proc merged/sys merged; do sudo umount "$BASE/$m" 2>/dev/null || true; done
  sudo umount "$BASE/tmp" 2>/dev/null || true
  sudo umount "$BASE/lower" 2>/dev/null || true
}
trap cleanup EXIT
sudo mount -t squashfs -o loop,ro "$LOWERSFS" "$BASE/lower"
# upper layer: a sparse ext4 image on C: (keeps the builder's VHDX on D: from growing); delete the file afterwards
UPPERIMG=$OUTDIR/upper-layer-$(date +%s).img
test ! -e "$UPPERIMG" || { echo "$UPPERIMG exists: delete it first"; exit 3; }
truncate -s 8G "$UPPERIMG"; mkfs.ext4 -q -O ^has_journal "$UPPERIMG"
sudo mount -o loop "$UPPERIMG" "$BASE/tmp"
sudo mkdir -p "$BASE/tmp/upper" "$BASE/tmp/work"
sudo chown root:root "$BASE/tmp/upper"; sudo chmod 555 "$BASE/tmp/upper"
sudo mount -t overlay overlay -o lowerdir="$BASE/lower",upperdir="$BASE/tmp/upper",workdir="$BASE/tmp/work" "$BASE/merged"
sudo mount --bind /dev "$BASE/merged/dev"; sudo mount -t proc proc "$BASE/merged/proc"; sudo mount -t sysfs sysfs "$BASE/merged/sys"
# pacman configuration: the image's repositories with the builder's working mirrors
cat > "$BASE/pacman.conf" <<'EOF'
[options]
HoldPkg     = pacman glibc
Architecture = aarch64
CheckSpace
ParallelDownloads = 5
SigLevel    = Required DatabaseOptional
LocalFileSigLevel = Required
[core]
Server = http://mirror.archlinuxarm.org/$arch/$repo
Server = https://de3.mirror.archlinuxarm.org/$arch/$repo
[extra]
Server = http://mirror.archlinuxarm.org/$arch/$repo
Server = https://de3.mirror.archlinuxarm.org/$arch/$repo
[alarm]
Server = http://mirror.archlinuxarm.org/$arch/$repo
Server = https://de3.mirror.archlinuxarm.org/$arch/$repo
[aur]
Server = http://mirror.archlinuxarm.org/$arch/$repo
Server = https://de3.mirror.archlinuxarm.org/$arch/$repo
EOF
mkdir -p "$OUTDIR/pkgcache"
if [ "$EPOCH_SET" = 1 ]; then
  # keep pacman's keyring writes (random seed, trustdb) outside the image; signature checks stay as configured above
  sudo cp -a "$BASE/merged/etc/pacman.d/gnupg/." "$BASE/gnupg/"
  sudo chown root:root "$BASE/gnupg"
  sudo chmod 700 "$BASE/gnupg"
  PAC="sudo pacman --config $BASE/pacman.conf --root $BASE/merged --dbpath $BASE/merged/var/lib/pacman --gpgdir $BASE/gnupg --cachedir $OUTDIR/pkgcache --logfile /dev/null"
else
  PAC="sudo pacman --config $BASE/pacman.conf --root $BASE/merged --dbpath $BASE/merged/var/lib/pacman --gpgdir $BASE/merged/etc/pacman.d/gnupg --cachedir $OUTDIR/pkgcache"
fi
if [ -n "${FZ_PLAN_ONLY:-}" ]; then
  # refresh the sync databases (the image's are older than the mirror) and show what a full upgrade plus the packages would do
  $PAC -Sy --noconfirm > /dev/null 2>&1 || true
  $PAC -Su --needed --print --print-format '%n %v %s' $PKGS > "$OUTDIR/${OUTNAME:-r4}-plan.txt" 2>&1 || true
  $PAC -Qu 2>/dev/null | wc -l | sed 's/^/upgradable installed packages: /'
  awk '{n++; s+=$3} END {printf "plan: %d packages, download %.0f MB\n", n, s/1e6}' "$OUTDIR/${OUTNAME:-r4}-plan.txt"
  for p in $PKGS; do
    if $PAC -Su --needed --print --print-format '%n' $p 2>/dev/null | grep -qx 'qt6-webengine'; then echo "pulls qt6-webengine: $p"; fi
  done
  exit 0
fi
echo "install start $(date -u +%T)"
# Falkon aborts under the kernel's user-namespace restriction and the project chose Chromium instead; -s also removes dependencies nothing else needs
# FZ_SKIP_PACMAN=1: overlay-only revision (no package changes, no system upgrade): keeps the tested package set byte for byte
if [ -n "${FZ_SKIP_PACMAN:-}" ]; then
  echo "FZ_SKIP_PACMAN set: package set of the input root is kept unchanged"
elif [ -n "${FZ_ADD_ONLY:-}" ]; then
  # FZ_ADD_ONLY=1: install only PKGS (and the dependencies they need) without upgrading the rest of the system, so the tested
  # desktop and graphics stack stays as it is; review the file-listing delta of the result (sfs-delta.py) for changed libraries
  echo "FZ_ADD_ONLY set: installing only: $PKGS"
  $PAC -Sy --noconfirm > /dev/null 2>&1 || true
  $PAC -S --needed --noconfirm --ignore linux-firmware $PKGS 2>&1 | tail -n 60
else
$PAC -Rns --noconfirm falkon 2>&1 | tail -n 8 || true   # already gone when the input root is a later build (r10 and newer)
# full system upgrade together with the new packages: a partial upgrade is not supported on Arch
$PAC -Syu --needed --noconfirm --ignore linux-firmware $PKGS 2>&1 | tail -n 60
fi
# FZ_SLIM=1 (dev.16): take out what the owner decided not to ship and add VLC as the one media player. No system upgrade: only VLC and the
# dependencies it still needs are installed, so the tested desktop and graphics stack stays as it is.
#   removed: LibreOffice (Microsoft 365 for the web is the office suite; a real Office through Wine is a later step), Elisa, Haruna and mpv (VLC replaces them),
#   Git, the PDF thumbnailer (Okular and Ghostscript stay). Qt WebEngine stays: Discover needs it through qt6-webview.
if [ -n "${FZ_SLIM:-}" ]; then
  echo "FZ_SLIM set: removing libreoffice-fresh elisa haruna mpvqt mpv git kdegraphics-thumbnailers, installing vlc and its ffmpeg plugin"
  $PAC -Rns --noconfirm libreoffice-fresh elisa haruna mpvqt mpv git kdegraphics-thumbnailers 2>&1 | tail -n 25
  $PAC -Sy --noconfirm > /dev/null 2>&1 || true
  $PAC -S --needed --noconfirm --ignore linux-firmware vlc vlc-plugin-ffmpeg 2>&1 | tail -n 25
  for p in libreoffice-fresh elisa haruna mpv git; do $PAC -Q $p > /dev/null 2>&1 && { echo "SLIM FAILED: $p is still installed"; exit 6; }; done
  $PAC -Q vlc vlc-plugin-ffmpeg kate okular > /dev/null || { echo "SLIM FAILED: vlc, vlc-plugin-ffmpeg, kate or okular missing"; exit 6; }
fi
if [ "$EPOCH_SET" = 1 ]; then
  # fixed install date for packages whose database entry was written in this run (copied up into the upper layer)
  if sudo test -d "$BASE/tmp/upper/var/lib/pacman/local"; then
    sudo find "$BASE/tmp/upper/var/lib/pacman/local" -name desc -type f 2>/dev/null | while IFS= read -r f; do
      rel=${f#"$BASE/tmp/upper/"}
      sudo sed -i "/^%INSTALLDATE%$/{n;s/.*/$FZ_EPOCH/}" "$BASE/merged/$rel"
    done
  fi
  # volatile files: keep machine-id empty (if the input root has it) and ship no random seed
  if sudo test -f "$BASE/merged/etc/machine-id"; then sudo truncate -s 0 "$BASE/merged/etc/machine-id"; fi
  sudo rm -f "$BASE/merged/var/lib/systemd/random-seed"
fi
echo "install done $(date -u +%T)"
OVL=${OVL:-/mnt/d/FroodzOS-ARM64/publication/20261110-revamp/repository/builder/public-image/rootfs-overlay}
for f in etc/sysctl.d/90-froodzos-userns.conf etc/sudoers.d/froodzos-live etc/systemd/system/fz-password.service etc/systemd/system/fz-password-apply.service etc/systemd/system/getty@tty1.service.d/95-fz-no-root-autologin.conf etc/systemd/system/getty@tty2.service.d/95-fz-no-root-autologin.conf usr/local/sbin/fz-password usr/local/sbin/fz-getty-autologin etc/froodzos/firewall.nft etc/systemd/system/fz-firewall.service usr/local/sbin/fz-firewall usr/local/bin/fz-mount-image usr/share/applications/fz-mount-image.desktop usr/local/sbin/fz-smartlog etc/systemd/system/fz-smartlog.service etc/xdg/powerdevilrc etc/xdg/kwalletrc usr/share/applications/fz-smartlog-now.desktop usr/local/sbin/fz-backlight-max usr/local/sbin/fz-kexec-uki usr/local/sbin/fz-stick-autorun etc/systemd/system/fz-stick-autorun.service usr/local/sbin/fz-persist etc/systemd/system/fz-persist.service usr/local/sbin/fz-bootmnt-ro etc/systemd/system/fz-bootmnt-ro.service usr/local/sbin/fz-fan usr/local/sbin/fz-fan-helper etc/systemd/system/fz-fan-helper.service usr/local/bin/fz-wine-probe usr/share/fz-wine-probe/programs.tsv usr/local/sbin/fz-thermal-guard usr/local/lib/fz-thermal-guard/fz_thermal_guard.py etc/froodzos/thermal-guard.conf etc/systemd/system/fz-thermal-guard.service usr/local/sbin/fz-waydroid usr/local/sbin/fz-sound-setup etc/systemd/system/fz-sound-setup.service etc/systemd/system/fz-sound-setup.timer usr/local/bin/fz-swap-lr usr/share/applications/fz-sound-setup.desktop etc/udev/rules.d/90-froodzos-internal-ro.rules etc/systemd/system/fz-internal-disk-ro.service usr/local/sbin/fz-internal-disk-ro etc/polkit-1/rules.d/90-froodzos-mount-internal.rules etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf etc/systemd/logind.conf.d/90-froodzos-nosuspend.conf etc/systemd/system/fz-touchpad.service.d/10-native-driver.conf etc/environment.d/90-froodzos.conf etc/systemd/system/fz-backlight-max.service etc/modules-load.d/90-froodzos-dsp.conf etc/modprobe.d/90-froodzos-bluetooth.conf usr/local/bin/helium usr/share/applications/helium.desktop etc/systemd/system/NetworkManager.service.d/10-froodzos-stop.conf etc/systemd/system/iio-sensor-proxy.service.d/10-froodzos-stop.conf etc/systemd/system/iio-sensor-proxy.service.d/20-froodzos-skip.conf etc/systemd/system/kestrel-usb-log.service.d/10-froodzos-stop.conf usr/share/alsa/ucm2/Qualcomm/x1e80100/LENOVO-Ideapad-3.conf usr/share/alsa/ucm2/Qualcomm/x1e80100/Ideapad-3-HiFi.conf usr/local/sbin/fz-smartlog-write usr/local/sbin/fz-record-on usr/local/sbin/fz-record-journald usr/local/sbin/fz-debug usr/local/sbin/fz-term-record usr/local/sbin/fz-ui-capture usr/lib/systemd/system-sleep/90-fz-record usr/local/lib/fz-term-record/render.py usr/local/lib/fz-term-record/fz_term_redact.py etc/fz-term-record.bash etc/profile.d/99-fz-term-record.sh usr/share/konsole/FroodzOS.profile etc/xdg/kcminputrc etc/xdg/konsolerc etc/tmpfiles.d/fz-term-record.conf etc/sysctl.d/90-froodzos-record.conf etc/systemd/journald.conf.d/90-froodzos-record.conf etc/systemd/coredump.conf.d/90-froodzos.conf etc/systemd/system/fz-record-journald.service etc/systemd/system/fz-record-kernel.service etc/systemd/system/fz-debug-boot.service etc/systemd/system/fz-ui-capture.service etc/systemd/system/fz-ui-shots.service etc/systemd/system/fz-ui-shots.timer etc/systemd/system/fz-waydroid-logcat.service etc/xdg/QtProject/qtlogging-froodzos-full.ini etc/xdg/plasma-workspace/env/90-froodzos-ui-record.sh usr/local/lib/fz-smartlog/fz_smartlog/__init__.py usr/local/lib/fz-smartlog/fz_smartlog/__main__.py usr/local/lib/fz-smartlog/fz_smartlog/config.py usr/local/lib/fz-smartlog/fz_smartlog/dest.py usr/local/lib/fz-smartlog/fz_smartlog/index.py usr/local/lib/fz-smartlog/fz_smartlog/redact.py usr/local/lib/fz-smartlog/fz_smartlog/snapshot.py usr/local/lib/fz-smartlog/fz_smartlog/supervisor.py usr/local/lib/fz-smartlog/fz_smartlog/writer.py usr/local/sbin/fz-addon usr/local/bin/fz-webapp usr/local/bin/fz-wine-run usr/local/bin/fz-open usr/local/bin/fz-open-test usr/local/bin/fz-help usr/local/lib/fz-first-run-help/fz-first-run-help usr/local/sbin/fz-app usr/local/bin/fz-accept usr/local/bin/fz-powercheck usr/local/bin/fz-04-all etc/systemd/system/fz-04-all-resume.service usr/local/bin/fz-04-autorun usr/local/sbin/fz-return etc/systemd/system/fz-return.service etc/systemd/system/reboot.target.d/50-fz-return.conf etc/systemd/system/poweroff.target.d/50-fz-return.conf usr/local/bin/fz-test-queue etc/systemd/system/fz-04-autorun.service etc/systemd/system/fz-04-recovery-autorun.service usr/local/bin/fz-04-boot1 usr/local/bin/fz-04-boot2 usr/local/bin/fz-04-recovery usr/local/bin/fz-05-load usr/local/lib/fz-diag/fz_diag.py usr/local/lib/fz-diag/fz_progress.py usr/local/bin/fz-waydroid-ui etc/systemd/system/waydroid-container.service.d/10-fz-initialised.conf usr/share/applications/fz-accept.desktop usr/share/applications/fz-open-anything.desktop usr/share/kio/servicemenus/fz-open-anything.desktop etc/systemd/system/fz-app-restore.service etc/xdg/autostart/org.kde.discover.notifier.desktop etc/xdg/autostart/fz-first-run-help.desktop usr/share/applications/fz-open-windows.desktop usr/share/applications/fz-web-word.desktop usr/share/applications/fz-web-excel.desktop usr/share/applications/fz-web-powerpoint.desktop usr/share/applications/fz-web-onenote.desktop usr/share/applications/fz-web-outlook.desktop usr/share/applications/fz-web-teams.desktop usr/share/applications/fz-web-onedrive.desktop etc/froodzos/update.pub usr/local/sbin/fz-update etc/systemd/system/fz-update-mark-good.service usr/local/bin/fz-update-cycle etc/systemd/system/fz-update-cycle.service usr/local/sbin/fz-device usr/local/bin/fz-device-report usr/local/sbin/fz-install usr/local/sbin/fz-private usr/local/share/froodzos/devices/lenovo-83n3/device.json usr/local/share/froodzos/devices/virt/device.json usr/local/share/froodzos/devices/unknown/device.json usr/local/sbin/fz-screen etc/udev/rules.d/90-froodzos-speaker-bus.rules; do
  mode=644; case "$f" in etc/sudoers.d/froodzos-live) mode=440 ;; usr/local/sbin/fz-password|usr/local/sbin/fz-screen|usr/local/sbin/fz-device|usr/local/bin/fz-device-report|usr/local/sbin/fz-install|usr/local/sbin/fz-private|usr/local/sbin/fz-update|usr/local/sbin/fz-return|usr/local/sbin/fz-getty-autologin|usr/local/bin/fz-mount-image|usr/local/sbin/fz-smartlog|usr/local/sbin/fz-backlight-max|usr/local/sbin/fz-kexec-uki|usr/local/sbin/fz-stick-autorun|usr/local/sbin/fz-persist|usr/local/sbin/fz-firewall|usr/local/sbin/fz-bootmnt-ro|usr/local/sbin/fz-fan|usr/local/sbin/fz-fan-helper|usr/local/bin/fz-wine-probe|usr/local/sbin/fz-thermal-guard|usr/local/sbin/fz-internal-disk-ro|usr/local/sbin/fz-sound-setup|usr/local/sbin/fz-waydroid|usr/local/bin/fz-waydroid-ui|usr/local/bin/fz-swap-lr|usr/local/bin/helium|usr/local/sbin/fz-smartlog-write|usr/local/sbin/fz-record-on|usr/local/sbin/fz-record-journald|usr/local/sbin/fz-debug|usr/local/sbin/fz-term-record|usr/local/sbin/fz-ui-capture|usr/lib/systemd/system-sleep/90-fz-record|usr/local/lib/fz-term-record/render.py|usr/local/bin/fz-webapp|usr/local/bin/fz-wine-run|usr/local/sbin/fz-addon|usr/local/bin/fz-open|usr/local/bin/fz-open-test|usr/local/bin/fz-help|usr/local/lib/fz-first-run-help/fz-first-run-help|usr/local/sbin/fz-app|usr/local/bin/fz-accept|usr/local/bin/fz-powercheck|usr/local/bin/fz-04-all|usr/local/bin/fz-04-autorun|usr/local/bin/fz-test-queue|usr/local/bin/fz-04-boot1|usr/local/bin/fz-04-boot2|usr/local/bin/fz-04-recovery|usr/local/bin/fz-05-load|usr/local/bin/fz-update-cycle) mode=755;; esac
  sudo install -D -m "$mode" -o root -g root "$OVL/$f" "$BASE/merged/$f"
done
if sudo test -f "$BASE/merged/usr/share/applications/Waydroid.desktop"; then
  sudo install -D -m 644 -o root -g root "$OVL/usr/share/applications/Waydroid.desktop" "$BASE/merged/usr/share/applications/Waydroid.desktop"
fi
# sound: the ALSA card of this laptop is named X1E80100-LENOVO-Ideapad-3 (by short name and by long name) and matches no stock UCM profile
UCD="$BASE/merged/usr/share/alsa/ucm2/conf.d/x1e80100"
sudo ln -sf ../../Qualcomm/x1e80100/LENOVO-Ideapad-3.conf "$UCD/X1E80100-LENOVO-Ideapad-3.conf"
sudo ln -sf ../../Qualcomm/x1e80100/LENOVO-Ideapad-3.conf "$UCD/LENOVO-83N3-IdeaPadSlim315Q8X10-LNVNB161216.conf"
# topology: the T14s class (2 WSA speakers, 2 mics, WCD headset) uses the Romulus topology; with the Yoga Slim 7x one the ADSP rejected GRAPH_START
# (owner-tested 2026-11-19: Romulus plays through the speakers). The ADSP firmware itself is still the laptop's own and is not shipped.
sudo ln -sf X1E80100-Romulus-tplg.bin "$BASE/merged/usr/lib/firmware/qcom/x1e80100/X1E80100-LENOVO-Ideapad-3-tplg.bin"
# live-fix tools: the device-tree fix-up (needs dtc, installed through PKGS) next to the kexec helper
sudo install -D -m 755 -o root -g root "$OVL/../fz-dtb-fixup.py" "$BASE/merged/usr/local/sbin/fz-dtb-fixup.py"
sudo mkdir -p "$BASE/merged/etc/systemd/system/multi-user.target.wants"
# smartlog v3 starts in sysinit (before basic.target) so the boot is recorded from the start; the recording-only units do nothing without fz_record=full
sudo rm -f "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-smartlog.service"
sudo mkdir -p "$BASE/merged/etc/systemd/system/sysinit.target.wants" "$BASE/merged/etc/systemd/system/timers.target.wants"
for u in fz-smartlog fz-record-journald fz-record-kernel; do sudo ln -sf ../$u.service "$BASE/merged/etc/systemd/system/sysinit.target.wants/$u.service"; done
# before systemd-udevd: the internal NVMe disk must be read-only before udev, udisks2 or a desktop can act on it
sudo ln -sf ../fz-internal-disk-ro.service "$BASE/merged/etc/systemd/system/sysinit.target.wants/fz-internal-disk-ro.service"
for u in fz-debug-boot fz-ui-capture fz-waydroid-logcat; do sudo ln -sf ../$u.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/$u.service"; done
# update slots (0.6): enable mark-good only for an image built with the two-slot switch (FZ_SLOTS=1)
if [ "${FZ_SLOTS:-0}" = 1 ]; then
  for u in fz-update-mark-good fz-update-cycle; do sudo ln -sf ../$u.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/$u.service"; done
  echo "update slots: fz-update-mark-good.service enabled"
fi
if [ -n "${FZ_UPDATE_PUB:-}" ]; then
  sudo install -D -m 644 -o root -g root "$FZ_UPDATE_PUB" "$BASE/merged/etc/froodzos/update.pub"
  echo "update key installed: $(sha256sum "$FZ_UPDATE_PUB" | cut -d' ' -f1)"
fi
sudo ln -sf ../fz-ui-shots.timer "$BASE/merged/etc/systemd/system/timers.target.wants/fz-ui-shots.timer"
# terminal recorder hook: Arch non-login interactive bash only reads /etc/bash.bashrc; the hook is a no-op without fz_record=full
BR="$BASE/merged/etc/bash.bashrc"
sudo grep -q "fz-term-record.bash" "$BR" || printf '%s
' "# FroodzOS terminal capture (armed only by fz_record=full)" "[ -r /etc/fz-term-record.bash ] && . /etc/fz-term-record.bash" | sudo tee -a "$BR" >/dev/null

sudo ln -sf ../fz-backlight-max.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-backlight-max.service"
sudo ln -sf ../fz-stick-autorun.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-stick-autorun.service"
# The own-password feature is parked until 0.9 (owner decision 2026-12-28: on the laptop the question was not visible).  FZ_OWN_PASSWORD=1 builds it in.
# Without it the image keeps the 0.4 behaviour: user live with the documented password and password-free sudo.
if [ "${FZ_OWN_PASSWORD:-0}" = 1 ]; then
# the shared password and the password-free rule of older images are taken out; the build stops if either is still there
for u in fz-password-apply fz-password; do sudo ln -sf ../$u.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/$u.service"; done
sudo rm -f "$BASE/merged/etc/sudoers.d/live" "$BASE/merged/etc/shadow-"
sudo sed -i 's/^live:[^:]*:/live:!:/' "$BASE/merged/etc/shadow"
[ "$(sudo awk -F: '$2 !~ /^[!*]/ { print $1 }' "$BASE/merged/etc/shadow")" = "" ] || { echo "an account in the image still has a password"; exit 7; }
[ "$(sudo awk -F: '$1 == "live" { print $2 }' "$BASE/merged/etc/shadow")" = "!" ] || { echo "the live account is not locked"; exit 7; }
sudo grep -rhE '^[^#]*NOPASSWD:[[:space:]]*ALL' "$BASE/merged/etc/sudoers" "$BASE/merged/etc/sudoers.d" && { echo "a password-free sudo rule is still in the image"; exit 7; }
sudo visudo -cf "$BASE/merged/etc/sudoers.d/froodzos-live" || exit 7
echo "own password: live is locked, no password-free sudo"
else
sudo rm -f "$BASE/merged/etc/sudoers.d/froodzos-live" "$BASE/merged/etc/shadow-"
for u in fz-password-apply fz-password; do sudo rm -f "$BASE/merged/etc/systemd/system/multi-user.target.wants/$u.service"; done
[ "$(sudo awk -F: '$2 !~ /^[!*]/ { print $1 }' "$BASE/merged/etc/shadow")" = live ] || { echo "an account other than live has a password, or live has none"; exit 7; }
sudo grep -qE '^live[[:space:]].*NOPASSWD:[[:space:]]*ALL' "$BASE/merged/etc/sudoers.d/live" || { echo "live has no administrator rights"; exit 7; }
sudo visudo -cf "$BASE/merged/etc/sudoers.d/live" || exit 7
echo "own-password feature parked, administrator rights as in 0.4"
fi
sudo ln -sf ../fz-firewall.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-firewall.service"
sudo ln -sf ../fz-persist.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-persist.service"
sudo ln -sf ../fz-app-restore.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-app-restore.service"
sudo ln -sf ../fz-bootmnt-ro.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-bootmnt-ro.service"
# thermal guard: cap the CPU before the kernel's 115 C trip; enabled at boot and restarted on failure
sudo ln -sf ../fz-thermal-guard.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-thermal-guard.service"
# fan control for the 83N3: the firmware left the fan at 0 RPM under load; the unit skips every other computer
sudo ln -sf ../fz-fan-helper.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-fan-helper.service"
# one-boot test (fz-04-all): the resume unit only does anything when the first half left its state file on the persistent partition
sudo ln -sf ../fz-04-all-resume.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-04-all-resume.service"
# automatic start from Windows (fz-04-autorun): does nothing without fz_test_autorun=1 on the kernel line and a request file on the stick
sudo ln -sf ../fz-04-autorun.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-04-autorun.service"
# opt-in recovery leg (fz-04-recovery-autorun): does nothing without fz_recovery_autorun=1 and a pending request
sudo ln -sf ../fz-04-recovery-autorun.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-04-recovery-autorun.service"
# an unattended start (fz_return=1 on the kernel line) always comes back to Windows; manual starts never carry the flag
sudo ln -sf ../fz-return.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-return.service"
# Bluetooth (0.4): when the bluez package is in the root (PKGS, see pkgs-0.4-extra.txt) the daemon starts at boot and answers on D-Bus
# (what `systemctl enable bluetooth` does, plus multi-user.target so the device check sees it); without the package nothing changes
if sudo test -f "$BASE/merged/usr/lib/systemd/system/bluetooth.service"; then
  sudo ln -sf /usr/lib/systemd/system/bluetooth.service "$BASE/merged/etc/systemd/system/multi-user.target.wants/bluetooth.service"
  sudo mkdir -p "$BASE/merged/etc/systemd/system/bluetooth.target.wants"
  sudo ln -sf /usr/lib/systemd/system/bluetooth.service "$BASE/merged/etc/systemd/system/bluetooth.target.wants/bluetooth.service"
  sudo ln -sf /usr/lib/systemd/system/bluetooth.service "$BASE/merged/etc/systemd/system/dbus-org.bluez.service"
  echo "bluetooth.service enabled"
fi
# pinned rebuilt kernel (0.4): FZ_KERNEL_BACKSTOP_FILE is a small key=value file written by build-candidate.sh; the device check
# fz-powercheck --expect-kernel-backstop compares it with the running kernel's uname -v
if [ -n "${FZ_KERNEL_BACKSTOP_FILE:-}" ]; then
  test -s "$FZ_KERNEL_BACKSTOP_FILE" || { echo "FZ_KERNEL_BACKSTOP_FILE is empty or missing"; exit 5; }
  sudo install -D -m 644 -o root -g root "$FZ_KERNEL_BACKSTOP_FILE" "$BASE/merged/etc/froodzos/kernel-backstop"
  echo "kernel backstop pin installed"
fi
# newer kernel (0.5, separate test entry): its modules live next to the proven kernel's, and it has its own pin
if [ -n "${FZ_NEXT_KERNEL_DIR:-}" ]; then
  rel=$(sed -n 's/^release=//p' "$FZ_NEXT_KERNEL_DIR/next.env")
  case "$rel" in ''|*[!A-Za-z0-9._-]*) echo "no usable release in next.env"; exit 5 ;; esac
  sudo test ! -e "$BASE/merged/usr/lib/modules/$rel" || { echo "modules of $rel are already in the root"; exit 5; }
  sudo tar -xf "$FZ_NEXT_KERNEL_DIR/modules-next.tar" -C "$BASE/merged" --no-same-owner --no-overwrite-dir
  sudo depmod -b "$BASE/merged" "$rel"
  sudo test -s "$BASE/merged/usr/lib/modules/$rel/modules.dep.bin" || { echo "depmod did not index $rel"; exit 5; }
  sudo install -D -m 644 -o root -g root "$FZ_NEXT_KERNEL_PIN" "$BASE/merged/etc/froodzos/kernel-backstop-$rel"
  echo "newer kernel $rel installed"
fi
# the sound set-up runs from a timer (fz_sound=1 only): a oneshot unit inside the boot transaction coincided with the desktop failing to start in laptop tests (dev.5, entry 2)
sudo rm -f "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-sound-setup.service"
sudo mkdir -p "$BASE/merged/etc/systemd/system/timers.target.wants"
sudo ln -sf ../fz-sound-setup.timer "$BASE/merged/etc/systemd/system/timers.target.wants/fz-sound-setup.timer"
# clock: the laptop has no usable RTC after a cold start; enable network time (what `systemctl enable systemd-timesyncd` does)
sudo mkdir -p "$BASE/merged/etc/systemd/system/sysinit.target.wants"
sudo ln -sf /usr/lib/systemd/system/systemd-timesyncd.service "$BASE/merged/etc/systemd/system/sysinit.target.wants/systemd-timesyncd.service"
sudo ln -sf /usr/lib/systemd/system/systemd-timesyncd.service "$BASE/merged/etc/systemd/system/dbus-org.freedesktop.timesync1.service"
# default applications: browser and disk images (appended to an existing /etc/xdg/mimeapps.list, else created)
M="$BASE/merged/etc/xdg/mimeapps.list"
if sudo test -f "$M"; then
  # (an input root built with this script already carries the lines: do not append them twice)
  sudo grep -q 'fz-mount-image' "$M" || grep -v '^\[Default Applications\]' "$OVL/etc/xdg-mimeapps-default.list" | sudo tee -a "$M" > /dev/null
else
  sudo install -D -m 644 -o root -g root "$OVL/etc/xdg-mimeapps-default.list" "$M"
fi
# browser: Helium (GPL-3.0, Chromium based), official linux-aarch64 release tarball, unmodified (Zen was dropped in dev.16 to make the image smaller)
BD=${BROWSER_DIR:-$OUTDIR/browsers-dl}
HEL_SHA=720b90b55c190c25069d2443f121a0c3c4fee705564060d7b8d3f219aa9e1ef0
test "$(sha256sum "$BD/helium-0.21.2.1-arm64_linux.tar.xz" | cut -d' ' -f1)" = "$HEL_SHA" || { echo "Helium tarball does not match the pin"; exit 4; }
sudo mkdir -p "$BASE/merged/opt"
if sudo test -x "$BASE/merged/opt/helium/helium"; then
  echo "Helium already in the input root (same pinned tarball): not unpacked again"
else
  sudo tar -xJf "$BD/helium-0.21.2.1-arm64_linux.tar.xz" -C "$BASE/merged/opt" --no-same-owner --no-same-permissions
  sudo mv "$BASE/merged/opt/helium-0.21.2.1-arm64_linux" "$BASE/merged/opt/helium"
fi
# dev.15 and older roots carry a second, identical copy of Helium inside /opt/helium (stored once by squashfs, but 410 MB of inodes) and Zen: remove both
sudo rm -rf "$BASE/merged/opt/helium/helium-0.21.2.1-arm64_linux" "$BASE/merged/opt/zen" "$BASE/merged/usr/share/licenses/zen-browser" "$BASE/merged/usr/local/bin/zen" "$BASE/merged/usr/share/applications/zen.desktop"
sudo chown -R root:root "$BASE/merged/opt/helium"
sudo chmod -R go-w "$BASE/merged/opt/helium"
# Helium ships every translation; keep English, Arabic and French (smaller image)
for f in "$BASE"/merged/opt/helium/locales/*.pak; do n=$(basename "$f" .pak); case "$n" in en-US*|en-GB*|ar*|fr*) ;; *) sudo rm -f "$f" ;; esac; done
sudo mkdir -p "$BASE/merged/usr/share/licenses/helium"
sudo install -m 644 "$BD/helium-LICENSE.txt" "$BASE/merged/usr/share/licenses/helium/LICENSE"
sudo install -m 644 "$BD/helium-LICENSE.ungoogled_chromium.txt" "$BASE/merged/usr/share/licenses/helium/LICENSE.ungoogled_chromium"
printf 'Helium 0.21.2.1 (arm64), GPL-3.0 with Chromium components (BSD-3-Clause and others), unmodified official release from https://github.com/imputnet/helium-linux/releases/tag/0.21.2.1 (tag object c594074e635a6567694017258e73cff8a8235424). Tarball sha256 %s, signature checked against key BE67 7C19 89D3 5EAB 2C5F 26C9 3516 01AD 01D6 378E. Source: https://github.com/imputnet/helium-linux and https://github.com/imputnet/helium (see also the FroodzOS source offer).
' "$HEL_SHA" | sudo tee "$BASE/merged/usr/share/licenses/helium/SOURCE" > /dev/null
sudo test -x "$BASE/merged/opt/helium/helium" && echo "helium present"; sudo test ! -e "$BASE/merged/opt/zen" && echo "zen gone"
sudo test ! -e "$BASE/merged/usr/bin/chromium" && echo "chromium absent"
# Windows compatibility layer (optional): Wine built from source in the builder (see docs/releases/WINDOWS-PROGRAMS.md), shipped as one tarball under /opt/wine.
# WINE_TAR=/path/to/fz-wine-<ver>-aarch64.tar.zst and WINE_SHA=<sha256> must both be set; without them the image has no Wine.
if [ -n "${WINE_TAR:-}" ]; then
  test "$(sha256sum "$WINE_TAR" | cut -d' ' -f1)" = "${WINE_SHA:-missing}" || { echo "Wine tarball does not match WINE_SHA"; exit 4; }
  sudo rm -rf "$BASE/merged/opt/wine"
  sudo tar --zstd -xf "$WINE_TAR" -C "$BASE/merged" --no-same-owner
  sudo chown -R root:root "$BASE/merged/opt/wine"; sudo chmod -R go-w "$BASE/merged/opt/wine"
  sudo mkdir -p "$BASE/merged/etc/binfmt.d"; sudo ln -sf /dev/null "$BASE/merged/etc/binfmt.d/wine.conf"   # never register PE files with binfmt_misc: the launcher asks first
  sudo test -x "$BASE/merged/opt/wine/bin/wine" && echo "wine present"
  sudo mkdir -p "$BASE/merged/usr/share/licenses/wine"
  [ -n "${WINE_LICENSE_DIR:-}" ] && sudo cp -r "$WINE_LICENSE_DIR"/. "$BASE/merged/usr/share/licenses/wine/"
fi
# the shared Windows base for this Wine, ready in the image (see make-wine-base.sh); FZ_WINE_BASE=0 leaves it out
if [ "${FZ_WINE_BASE:-1}" = 1 ] && sudo test -x "$BASE/merged/opt/wine/bin/wine"; then
  bash "$SCRIPT_DIR/make-wine-base.sh" "$BASE/merged"
else
  sudo rm -rf "$BASE/merged/opt/wine-base"
fi
sudo test ! -e "$BASE/merged/usr/bin/falkon" && echo "falkon gone"
if sudo test -x "$BASE/merged/usr/bin/udisksctl"; then echo "udisksctl present"; else echo "WARNING: no udisksctl"; fi
# identity: the codename follows the product version (release/codenames.json); etc/os-release may be a symlink
sudo python3 -B "$IDENTITY" --version "$VER_ID" --build-id "$BUILD_ID" \
  "$BASE/merged/etc/os-release" "$BASE/merged/usr/lib/os-release"
grep -E "^(PRETTY_NAME|VERSION|VERSION_ID|VERSION_CODENAME|BUILD_ID)=" "$BASE/merged/etc/os-release"
pacman --root "$BASE/merged" --dbpath "$BASE/merged/var/lib/pacman" -Q > "$OUTDIR/${OUTNAME:-r4}-installed.txt"
wc -l < "$OUTDIR/${OUTNAME:-r4}-installed.txt"
# optional size reduction (PRUNE=1): see prune-root.sh
if [ "${PRUNE:-0}" = 1 ]; then
  PRUNE_SH=${PRUNE_SH:-$(dirname "$0")/prune-root.sh}
  . "$PRUNE_SH"
  # leftovers of the removed packages are fine; check the files the session needs
  for f in usr/lib/firmware/ath12k usr/lib/firmware/qcom/x1e80100 opt/helium/helium usr/bin/vlc usr/bin/kate usr/local/sbin/fz-smartlog; do sudo test -e "$BASE/merged/$f" && echo "kept: $f" || echo "MISSING: $f"; done
  pacman --root "$BASE/merged" --dbpath "$BASE/merged/var/lib/pacman" -Q > "$OUTDIR/${OUTNAME:-r4}-installed.txt"
fi
# the shared-library cache is built here, so ldconfig.service (28 s on every live boot, measured 2026-11-18) is not needed at boot;
# packages installed in a running session still run ldconfig through their pacman hook
sudo ldconfig -r "$BASE/merged" && sudo test -s "$BASE/merged/etc/ld.so.cache" && echo "ld.so.cache built" || { echo "ldconfig failed"; exit 5; }
sudo ln -sf /dev/null "$BASE/merged/etc/systemd/system/ldconfig.service"
# release the bind mounts before squashing
for m in merged/dev merged/proc merged/sys; do sudo umount "$BASE/$m"; done
if [ "$EPOCH_SET" = 1 ]; then
  sudo rm -f "$BASE/merged/var/cache/ldconfig/aux-cache"   # ldconfig's own notes (inode numbers); it makes them again
  # Only what this run wrote and is newer than the fixed time gets the fixed time. Older dates stay: Python and font caches compare them.
  sudo find "$BASE/tmp/upper" -newermt "@$FZ_EPOCH" ! -type c -printf './%P\0' | (cd "$BASE/merged" && sudo xargs -0 -r touch -c -h -d "@$FZ_EPOCH")
fi
echo "mksquashfs start $(date -u +%T)"
if [ "$EPOCH_SET" = 1 ]; then
  sudo env -u SOURCE_DATE_EPOCH mksquashfs "$BASE/merged" "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs" -comp xz -b ${SQ_BLOCK:-524288} -Xdict-size 100% -noappend -no-progress -processors 4 -mkfs-time "$FZ_EPOCH" > /dev/null
else
  sudo mksquashfs "$BASE/merged" "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs" -comp xz -b ${SQ_BLOCK:-524288} -Xdict-size 100% -noappend -no-progress -processors 4 -mkfs-time 1794400000 > /dev/null
fi
echo "mksquashfs done $(date -u +%T)"
sudo chown "$(id -u):$(id -g)" "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs"
ls -l "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs"
sha256sum "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs" | tee "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs.sha256"
# the 8 GB scratch layer is not needed once the squashfs is written (leftovers filled the disk: four of them were found on 2026-11-29)
sudo umount "$BASE/merged" 2>/dev/null || true; sudo umount "$BASE/tmp" 2>/dev/null || true; rm -f "$UPPERIMG"
echo ROOT_BUILD_OK
