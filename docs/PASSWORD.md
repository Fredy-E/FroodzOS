# The FroodzOS administrator password

> **Parked until 0.9** (owner decision, 2026-12-28). Released and test images do not contain this unless they are built with
> `FZ_OWN_PASSWORD=1`: nothing asks at start, and administrator rights work as in 0.4. On the laptop the question ran for its full
> 90 seconds but could not be seen; that has to be solved first. The rest of this page describes the parked feature.

With it FroodzOS gives the live user (`live`) an administrator password of the owner's own.
No program becomes administrator without it. Root itself is locked in the image, the old
password-free sudo rule is gone, and the root autologin shells on the text consoles are
replaced by normal login prompts in desktop sessions. The recovery entry keeps its root
console on purpose.

## First start

Before the desktop starts, a text prompt appears on `/dev/console` (the screen on the
laptop; the serial console in the emulator). It asks:

    Choose a password for FroodzOS (administrator user live).

Type the password twice. Input is hidden, it needs at least 6 characters, and a wrong
repeat asks again. Leave it empty and press Enter, or press no key for 90 seconds, and
the question is skipped: the desktop still starts, but administrator rights are simply
not available in that session and `sudo` cannot succeed. The next start asks again.
Nothing blocks the boot forever.

With the keep-files (persistent) entry, only the yescrypt hash is kept, in
`/run/fz-persist/auth/live.hash` (folder `0700`, file `0600`, `root:root`, written
atomically with fsync). On every start the service `fz-password-apply.service` puts that
hash into the live account's shadow entry through `chpasswd -e` on stdin, before the
question and before the desktop. A hash file that is a symlink, not owned by root,
writable by others, or not a well-formed crypt string is refused and not applied.
Without a persistent partition the password lasts for that boot only.

When the hands-off test was requested from Windows (`fz_test_autorun=1` and a pending
request file), or when that test has restarted the laptop for its second half, the
question is skipped; that test uses its own short-lived test window.

The text consoles tty1 and tty2 also show a normal login in desktop sessions: systemd
drop-ins sort lexically by file name (`95-fz-no-root-autologin.conf` after the initramfs
hook's `90-kestrel-live.conf`; the same file name in `/etc`, `/run` or `/usr/lib` uses
only the highest-priority directory, `/etc` first). On tty1 a small helper checks the
kernel line, so the recovery entry (`kestrel_graphics=0`) still gets the root console.
The hands-off test's output still works because service journal output goes to the
console directly and the load screen writes `/dev/tty2` directly; `agetty --noclear`
keeps that text visible.

## Changing it

In a terminal in the desktop:

    sudo fz-password set

`sudo` asks for the current password; `fz-password set` then asks for the new one twice,
hidden. With the persistent partition mounted the new hash is saved at once; without it
the change lasts for this session only. `fz-password status` shows whether a password is
set and whether the stored hash is valid or missing, without printing any secret.

While no password is set, `fz-password` writes an immutable KDE block into `/etc/xdg`
(`kscreenlockerrc`: automatic lock and lock-on-resume off; `kdeglobals`: the
`lock_screen` action disabled) so the lock screen cannot lock the owner out. Setting a
password removes that block again.

The two menu buttons that need root without a prompt keep a narrow exception:
`fz-sound-setup` with no arguments and `systemctl kill -s USR1 fz-smartlog`. sudo's
`env_reset` and `!setenv` keep environment variables such as `FZ_SOUND_TEST` and
`FZ_SOUND_LOG` out of those commands. Other steps that would use `sudo -n` (for example
the acceptance test's optional installs) skip with a clear message when no password-free
window is open.

## Recovery: forgotten password

Boot the stick's recovery entry (`recovery - text console, nothing saved`). It is the
only entry that keeps the root console; the desktop entries show normal logins on tty1
and tty2. At the `KESTREL-TEXT#` prompt, mount the keep-files partition, set a new
password, unmount it and restart:

    mkdir -p /run/fz-persist
    mount -o rw /dev/disk/by-label/FROODZ_PERSIST /run/fz-persist
    fz-password reset
    umount /run/fz-persist
    reboot

`fz-password reset` asks for the new password twice (hidden, at least 6 characters),
writes it into the live account and saves its yescrypt hash on the partition. If the
partition is not mounted it changes the password for the current boot only and says so.
Removing the hash file (`rm /run/fz-persist/auth/live.hash` while mounted) also works:
the next desktop start asks for a new password.

## What is not protected

The persistent partition is unencrypted (**not encrypted**). Anyone holding the stick can read its
files, and can replace the hash file (or edit other files on the stick) to change the
password or bypass this protection. Secure Boot and a hardened partition are
not part of this step. The recovery console is deliberately root-only without a
password. The temporary test window is created in the RAM overlay by the owner's test,
removed when the test ends or is stopped, and cannot survive a restart.

Not yet tested on the laptop.
