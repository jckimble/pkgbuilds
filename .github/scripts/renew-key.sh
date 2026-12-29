#!/usr/bin/env bash
set -euo pipefail
encrypted="${1:?encrypted key path}"
public="${2:?public key path}"
: "${ENCRYPTION_KEY:?repository Actions secret is required}"
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
chmod 700 "$GNUPGHOME"
trap 'rm -rf "$GNUPGHOME"' EXIT

fingerprint=$(gpg --batch --with-colons --show-keys "$public" | awk -F: '$1=="fpr" {print $10; exit}')
test -n "$fingerprint"
openssl aes-256-cbc -d -a -pbkdf2 -in "$encrypted" -pass env:ENCRYPTION_KEY | gpg --batch --import
gpg --batch --import "$public"
secret_fingerprint=$(gpg --batch --with-colons --list-secret-keys "$fingerprint" | awk -F: '$1=="fpr" {print $10; exit}')
test "$fingerprint" = "$secret_fingerprint"
expiry=$(gpg --batch --with-colons --list-keys "$fingerprint" | awk -F: '$1=="pub" {print $7; exit}')
if [[ -z "$expiry" || "$expiry" == 0 ]]; then
    echo "Signing key $fingerprint has no expiry."
    exit 0
fi
if (( expiry > $(date -d '+90 days' +%s) )); then
    echo "Signing key $fingerprint valid until $(date -u -d "@$expiry" +%F)."
    exit 0
fi
gpg --batch --yes --quick-set-expire "$fingerprint" 1y
gpg --batch --armor --export-secret-keys "$fingerprint" | openssl aes-256-cbc -a -salt -pbkdf2 -pass env:ENCRYPTION_KEY -out "$GNUPGHOME/new.enc"
gpg --batch --armor --export "$fingerprint" > "$GNUPGHOME/new.pub"
test -s "$GNUPGHOME/new.enc"
test -s "$GNUPGHOME/new.pub"
test "$(gpg --batch --with-colons --show-keys "$GNUPGHOME/new.pub" | awk -F: '$1=="fpr" {print $10; exit}')" = "$fingerprint"
mv "$GNUPGHOME/new.enc" "$encrypted"
mv "$GNUPGHOME/new.pub" "$public"
echo "Renewed signing key $fingerprint without changing its identity."
