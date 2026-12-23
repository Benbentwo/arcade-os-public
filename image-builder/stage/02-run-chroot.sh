#!/bin/bash -e
# This kiosk account must not be an administrator.
gpasswd -d arcade sudo || true
for group in video render audio input; do
  if getent group "$group" >/dev/null; then usermod -aG "$group" arcade; fi
done
if getent group autologin >/dev/null; then usermod -aG autologin arcade; fi
systemctl enable lightdm.service
systemctl set-default graphical.target
systemctl disable ssh.service ssh.socket || true

plymouth-set-default-theme arcade
