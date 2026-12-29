#!/usr/bin/env python3
"""Install immutable assets first, replace the fixed pacman DB with rollback,
then prune obsolete assets. Never delete the release or tag."""
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import tempfile

TAG = "repository"
ASSET = re.compile(r"^[A-Za-z0-9@._+~-]+\.pkg\.tar\.zst(?:\.sig)?$")

def cmd(*args, **kw):
    return subprocess.run(args, check=True, **kw)

def release():
    result = subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/releases/tags/{TAG}"],
                            text=True, capture_output=True)
    if result.returncode:
        if "HTTP 404" in result.stderr:
            return None
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)

def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--head", required=True)
    args = ap.parse_args()
    remote = subprocess.check_output(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/git/ref/heads/master",
                                      "--jq", ".object.sha"], text=True).strip()
    if remote != args.head:
        raise RuntimeError("master moved while building; next reconciliation will publish the current revision")
    stage = pathlib.Path("stage").resolve()
    manifest = json.loads((stage / "build-manifest.json").read_text())
    fixed = [args.repo + suffix for suffix in (".db.tar.gz", ".db.tar.gz.sig", ".files.tar.gz", ".files.tar.gz.sig",
                                             ".db.sig", ".db", ".files.sig", ".files")]
    fixed += ["public.gpg", "build-manifest.json"]
    assets = {a for entry in manifest["packages"].values() for a in entry["assets"]}
    if not assets or any(not ASSET.fullmatch(a) for a in assets):
        raise ValueError("invalid package assets")
    current = release()
    if current is None:
        cmd("gh", "release", "create", TAG, "--target", args.head, "--title", "Arch Linux repository",
            "--notes", "Automatically maintained signed Arch Linux repository.")
        current = release()
    old = {a["name"]: a for a in current["assets"]}
    with tempfile.TemporaryDirectory() as directory:
        backup = pathlib.Path(directory)
        # Back up aliases before touching any live database.
        for name in fixed:
            if name in old:
                cmd("gh", "release", "download", TAG, "-p", name, "-D", str(backup))
        for name in sorted(assets):
            path = stage / name
            if name in old:
                digest = old[name].get("digest")
                if digest:
                    if digest != "sha256:" + sha(path):
                        raise RuntimeError("immutable asset collision: " + name)
                else:
                    cmd("gh", "release", "download", TAG, "-p", name, "-D", str(backup))
                    if sha(backup / name) != sha(path):
                        raise RuntimeError("immutable asset collision: " + name)
            else:
                cmd("gh", "release", "upload", TAG, str(path))
        attempted = []
        try:
            for name in fixed[:-1]:
                attempted.append(name)
                cmd("gh", "release", "upload", TAG, str(stage / name), "--clobber")
            # Test the actual HTTP endpoint before committing the new manifest.
            server = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{TAG}"
            cmd("docker", "run", "--rm", "--mount", f"type=bind,src={stage},dst=/repo,readonly",
                "--mount", f"type=bind,src={pathlib.Path('.github/scripts/smoke-repo.sh').resolve()},dst=/smoke.sh,readonly",
                "archlinux:base-devel", "bash", "/smoke.sh", args.repo, server)
            attempted.append("build-manifest.json")
            cmd("gh", "release", "upload", TAG, str(stage / "build-manifest.json"), "--clobber")
        except Exception:
            # GitHub does not offer an atomic multi-asset update. Restore every
            # attempted alias, and retain all old package files on any failure.
            for name in reversed(attempted):
                try:
                    if (backup / name).is_file():
                        cmd("gh", "release", "upload", TAG, str(backup / name), "--clobber")
                    elif name in {a["name"] for a in release()["assets"]}:
                        cmd("gh", "release", "delete-asset", TAG, name, "--yes")
                except Exception as exc:
                    print(f"::error::Failed to restore {name}: {exc}", flush=True)
            raise
    keep = assets | set(manifest.get("retained", []))
    for asset in release()["assets"]:
        name = asset["name"]
        if ASSET.fullmatch(name) and name not in keep:
            cmd("gh", "release", "delete-asset", TAG, name, "--yes")

if __name__ == "__main__":
    main()
