#!/usr/bin/env bash
set -euo pipefail
# Only a real 404 means a new repository. Network/auth errors must stop CI.
if ! gh api "repos/$GITHUB_REPOSITORY/releases/tags/repository" > release.json 2>release.err; then
    if grep -Fq 'HTTP 404' release.err; then
        echo '{"assets":[]}' > release.json
    else
        cat release.err >&2
        exit 1
    fi
fi
if jq -e '.assets[] | select(.name == "build-manifest.json")' release.json >/dev/null; then
    gh release download repository -R "$GITHUB_REPOSITORY" -p build-manifest.json -O previous-manifest.json
fi
rm -f release.err
