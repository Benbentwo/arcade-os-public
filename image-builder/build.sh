#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source_dir=$PWD
export ARCADE_VERSION=${ARCADE_VERSION:-0.1.3-alpha}
[[ $ARCADE_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || exit 2
[[ $(uname -m) == aarch64 ]] || { echo 'Use a native ARM64 Linux runner.' >&2; exit 1; }
docker info >/dev/null
work=$(mktemp -d)
cleanup() {
    cd "$source_dir"
    # Never recurse through a surviving build mount, including bind mounts.
    local mounts
    mounts=$(findmnt -rn -o TARGET) || return
    if grep -Fq -- "$work" <<< "$mounts"; then
        echo "Leaving mounted build directory $work" >&2
        return
    fi
    sudo rm -rf --one-file-system -- "$work"
}
trap cleanup EXIT
echo "Build directory: $work"
git clone --branch arm64 https://github.com/RPi-Distro/pi-gen.git "$work/pi-gen"
cd "$work/pi-gen"
git checkout --detach ac7da68984dee90bee0e581a3dd2af067ec824bd
stage=stage2/99-arcade
mkdir -p "$stage/files"
cp "$source_dir"/image-builder/stage/* "$stage/"
chmod +x "$stage/"*.sh
cp -a "$source_dir"/{launcher,system,starter-games} "$stage/files/"
# Image-specific random account password; no known/shared credentials, SSH off.
set +x
umask 077
pass=$(openssl rand -hex 32)
cat > config <<CONFIG
IMG_NAME=arcade-os-v${ARCADE_VERSION}
RELEASE=trixie
PI_GEN_RELEASE='Arcade OS development alpha'
DEPLOY_COMPRESSION=none
STAGE_LIST='stage0 stage1 stage2'
FIRST_USER_NAME=arcade
FIRST_USER_PASS=$pass
DISABLE_FIRST_BOOT_USER_RENAME=1
PASSWORDLESS_SUDO=0
ENABLE_SSH=0
ENABLE_CLOUD_INIT=0
TARGET_HOSTNAME=arcade
LOCALE_DEFAULT=en_US.UTF-8
KEYBOARD_KEYMAP=us
TIMEZONE_DEFAULT=Etc/UTC
WPA_COUNTRY=US
CONFIG
unset pass
umask 022
./build-docker.sh
mapfile -t imgs < <(find deploy -maxdepth 1 -type f -name '*.img')
[[ ${#imgs[@]} == 1 ]] || { echo "Expected exactly one raw image" >&2; ls -lh deploy; exit 1; }
mkdir -p "$source_dir/out"
raw="$source_dir/out/arcade-os-v${ARCADE_VERSION}-pi4b-arm64.img"
sudo bash "$source_dir/image-builder/pack-ab.sh" "$PWD/${imgs[0]}" "$raw" \
    "$ARCADE_VERSION" "${ARCADE_OTA_PUBLIC_KEY:-}" "${ARCADE_OTA_URL:-}" "${ARCADE_OTA_CHANNEL:-beta}"
bash "$source_dir/image-builder/verify-image.sh" "$raw"
xz -T2 -3 "$raw"
xz -t "$raw.xz"
(cd "$source_dir/out"; sha256sum "$(basename "$raw").xz" > "$(basename "$raw").xz.sha256")
# GitHub individual release assets have a 2 GiB limit.
[[ $(stat -c %s "$raw.xz") -lt 2147483648 ]]
