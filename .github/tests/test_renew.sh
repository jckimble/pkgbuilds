#!/usr/bin/env bash
set -euo pipefail
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
export GNUPGHOME="$temp/gpg"
mkdir -m700 "$GNUPGHOME"
export ENCRYPTION_KEY=disposable-unit-test
gpg --batch --faked-system-time "$(date -d '2 days ago' +%s)" --passphrase '' --quick-generate-key 'Renew CI <renew@example.invalid>' ed25519 sign 1d
gpg --batch --armor --export > "$temp/public.gpg"
gpg --batch --armor --export-secret-keys | openssl aes-256-cbc -a -salt -pbkdf2 -pass env:ENCRYPTION_KEY -out "$temp/key.enc"
fingerprint=$(gpg --batch --with-colons --show-keys "$temp/public.gpg" | awk -F: '$1=="fpr" {print $10; exit}')
bash .github/scripts/renew-key.sh "$temp/key.enc" "$temp/public.gpg"
test "$(gpg --batch --with-colons --show-keys "$temp/public.gpg" | awk -F: '$1=="fpr" {print $10; exit}')" = "$fingerprint"
expiry=$(gpg --batch --with-colons --show-keys "$temp/public.gpg" | awk -F: '$1=="pub" {print $7; exit}')
(( expiry > $(date -d '+90 days' +%s) ))
before=$(sha256sum "$temp/key.enc" "$temp/public.gpg")
bash .github/scripts/renew-key.sh "$temp/key.enc" "$temp/public.gpg"
test "$before" = "$(sha256sum "$temp/key.enc" "$temp/public.gpg")"
