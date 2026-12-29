#!/usr/bin/env bash
set -euo pipefail

package="${1:?package directory required}"
mode="${2:-unsigned}"
[[ "$package" =~ ^[a-z0-9][a-z0-9@._+-]*$ ]]
[[ "$mode" == signed || "$mode" == unsigned ]]
test -f "$package/PKGBUILD"

# These are the package names in this repository, not virtual provides.
if pacman -Si "extra/$package" >/dev/null 2>&1 || pacman -Si "core/$package" >/dev/null 2>&1; then
    echo "$package is in the official repositories; skipping custom build."
    exit 0
fi

# xorgxrdp compiles against the xrdp headers. Build and install the pinned
# dependency in this isolated container, not from a stale release asset.
if [[ "$package" == xorgxrdp ]]; then
    if pacman -Si extra/xrdp >/dev/null 2>&1 || pacman -Si core/xrdp >/dev/null 2>&1; then
        sudo pacman -S --needed --noconfirm xrdp
    else
        (
            cd xrdp
            makepkg -si -C -c --noconfirm --noprogressbar
        )
    fi
    # Verify xorgxrdp's detached source signature using the fingerprint
    # pinned by the upstream PKGBUILD.
    fingerprint=61ECEABBF2BB40E3A35DF30A9F72CDBC01BF10EB
    gpg --batch --list-keys "$fingerprint" >/dev/null 2>&1 ||
        gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$fingerprint" ||
        gpg --batch --keyserver hkps://keys.openpgp.org --recv-keys "$fingerprint"
fi

cd "$package"
args=(-s -C -c --noconfirm --noprogressbar)
if [[ "$mode" == signed ]]; then
    args+=(--sign)
fi
makepkg "${args[@]}"
