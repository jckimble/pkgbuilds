#!/usr/bin/env python3
"""Assemble signed, content-addressed packages and the pacman database offline."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile

def cmd(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

def digest(p):
    with p.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()

def package_name(p):
    info = subprocess.check_output(["tar", "--zstd", "-xOf", str(p), ".PKGINFO"], text=True)
    return next(line.split(" = ", 1)[1] for line in info.splitlines() if line.startswith("pkgname = "))

def gpg(home, *args, **kw):
    return cmd("gpg", "--homedir", str(home), "--batch", "--yes", *args, **kw)

def fingerprint(home, secret=False):
    result = subprocess.check_output(["gpg", "--homedir", str(home), "--batch", "--with-colons",
                                      "--list-secret-keys" if secret else "--list-keys"], text=True)
    return next(line.split(":")[9] for line in result.splitlines() if line.startswith("fpr:"))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--public", required=True)
    ap.add_argument("--encrypted", required=True)
    ap.add_argument("--test-key")
    args = ap.parse_args()
    plan = json.loads(pathlib.Path("plan.json").read_text())
    previous = json.loads(pathlib.Path("previous-manifest.json").read_text()) if pathlib.Path("previous-manifest.json").exists() else {}
    stage = pathlib.Path("stage").resolve()
    stage.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as sign, tempfile.TemporaryDirectory() as verify:
        os.chmod(sign, 0o700)
        os.chmod(verify, 0o700)
        gpg(verify, "--import", args.public)
        if fingerprint(verify) != plan["fingerprint"]:
            raise ValueError("unexpected public key")
        if args.test_key:
            gpg(sign, "--import", args.test_key)
        else:
            secret = subprocess.check_output(["openssl", "aes-256-cbc", "-d", "-a", "-pbkdf2", "-in",
                                               args.encrypted, "-pass", "env:ENCRYPTION_KEY"])
            gpg(sign, "--import", input=secret)
            del secret
            gpg(sign, "--import", args.public)
            if fingerprint(sign, secret=True) != plan["fingerprint"]:
                raise ValueError("production signing key does not match committed public key")
        signing_fpr = fingerprint(sign, secret=True)
        with (stage / "public.gpg").open("wb") as pub:
            gpg(sign, "--armor", "--export", signing_fpr, stdout=pub)
        def sign_file(path):
            gpg(sign, "--local-user", signing_fpr, "--output", str(path) + ".sig", "--detach-sign", str(path))
            gpg(sign, "--verify", str(path) + ".sig", str(path))
        all_names = set()
        for pkg, entry in plan["packages"].items():
            archives = []
            if pkg in plan["build"]:
                source = pathlib.Path("artifacts") / ("package-" + pkg)
                for archive in sorted(source.glob("*.pkg.tar.zst")):
                    temp = stage / archive.name
                    shutil.copyfile(archive, temp)
                    sign_file(temp)
                    sig = pathlib.Path(str(temp) + ".sig")
                    # Every changed archive/signature pair has a new immutable URL,
                    # including a rebuild of the same upstream version.
                    suffix = hashlib.sha256((digest(temp) + digest(sig)).encode()).hexdigest()[:20]
                    final = stage / (temp.name.removesuffix(".pkg.tar.zst") + "." + suffix + ".pkg.tar.zst")
                    temp.rename(final)
                    sig.rename(pathlib.Path(str(final) + ".sig"))
                    archives.append(final)
                if not archives:
                    raise ValueError("no artifacts built for " + pkg)
            else:
                for filename in entry["assets"]:
                    cmd("gh", "release", "download", "repository", "-p", filename, "-D", str(stage))
                archives = sorted(stage / a for a in entry["assets"] if not a.endswith(".sig"))
                for archive in archives:
                    gpg(verify, "--verify", str(archive) + ".sig", str(archive))
                    if args.test_key:
                        pathlib.Path(str(archive) + ".sig").unlink()
                        sign_file(archive)
            names = [package_name(p) for p in archives]
            if pkg not in names or len(set(names)) != len(names) or all_names.intersection(names):
                raise ValueError("unexpected or duplicate package names for " + pkg + ": " + str(names))
            all_names.update(names)
            entry["names"] = sorted(names)
            entry["assets"] = sorted(a for p in archives for a in (p.name, p.name + ".sig"))
        if not all_names:
            raise ValueError("refusing to publish an empty repository")
        cmd("docker", "run", "--rm", "-v", f"{stage}:/repo", "-w", "/repo", "archlinux:base-devel",
            "bash", "-euc", 'repo-add --include-sigs "$1.db.tar.gz" *.pkg.tar.zst', "_", args.repo)
        # repo-add produces symlinks; release assets need actual files.
        for kind in ("db", "files"):
            archive = stage / (args.repo + "." + kind + ".tar.gz")
            sign_file(archive)
            for suffix in ("", ".sig"):
                alias = stage / (args.repo + "." + kind + suffix)
                alias.unlink(missing_ok=True)
                shutil.copyfile(str(archive) + suffix, alias)
        # Keep the immediately preceding generation of packages that are still
        # supported so users with a cached database can finish installs.
        old = previous.get("packages", {})
        current = {a for entry in plan["packages"].values() for a in entry["assets"]}
        retained_set = {a for pkg in plan["packages"] for a in old.get(pkg, {}).get("assets", [])}
        if not old:
            release = json.loads(pathlib.Path("release.json").read_text())
            for asset in release["assets"]:
                name = asset["name"]
                if (".pkg.tar.zst" in name and any(name.startswith(pkg + "-") for pkg in plan["packages"])):
                    retained_set.add(name)
        retained = sorted(retained_set - current)
        manifest = {"schema": 1, "fingerprint": signing_fpr, "packages": plan["packages"],
                    "official": plan["official"], "retained": retained}
        (stage / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (stage / "expected-packages.txt").write_text("\n".join(sorted(all_names)) + "\n")

if __name__ == "__main__":
    main()
