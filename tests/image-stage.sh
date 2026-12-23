#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/root/usr/local/bin" "$tmp/root/boot/firmware" "$tmp/stage/files"
printf '%s\n' 'console=serial0,115200 console=tty1 root=PARTUUID=fixture rootwait quiet loglevel=7' > "$tmp/root/boot/firmware/cmdline.txt"
cp -r launcher system starter-games "$tmp/stage/files"
cp image-builder/stage/01-run.sh "$tmp/stage/"
# Host tools are limited to the ones installed in pi-gen's Docker image.
mkdir "$tmp/bin"
for cmd in bash install cp mktemp rm cat sha256sum tar gzip sed grep mkdir; do
  ln -s "$(command -v "$cmd")" "$tmp/bin/$cmd"
done
(cd "$tmp/stage"; PATH="$tmp/bin" ROOTFS_DIR="$tmp/root" bash 01-run.sh)
expected='console=serial0,115200 root=PARTUUID=fixture rootwait console=tty3 quiet splash loglevel=3 systemd.show_status=auto logo.nologo plymouth.ignore-serial-consoles'
[[ $(cat "$tmp/root/boot/firmware/cmdline.txt") == "$expected" ]]
test -s "$tmp/root/usr/share/plymouth/themes/arcade/arcade.script"
grep -q arcade-input.js "$tmp/root/opt/arcade/games/star-dash/index.html"
test -s "$tmp/root/opt/arcade/games/star-dash/game.js"
test -s "$tmp/root/opt/arcade/games/star-dash/arcade-bridge.js"
echo 'Image stage smoke test passed without Python on PATH.'
