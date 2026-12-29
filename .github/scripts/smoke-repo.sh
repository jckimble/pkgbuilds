#!/usr/bin/env bash
set -euo pipefail
repo="${1:?repository name}"
server="${2:?server URL}"
[[ "$repo" =~ ^[a-zA-Z0-9_-]+$ ]]
pacman-key --init
pacman-key --populate archlinux
pacman-key --add /repo/public.gpg
fingerprint=$(gpg --batch --with-colons --show-keys /repo/public.gpg | awk -F: '$1=="fpr" {print $10; exit}')
test -n "$fingerprint"
pacman-key --lsign-key "$fingerprint"
printf '\n[%s]\nSigLevel = Required DatabaseRequired\nServer = %s\n' "$repo" "$server" >> /etc/pacman.conf
pacman -Syu --noconfirm --needed
pacman -Sl "$repo" | awk '{print $2}' | sort > /tmp/repo-packages
diff -u /repo/expected-packages.txt /tmp/repo-packages
mapfile -t names < /repo/expected-packages.txt
targets=()
for name in "${names[@]}"; do targets+=("$repo/$name"); done
pacman -S --noconfirm --needed "${targets[@]}"
pacman -Q "${names[@]}"
if grep -Fxq pacrepo-cli /repo/expected-packages.txt; then
    pacrepo-cli --help >/dev/null
fi
if grep -Fxq xrdp /repo/expected-packages.txt; then
    test -f /usr/lib/systemd/system/xrdp.service
    test -f /usr/lib/systemd/system/xrdp-sesman.service
fi
if grep -Fxq xorgxrdp /repo/expected-packages.txt; then
    test -f /usr/lib/xorg/modules/drivers/xrdpdev_drv.so
fi
if grep -Fxq jagex-launcher /repo/expected-packages.txt; then
    test -x /usr/bin/jagex-launcher
    test -f /usr/share/applications/jagex-launcher.desktop
fi
