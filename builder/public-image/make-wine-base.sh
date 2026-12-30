#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Make the shared Windows base that fz-wine-run puts under every program, and add it to a root file system tree as
# /opt/wine-base/<key>, so that no computer has to create it (about 950 MB, minutes on a USB stick).
# The tree's own fz-wine-run creates it as the live user, in a throw-away view of the tree: own mount, PID, network and
# host-name namespaces, so neither the builder's files, its network nor its name can end up in it. Only the finished
# base is copied back. Its files stay owned by the live user: an overlay copies up only files that user owns.
# Nearly all files are byte for byte those of /opt/wine (squashfs stores them once); the rest are the registry and other
# small files Wine writes at set-up.
# Usage: make-wine-base.sh ROOT_TREE      (needs sudo; ROOT_TREE has /opt/wine, bubblewrap and the user "live")
set -euo pipefail
ROOT=$(realpath "${1:?root file system tree}")
HERE=$(dirname "$(realpath "$0")")
IMAGE_HOSTNAME=${IMAGE_HOSTNAME:-archlinux}

if [ "${FZ_BASE_NS:-}" != 1 ]; then
  test -x "$ROOT/opt/wine/bin/wine" || { echo "no Wine in $ROOT"; exit 2; }
  test -x "$ROOT/usr/local/bin/fz-wine-run" || { echo "no fz-wine-run in $ROOT"; exit 2; }
  uid=$(awk -F: '$1 == "live" {print $3}' "$ROOT/etc/passwd")
  gid=$(awk -F: '$1 == "live" {print $4}' "$ROOT/etc/passwd")
  test -n "$uid" || { echo "no user 'live' in $ROOT"; exit 2; }
  builder_name=$(uname -n)
  sudo rm -rf --one-file-system "$ROOT/opt/wine-base"   # never carry the base of an earlier Wine
  # the scratch space is on a real disk: an overlay cannot keep its changes on another overlay
  S=$(sudo mktemp -d /var/tmp/fzbase.XXXXXX)
  trap 'sudo rm -rf --one-file-system "$S"' EXIT
  sudo env FZ_BASE_NS=1 FZ_SCRATCH="$S" FZ_UID="$uid" FZ_GID="$gid" IMAGE_HOSTNAME="$IMAGE_HOSTNAME" \
    unshare --mount --pid --net --uts --fork --kill-child bash "$0" "$ROOT"
  made="$S/home/live/.local/share/fz-wine/base"
  key=$(sudo sh -c 'cd "$1" && ls -d ???????????? 2>/dev/null' sh "$made")
  [[ "$key" =~ ^[0-9a-f]{12}$ ]] || { echo "expected one base, got: $key"; exit 3; }
  sudo test -f "$made/$key.ready" -a -f "$made/$key/system.reg" || { echo "the base was not finished"; exit 3; }
  sudo test -d "$made/$key/drive_c/users/live" || { echo "the base has no Windows user 'live'"; exit 3; }
  # nothing of the builder may travel into the image: its name, its user, the Windows drives it sees, our work folders
  for word in "$builder_name" /mnt/d /mnt/c FroodzOS-build FroodzOS-ARM64 fzbase.; do
    # a builder with the same name as the image (Arch's default, archlinux) cannot be told apart from it
    if [ "${word,,}" = "${IMAGE_HOSTNAME,,}" ]; then continue; fi
    if sudo grep -rIliF -e "$word" "$made/$key" > /dev/null 2>&1; then
      echo "the base names the builder ('$word'):"; sudo grep -rIliF -e "$word" "$made/$key" | head -n 5; exit 4
    fi
  done
  if sudo find "$made/$key" -type l -printf '%l\n' | grep -qE '^/(mnt|var/tmp|run)/'; then
    echo "the base links to a path of the builder:"; sudo find "$made/$key" -type l -printf '%p -> %l\n' | grep -E -- '-> /(mnt|var/tmp|run)/' | head -n 5
    exit 4
  fi
  sudo install -d -m 755 -o root -g root "$ROOT/opt/wine-base"
  sudo cp -a "$made/$key" "$ROOT/opt/wine-base/$key"
  if [ -n "${FZ_EPOCH:-}" ]; then   # a repeatable build: no creation times and random ids in the registry
    D="$ROOT/opt/wine-base/$key"   # only root and the live user may enter it here
    sudo python3 -B "$HERE/fix-wine-registry.py" "$FZ_EPOCH" "${FZ_BUILD_ID:-$key}" "$D/system.reg" "$D/user.reg" "$D/userdef.reg"
  fi
  sudo chown -Rh "$uid:$gid" "$ROOT/opt/wine-base/$key"
  sudo chmod 755 "$ROOT/opt/wine-base/$key"
  echo "WINE_BASE_OK key=$key files=$(sudo find "$ROOT/opt/wine-base/$key" -type f | wc -l)" \
       "size_mb=$(sudo du -sm "$ROOT/opt/wine-base/$key" | cut -f1)"
  exit 0
