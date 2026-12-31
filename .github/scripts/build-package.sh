#!/usr/bin/env bash
set -euo pipefail
package="${1:?package directory required}"
release="${2:?local rebuild sequence required}"
[[ "$package" =~ ^[a-z0-9][a-z0-9@._+-]*$ ]]
[[ "$release" =~ ^[0-9]+$ ]]
test -f "$package/PKGBUILD"

if pacman -Si "extra/$package" >/dev/null 2>&1 || pacman -Si "core/$package" >/dev/null 2>&1; then
    echo "::error::$package entered an official repository after planning; rerun the reconciler."
    exit 1
fi

# Reject a repository snapshot that moved during the build rather than
# recording an inaccurate ABI fingerprint in the published manifest.
expected() {
    jq -r --arg package "$package" --arg dep "$1" '.packages[$package].dependencies[$dep] // empty' .plan/plan.json
}
official_version() {
    pacman -Si "$1" | awk '/^Version[[:space:]]*:/ {print $3}'
}
check_version() {
    local want actual
    want=$(expected "$1")
    actual=$(official_version "$1")
    if [[ "$1" == python ]]; then
        actual=$(cut -d. -f1,2 <<< "$actual")
    fi
    if [[ -n "$want" && "$want" != "$actual" ]]; then
        echo "::error::$1 changed from $want to $actual during reconciliation; retry."
        exit 1
    fi
}
case "$package" in
    xorgxrdp|xorgxrdp-glamor) check_version xorg-server ;;
    pipewire-module-xrdp) check_version libpipewire ;;
    yay) check_version pacman ;;
    pacrepo-cli) check_version python ;;
esac

root="$PWD"
mkdir -p "$root/.source-cache/$package"
export SRCDEST="$root/.source-cache/$package"

if [[ "$package" == xorgxrdp || "$package" == xorgxrdp-glamor ]]; then
    if pacman -Si extra/xrdp >/dev/null 2>&1 || pacman -Si core/xrdp >/dev/null 2>&1; then
        check_version xrdp
        sudo pacman -S --needed --noconfirm xrdp
    else
        (
            cd xrdp
            export SRCDEST="$root/.source-cache/xrdp"
            mkdir -p "$SRCDEST"
            makepkg -si -C -c --noconfirm --noprogressbar
        )
    fi
    if [[ "$package" == xorgxrdp ]]; then
        fingerprint=61ECEABBF2BB40E3A35DF30A9F72CDBC01BF10EB
        gpg --batch --list-keys "$fingerprint" >/dev/null 2>&1 ||
            gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$fingerprint" ||
            gpg --batch --keyserver hkps://keys.openpgp.org --recv-keys "$fingerprint"
    fi
fi

cd "$package"
# A locally rebuilt binary must be offered as an upgrade after an ABI
# change even when the upstream package version hasn't changed.
case "$package" in
    xorgxrdp|xorgxrdp-glamor|pipewire-module-xrdp|yay|pacrepo-cli)
        printf '\n_repo_rebuild=%s\n' "$release" >> PKGBUILD
        cat >> PKGBUILD <<'EOF'
# Repository-local rebuild revision; preserve upstream pkgrel ordering.
if [[ "$pkgrel" =~ ^([0-9]+)(\.([0-9]+))?$ ]]; then
    _upstream_minor=${BASH_REMATCH[3]:-0}
    pkgrel="${BASH_REMATCH[1]}.$((10#$_upstream_minor * 10000000000 + _repo_rebuild))"
else
    echo "Unsupported upstream pkgrel: $pkgrel" >&2
    return 1
fi
EOF
        ;;
esac

# The pinned pacrepo-cli wheel imports click; declare its runtime
# dependency until the upstream PKGBUILD includes it.
if [[ "$package" == pacrepo-cli ]]; then
    printf '\ndepends+=(python-click)\n' >> PKGBUILD
fi

# Both xorgxrdp variants install the same module paths. makepkg's generated
# split debug packages otherwise collide even though the main packages declare
# their conflict. These desktop drivers do not need separate debug packages.
case "$package" in
    xorgxrdp|xorgxrdp-glamor)
        printf '\noptions+=(!debug)\n' >> PKGBUILD
        ;;
esac

makepkg -s -C -c --noconfirm --noprogressbar
