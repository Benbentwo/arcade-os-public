#!/bin/bash
set -euo pipefail
m=$(mktemp -d)
mkdir "$m"/{boot,root,select,data}
loop=$(sudo losetup --find --show --partscan --read-only "$1")
cleanup(){ sudo umount "$m"/{root,boot,select,data} 2>/dev/null || true; sudo losetup -d "$loop"; rmdir "$m"/* "$m"; }
trap cleanup EXIT
sudo udevadm settle
sudo mount -o ro "${loop}p1" "$m/select"
sudo mount -o ro "${loop}p2" "$m/boot"
sudo mount -o ro,noload "${loop}p4" "$m/root"
sudo mount -o ro,noload "${loop}p6" "$m/data"
grep -Fxq 'tryboot_a_b=1' "$m/select/autoboot.txt"
grep -Fxq 'boot_partition=2' "$m/select/autoboot.txt"
grep -q "root=PARTUUID=$(sudo blkid -s PARTUUID -o value "${loop}p4")" "$m/boot/cmdline.txt"
grep -q "PARTUUID=$(sudo blkid -s PARTUUID -o value "${loop}p6") /var/lib/arcade " "$m/root/etc/fstab"
if grep -Eq 'init=|resize|@ROOT@' "$m/boot/cmdline.txt"; then exit 1; fi
test -d "$m/data/home"
test "$(stat -c %a "$m/data/ota")" = 700
test -x "$m/root/usr/local/sbin/arcade-update"
test -s "$m/root/usr/local/lib/arcade-ota/ab_boot.py"
test -L "$m/root/etc/systemd/system/graphical.target.wants/arcade-boot-health.service"
test -L "$m/root/etc/systemd/system/timers.target.wants/arcade-update.timer"
test -s "$m/boot/config.txt"
grep -q "quiet splash" "$m/boot/cmdline.txt"
test -s "$m/root/usr/share/plymouth/themes/arcade/arcade.script"
test -s "$m/root/opt/arcade/system/display.py"
test -s "$m/root/opt/arcade/system/game_store.py"
if [[ -n ${ARCADE_OTA_PUBLIC_KEY:-} ]]; then cmp "$ARCADE_OTA_PUBLIC_KEY" "$m/root/opt/arcade/system/catalog-root.pem"; fi
test -s "$m/boot/kernel8.img" || test -s "$m/boot/kernel_2712.img"
test -s "$m/root/opt/arcade/launcher/index.html"
test -s "$m/root/opt/arcade/games/star-dash/game.js"
grep -q arcade-bridge.js "$m/root/opt/arcade/games/star-dash/index.html"
test -x "$m/root/usr/bin/chromium"
test -x "$m/root/usr/local/bin/arcade-session"
test -s "$m/root/etc/lightdm/lightdm.conf.d/50-arcade.conf"
grep -q '^arcade:' "$m/root/etc/passwd"
if grep -E '^sudo:.*([,:])arcade([,]|$)' "$m/root/etc/group"; then echo 'Kiosk user unexpectedly has sudo' >&2; exit 1; fi
test ! -L "$m/root/etc/systemd/system/multi-user.target.wants/ssh.service"
echo 'Boot partition and expected kiosk/game files verified (not a hardware boot test).'
