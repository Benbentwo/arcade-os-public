#!/bin/bash -e
install -d "${ROOTFS_DIR}/opt/arcade/"{launcher,system,games/star-dash}
cp -a files/launcher/. "${ROOTFS_DIR}/opt/arcade/launcher/"
install -m 644 files/system/{serve,display,settings_api,game_store}.py "${ROOTFS_DIR}/opt/arcade/system/"
install -m 755 files/system/arcade-session "${ROOTFS_DIR}/usr/local/bin/arcade-session"
install -D -m 644 files/system/arcade.desktop "${ROOTFS_DIR}/usr/share/xsessions/arcade.desktop"
install -D -m 644 files/system/50-arcade.conf "${ROOTFS_DIR}/etc/lightdm/lightdm.conf.d/50-arcade.conf"
install -D -m 644 files/system/50-arcade-power.rules "${ROOTFS_DIR}/etc/polkit-1/rules.d/50-arcade-power.rules"
install -D -m 644 files/system/50-arcade-network.rules "${ROOTFS_DIR}/etc/polkit-1/rules.d/50-arcade-network.rules"
benchmark="${ROOTFS_DIR}/opt/arcade/games/star-dash"
cp -a files/starter-games/star-dash/. "$benchmark/"
install -m 644 files/launcher/game-bridge.js "$benchmark/arcade-bridge.js"
install -m 644 files/launcher/input.js "$benchmark/arcade-input.js"
install -D -m 644 files/system/arcade.plymouth "${ROOTFS_DIR}/usr/share/plymouth/themes/arcade/arcade.plymouth"
install -D -m 644 files/system/arcade.script "${ROOTFS_DIR}/usr/share/plymouth/themes/arcade/arcade.script"
install -D -m 644 files/system/arcade-journal.conf "${ROOTFS_DIR}/etc/systemd/journald.conf.d/50-arcade.conf"
mkdir -p "${ROOTFS_DIR}/var/log/journal"
cmdline="${ROOTFS_DIR}/boot/firmware/cmdline.txt"
test -s "$cmdline"
# pi-gen's host Docker container does not include target python3.
# Use Bash only; preserve the existing root/serial/other boot arguments.
read -r -a words < "$cmdline" || true
args=()
for word in "${words[@]}"; do
  case "$word" in
    quiet|splash|plymouth.ignore-serial-consoles|loglevel=*|systemd.show_status=*|logo.nologo|console=tty1|console=tty3) ;;
    *) args+=("$word") ;;
  esac
done
args+=(console=tty3 quiet splash loglevel=3 systemd.show_status=auto logo.nologo plymouth.ignore-serial-consoles)
(IFS=' '; printf '%s\n' "${args[*]}") > "$cmdline"
