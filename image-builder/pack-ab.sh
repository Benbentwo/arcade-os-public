#!/bin/bash
# Convert a completed pi-gen image to a sparse factory image and two OTA inputs.
set -euo pipefail
src=$1 raw=$2 version=$3 key=$4 url=$5 channel=$6
out=$(dirname "$raw")
repo=$(cd "$(dirname "$0")/.." && pwd)
[[ $EUID == 0 && -f $src && ! -e $raw && ! -e $out/boot.img && ! -e $out/root.img ]]
m=$(mktemp -d)
mkdir "$m"/{oldboot,oldroot,select,boot,root,data}
original= disk=
cleanup() {
    for path in "$m"/*; do
        if mountpoint -q "$path"; then umount "$path"; fi
    done
    if [[ -n $original ]]; then losetup -d "$original"; fi
    if [[ -n $disk ]]; then losetup -d "$disk"; fi
    rmdir "$m"/* "$m"
}
trap cleanup EXIT
original=$(losetup --find --show --read-only --partscan "$src")
truncate -s 24G "$raw"
sgdisk -o -n 1:0:+64M -t 1:0700 -c 1:arcade-selector \
    -n 2:0:+512M -t 2:0700 -c 2:arcade-boot-A \
    -n 3:0:+512M -t 3:0700 -c 3:arcade-boot-B \
    -n 4:0:+6144M -t 4:8300 -c 4:arcade-root-A \
    -n 5:0:+6144M -t 5:8300 -c 5:arcade-root-B \
    -n 6:0:0 -t 6:8300 -c 6:arcade-data "$raw"
disk=$(losetup --find --show --partscan "$raw")
udevadm settle
mount -o ro "${original}p1" "$m/oldboot"
mount -o ro,noload "${original}p2" "$m/oldroot"
mkfs.vfat -F 32 "${disk}p1"
mkfs.vfat -F 32 "${disk}p2"
mkfs.ext4 -q -m 1 "${disk}p4"
mkfs.ext4 -q -m 1 "${disk}p6"
mount "${disk}p1" "$m/select"
mount "${disk}p2" "$m/boot"
mount "${disk}p4" "$m/root"
mount "${disk}p6" "$m/data"
r=$m/root
rsync -rt --modify-window=1 "$m/oldboot/" "$m/boot/"
rsync -aHAX --numeric-ids "$m/oldroot/" "$r/"
# Never allow pi-gen's first boot procedure to resize a slot or rewrite GPT.
sed -Ei 's@root=PARTUUID=[^ ]+@root=PARTUUID=\x40ROOT\x40@; s@(^| )(init=[^ ]+|resize|systemd.run=[^ ]+)@ @g' "$m/boot/cmdline.txt"
printf '\n[all]\nkernel_watchdog_timeout=90\n' >> "$m/boot/config.txt"
mkdir -p "$r"/{boot/selector,var/lib/arcade,etc/systemd/system.conf.d}
printf '[Manager]\nRuntimeWatchdogSec=14s\n' > "$r/etc/systemd/system.conf.d/arcade-watchdog.conf"
for unit in resize2fs.service rpi-resize.service rpi-eeprom-update.service; do
    ln -sfn /dev/null "$r/etc/systemd/system/$unit"
done
cat > "$r/etc/fstab" <<'FSTAB'
proc /proc proc defaults 0 0
PARTUUID=@ROOT@ / ext4 defaults,noatime 0 1
PARTUUID=@BOOT@ /boot/firmware vfat ro,umask=0077 0 2
PARTUUID=@SELECTOR@ /boot/selector vfat umask=0077 0 2
PARTUUID=@DATA@ /var/lib/arcade ext4 defaults,noatime,nodev,nosuid 0 2
/var/lib/arcade/home /home/arcade none bind,x-systemd.requires-mounts-for=/var/lib/arcade 0 0
/var/lib/arcade/network /etc/NetworkManager/system-connections none bind,x-systemd.requires-mounts-for=/var/lib/arcade 0 0
/var/lib/arcade/bluetooth /var/lib/bluetooth none bind,x-systemd.requires-mounts-for=/var/lib/arcade 0 0
FSTAB
install -d -m 0700 "$r/etc/NetworkManager/system-connections" "$r/var/lib/bluetooth"
install -d -m 0700 "$m/data"/{ota,network,bluetooth}
cp -a "$r/home/arcade" "$m/data/home"
printf '%s\n' "$version" > "$r/etc/arcade-version"
cd "$repo/updater"
install -d "$r/usr/local/lib/arcade-ota"
install -m 644 ab_boot.py arcade_update.py "$r/usr/local/lib/arcade-ota/"
install -m 755 arcade-update "$r/usr/local/sbin/arcade-update"
install -m 644 49-arcade-update.rules "$r/etc/polkit-1/rules.d/"
install -m 644 arcade-update@.service arcade-update.timer arcade-boot-health.service "$r/etc/systemd/system/"
systemctl --root="$r" enable arcade-update.timer arcade-boot-health.service
if [[ -n $key || -n $url ]]; then
    [[ $key == /* && -s $key && $url == https://* && $channel =~ ^(beta|stable)$ ]]
    openssl pkey -pubin -in "$key" -pubout -out "$m/data/ota/public.pem"
    install -m 644 "$m/data/ota/public.pem" "$r/opt/arcade/system/catalog-root.pem"
    python3 - "$url" "$channel" > "$m/data/ota/config.json" <<'PY'
import json, sys, urllib.parse
url = urllib.parse.urlsplit(sys.argv[1])
if not url.hostname or url.username is not None or url.query or url.fragment:
    raise ValueError("Expected an HTTPS base URL without credentials, query or fragment")
print(json.dumps(dict(base_url=sys.argv[1].rstrip('/'), channel=sys.argv[2], target='pi4')))
PY
fi
# Keep B empty until the first verified OTA. Export before card personalization.
umount "$m/boot" "$r"
dd if="${disk}p2" of="$out/boot.img" bs=4M conv=sparse
dd if="${disk}p4" of="$out/root.img" bs=4M conv=sparse
mount "${disk}p2" "$m/boot"
mount "${disk}p4" "$r"
python3 -B - "$m" "$disk" <<'PY'
from pathlib import Path
import subprocess, sys
from ab_boot import configure, selector
base = Path(sys.argv[1])
(base / 'select/autoboot.txt').write_text(selector('A'))
def uuid(i):
    return subprocess.check_output(['blkid', '-s', 'PARTUUID', '-o', 'value',
                                    sys.argv[2] + 'p' + str(i)], text=True).strip()
configure(base / 'boot', base / 'root', dict(SELECTOR=uuid(1), BOOT=uuid(2), ROOT=uuid(4), DATA=uuid(6)))
PY
chown "${SUDO_UID:-0}:${SUDO_GID:-0}" "$raw" "$out/boot.img" "$out/root.img"
