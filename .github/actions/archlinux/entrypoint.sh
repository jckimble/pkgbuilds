#!/usr/bin/env bash
set -euo pipefail
pacman-key --init
pacman -Syuq --noconfirm --noprogressbar --ignore linux --ignore linux-firmware --needed
owner=$(stat -c '%u:%g' .)
workspace="$PWD"
trap 'chown -R "$owner" "$workspace"' EXIT
chown -R build: "$workspace"
cd "${1:?directory}"
shift
# Composite action accepts one simple command string.
read -r -a command <<< "${1:?command}"
sudo -u build --preserve-env=PACKAGER "${command[@]}"
