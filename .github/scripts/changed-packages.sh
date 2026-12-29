#!/usr/bin/env bash
set -euo pipefail
before="${1:?base commit required}"
after="${2:?head commit required}"
declare -A build=() deleted=()

while IFS= read -r -d '' path; do
    package="${path%%/*}"
    [[ "$package" =~ ^[a-z0-9][a-z0-9@._+-]*$ ]] || continue
    if [[ -f "$package/PKGBUILD" ]]; then
        build["$package"]=1
    elif [[ -z "$(git ls-tree "$after" -- "$package")" ]]; then
        old=$(git ls-tree "$before" -- "$package")
        if [[ "$old" == 160000* ]] || git cat-file -e "$before:$package/PKGBUILD" 2>/dev/null; then
            deleted["$package"]=1
        fi
    fi
done < <(git diff --no-renames --name-only -z "$before" "$after")

if [[ -n "${build[xrdp]:-}" && -f xorgxrdp/PKGBUILD ]]; then
    build[xorgxrdp]=1
fi

json_array() {
    printf '%s\n' "$@" | jq -R -s -c 'split("\n") | map(select(length > 0)) | sort'
}
echo "added=$(json_array "${!build[@]}")" | tee -a "$GITHUB_OUTPUT"
echo "deleted=$(json_array "${!deleted[@]}")" | tee -a "$GITHUB_OUTPUT"