fi

# ---- inside the new namespaces ----
mount --make-rprivate /
echo "$IMAGE_HOSTNAME" > /proc/sys/kernel/hostname   # this namespace's own name; the builder's stays as it is
test "$(uname -n)" = "$IMAGE_HOSTNAME" || { echo "could not set the host name in the namespace"; exit 5; }
W=/run/fzbase; mkdir -p $W; mount -t tmpfs tmpfs $W
mkdir -p $W/root "$FZ_SCRATCH/up" "$FZ_SCRATCH/work" "$FZ_SCRATCH/home/live"
mount -t overlay overlay -o lowerdir="$ROOT",upperdir="$FZ_SCRATCH/up",workdir="$FZ_SCRATCH/work" $W/root
R=$W/root
mount --bind "$FZ_SCRATCH/home" $R/home
chown "$FZ_UID:$FZ_GID" $R/home/live
mount -t proc proc $R/proc
mount -t sysfs -o ro sysfs $R/sys
mount -t tmpfs -o mode=755 tmpfs $R/dev
for n in null zero full random urandom tty; do touch $R/dev/$n; mount --bind /dev/$n $R/dev/$n; done
mkdir -p $R/dev/shm $R/dev/pts
mount -t tmpfs -o mode=1777 tmpfs $R/dev/shm
mount -t devpts -o newinstance,ptmxmode=0666 devpts $R/dev/pts
ln -s pts/ptmx $R/dev/ptmx; ln -s /proc/self/fd $R/dev/fd
ln -s /proc/self/fd/0 $R/dev/stdin; ln -s /proc/self/fd/1 $R/dev/stdout; ln -s /proc/self/fd/2 $R/dev/stderr
mount -t tmpfs -o mode=1777 tmpfs $R/tmp
mount -t tmpfs -o mode=755 tmpfs $R/run
mkdir -p "$R/run/user/$FZ_UID"; chown "$FZ_UID:$FZ_GID" "$R/run/user/$FZ_UID"; chmod 700 "$R/run/user/$FZ_UID"
cd $R; mkdir -p oldroot; pivot_root . oldroot
cd /; umount -l /oldroot; rmdir /oldroot
# a Windows command that does nothing: running it makes fz-wine-run set up the shared base first
rc=0
setpriv --reuid="$FZ_UID" --regid="$FZ_GID" --clear-groups env -i HOME=/home/live USER=live LOGNAME=live \
  PATH=/usr/local/bin:/usr/bin LANG=C.UTF-8 XDG_RUNTIME_DIR="/run/user/$FZ_UID" \
  /usr/local/bin/fz-wine-run --no-gui /opt/wine/lib/wine/aarch64-windows/cmd.exe /c exit || rc=$?
if [ "$rc" != 0 ]; then
  echo "fz-wine-run failed ($rc); its log:"
  tail -n 20 /home/live/.local/state/fz-wine/logs/*.log 2>/dev/null || true
  exit "$rc"
fi
