# PKGBUILDs

Builds selected Arch Linux packages from pinned AUR submodules and publishes a signed pacman repository using GitHub Actions and Releases. The repository contains Google Chrome, Visual Studio Code, xrdp, xorgxrdp, xorgxrdp-glamor, pipewire-module-xrdp, the Jagex Linux beta launcher, yay, pacrepo-cli and jckimble-keyring.

## Install and trust the repository

The production signing fingerprint is:

```
772D 9614 FFA1 2E0C DCFB 1E0F E91E CF1C 7341 7F79
```

On an Arch system, download the public key from the signed repository's release, independently verify the full fingerprint against the fingerprint above, then import and locally trust it:

```sh
curl -fsSLo /tmp/jckimble-public.gpg https://github.com/jckimble/pkgbuilds/releases/download/repository/public.gpg
gpg --show-keys --fingerprint /tmp/jckimble-public.gpg
sudo pacman-key --add /tmp/jckimble-public.gpg
sudo pacman-key --lsign-key 772D9614FFA12E0CDCFB1E0FE91ECF1C73417F79
```

Only run the import/trust commands after confirming the expected fingerprint. Add the repository after the official repositories in `/etc/pacman.conf`:

```ini
[jckimble]
SigLevel = Required DatabaseRequired
Server = https://github.com/jckimble/pkgbuilds/releases/download/repository
```

Then run `sudo pacman -Syu jckimble-keyring`. Never disable signature verification. The keyring package imports renewed certificates for the same signing identity. Clients that still have an expired certificate must refresh it manually using the above bootstrap steps.

## Automated reconciliation

- A daily scheduled run, a push to master, or a manual run of **Reconcile Package Repository** compares the current package pins and official repository versions against `build-manifest.json` in the release. The planner reads Git links without cloning and fetches only packages needing a build. Missing packages/signatures and changed source pins trigger builds; exact-name packages now in core/extra are excluded and their old assets removed after publication.
- Both xorgxrdp variants rebuild when xrdp or the official Xorg server version changes; pipewire-module-xrdp for libpipewire changes, yay for pacman changes and pacrepo-cli for Python major/minor changes. These ABI-sensitive packages get a local pkgrel suffix so clients receive rebuilt binaries as updates.
- Builds are unsigned; source archives are cached and makepkg still checks upstream checksums/PGP signatures. Signing happens in a separate job after all builds succeed. No production secret is passed to an AUR build.
- PRs stage a signed repository using an ephemeral CI-only key, require signed database/package installation in a fresh Arch container, and never write release assets. Validated Dependabot PRs auto-merge only when their exact head revision passed; the publisher is explicitly dispatched after the merge.
- The publisher tests the candidate repository before uploading it, uploads content-addressed package/signature pairs first, backs up fixed database assets, replaces them, tests installation from the live URL, writes the checkpoint, and only then deletes obsolete assets. The immediately previous generation of still-supported packages is retained for cached pacman databases, but removed/promoted packages are not retained. GitHub Releases cannot atomically replace multiple fixed assets; failures restore the backed-up database assets best-effort, and the next reconciliation retries.
- Key expiry is checked on every production reconciliation. When less than 90 days remain, GnuPG extends the existing key to one year, commits its updated certificate and encrypted private key, and rebuilds the keyring. The fingerprint remains unchanged.

The regular `xorgxrdp` and GPU-enabled `xorgxrdp-glamor` packages conflict by design; install only one. The signed-repository smoke test installs and switches between both variants, never co-installs them. Separate debug packages are disabled for these two drivers because their generated debug symbols occupy identical file paths.

## Maintaining or rebuilding

Add/remove a package at the repository root using a real git submodule or a top-level directory containing `PKGBUILD`. Commit changes through a PR. Dependabot tracks Git submodules daily. Use the **Reconcile Package Repository** workflow's manual `force` option for a full rebuild without deleting the current release.

For a new fork, configure the Actions secret `ENCRYPTION_KEY` and adjust `config.json`. Run **Bootstrap Signing Key** only when both key files are absent, then document your own fingerprint. The workflow never replaces an existing signing identity. The existing encrypted key remains protected by the configured secret.
