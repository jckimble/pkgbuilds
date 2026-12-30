#!/usr/bin/env python3
"""Reconcile the desired package sources against the last successful release."""
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess

NAME = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
ASSET = re.compile(r"^[A-Za-z0-9@._+~-]+\.pkg\.tar\.zst(?:\.sig)?$")

def run(*args):
    return subprocess.check_output(args, text=True).strip()

def read_json(path, default):
    return json.loads(pathlib.Path(path).read_text()) if pathlib.Path(path).is_file() else default

def plan(official, previous, available, sources, fingerprint, helper, force=False, test=False):
    desired, build = {}, []
    old = previous.get("packages", {})
    official_skips = sorted(set(sources) & set(official))
    for name, rev in sorted(sources.items()):
        if name in official:
            continue
        deps = {}
        if name in ("xorgxrdp", "xorgxrdp-glamor"):
            deps = {"xorg-server": official["xorg-server"], "xrdp": official.get("xrdp", sources.get("xrdp"))}
            if deps["xrdp"] is None:
                raise ValueError(name + " requires xrdp")
        elif name == "pipewire-module-xrdp":
            deps = {"libpipewire": official["libpipewire"]}
        elif name == "yay":
            deps = {"pacman": official["pacman"]}
        elif name == "pacrepo-cli":
            deps = {"python": ".".join(official["python"].split(".")[:2])}
        revision = hashlib.sha256(json.dumps([rev, deps, helper], sort_keys=True).encode()).hexdigest()
        prior = old.get(name, {})
        files = prior.get("assets", [])
        reusable = (
            previous.get("fingerprint") == fingerprint and prior.get("revision") == revision
            and isinstance(files, list) and bool(files)
            and all(isinstance(a, str) and ASSET.fullmatch(a) and a in available for a in files)
            and all((a + ".sig" in files) for a in files if not a.endswith(".sig"))
            and all((a.removesuffix(".sig") in files) for a in files if a.endswith(".sig"))
            and any(not a.endswith(".sig") for a in files)
        )
        rebuild = force or not reusable or (test and name == "jckimble-keyring")
        desired[name] = {"revision": revision, "dependencies": deps, "assets": [] if rebuild else files}
        if rebuild:
            build.append(name)
    removed = sorted(set(old) - set(desired))
    # Existing installations have a stable tag and filename; the manifest is
    # a checkpoint only after the actual database and assets are published.
    tracked = {a for entry in old.values() for a in entry.get("assets", [])}
    retained = set(previous.get("retained", []))
    stale = sorted(a for a in available if ASSET.fullmatch(a) and a not in tracked | retained)
    return {"schema": 1, "fingerprint": fingerprint, "packages": desired, "build": build,
            "removed": removed, "official": official_skips, "stale": stale}

def package_sources():
    # Enumerate gitlinks from the parent commit, before any AUR clone.
    # Packages promoted to extra can disappear from the AUR entirely.
    sources = {}
    tree = subprocess.check_output(["git", "ls-tree", "-z", "HEAD"], text=True)
    for record in tree.split("\0"):
        if not record:
            continue
        meta, name = record.split("\t", 1)
        mode, kind, revision = meta.split()
        if mode == "160000" or (kind == "tree" and pathlib.Path(name, "PKGBUILD").is_file()):
            if not NAME.fullmatch(name):
                raise ValueError("invalid package name: " + name)
            sources[name] = revision
    return sources

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--fingerprint", required=True)
    ap.add_argument("--repo", required=True)
    args = ap.parse_args()
    official = {}
    for line in pathlib.Path("official.txt").read_text().splitlines():
        cols = line.split()
        if len(cols) >= 3 and cols[0] in ("core", "extra"):
            official[cols[1]] = cols[2]
    if not {"pacman", "xorg-server", "python"} <= set(official):
        raise ValueError("incomplete official package database")
    sources = package_sources()
    previous = read_json("previous-manifest.json", {})
    release = read_json("release.json", {"assets": []})
    available = {a["name"] for a in release["assets"]}
    helper = hashlib.sha256(pathlib.Path(".github/scripts/build-package.sh").read_bytes() + pathlib.Path("config.json").read_bytes()).hexdigest()
    result = plan(official, previous, available, sources, args.fingerprint, helper, args.force, args.test)
    fixed = {args.repo + suffix for suffix in (".db", ".db.sig", ".db.tar.gz", ".db.tar.gz.sig", ".files", ".files.sig", ".files.tar.gz", ".files.tar.gz.sig")}
    dirty = bool(result["build"] or result["removed"] or result["stale"] or not previous or not fixed <= available)
    pathlib.Path("plan.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("packages=" + json.dumps(result["build"], separators=(",", ":")), file=out)
        print("publish=" + str(dirty or args.test).lower(), file=out)

if __name__ == "__main__":
    main()
