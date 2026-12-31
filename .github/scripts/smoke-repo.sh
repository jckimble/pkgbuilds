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
installed=()
for name in "${names[@]}"; do
    if [[ "$name" == xorgxrdp-glamor ]] && grep -Fxq xorgxrdp /repo/expected-packages.txt; then
        # The variants deliberately conflict. Exercise the replacement below.
        continue
    fi
    targets+=("$repo/$name")
    installed+=("$name")
done
pacman -S --noconfirm --needed "${targets[@]}"
pacman -Q "${installed[@]}"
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
if grep -Fxq xorgxrdp-glamor /repo/expected-packages.txt; then
    if grep -Fxq xorgxrdp /repo/expected-packages.txt; then
        # The repository is disposable: test both explicit variant transitions.
        pacman -S --noconfirm --ask=4 --needed "$repo/xorgxrdp-glamor"
        if pacman -Qq | grep -Fx xorgxrdp >/dev/null; then
            echo "ERROR: regular xorgxrdp remains installed after GLAMOR replacement" >&2
            exit 1
        fi
    fi
    pacman -Qq | grep -Fx xorgxrdp-glamor
    test -f /usr/lib/xorg/modules/drivers/xrdpdev_drv.so
    test -f /usr/lib/xorg/modules/libxorgxrdp.so
    # Xorg loads GLAMOR via xf86LoadSubModule, not an ELF DT_NEEDED entry.
    # Verify the Xorg module and the driver's compiled GLAMOR import.
    test -f /usr/lib/xorg/modules/libglamoregl.so
    pacman -S --noconfirm --needed binutils
    readelf --wide --dyn-syms /usr/lib/xorg/modules/drivers/xrdpdev_drv.so | grep -E '[[:space:]]UND[[:space:]]+glamor_egl_init([[:space:]]|$)'
    if grep -Fxq xorgxrdp /repo/expected-packages.txt; then
        pacman -S --noconfirm --ask=4 --needed "$repo/xorgxrdp"
        pacman -Qq | grep -Fx xorgxrdp
        if pacman -Qq | grep -Fx xorgxrdp-glamor >/dev/null; then
            echo "ERROR: GLAMOR variant remains installed after regular replacement" >&2
            exit 1
        fi
    fi
fi
if grep -Fxq jagex-launcher /repo/expected-packages.txt; then
    test -x /usr/bin/jagex-launcher
    test -f /usr/share/applications/jagex-launcher.desktop
fi
