#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tag=${1:?official tag}
commit=${2:?official commit SHA}
tag_object=${3:?annotated tag SHA}
previous=${4:?previously verified upstream commit}
workspace=${5:?empty destination path}
phase=${6:-all}
[[ $tag =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]
for sha in "$commit" "$tag_object" "$previous"; do [[ $sha =~ ^[0-9a-f]{40}$ ]]; done
baseline=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$root/policy/baseline.json")
source_dir="$workspace/source"

verified_checkout() {
    local rev=$1 location=$2
    git -C "$source_dir" cat-file -e "$rev^{commit}" 2>/dev/null ||
        git -C "$source_dir" fetch --quiet --no-tags --depth=1 upstream "$rev"
    git -C "$source_dir" worktree add --quiet --detach "$location" "$rev"
    trusted_submodule "$location"
}

trusted_submodule() {
    local checkout=$1
    local expected
    expected=$'[submodule "libraries/libnbtplusplus"]\n\tpath = libraries/libnbtplusplus\n\turl = https://github.com/FreesmTeam/libnbtplusplus.git'
    [[ $(cat "$checkout/.gitmodules") == "$expected" ]] || { echo "Review the changed submodule configuration."; exit 1; }
    git -C "$checkout" -c protocol.file.allow=never submodule update --init --depth=1 -- libraries/libnbtplusplus
}

if [[ $phase == source || $phase == all ]]; then
    mkdir -p "$source_dir"
    git -C "$source_dir" init --quiet
    git -C "$source_dir" remote add upstream https://github.com/FreesmTeam/FreesmLauncher.git
    git -C "$source_dir" fetch --quiet --no-tags --depth=1 upstream "refs/tags/$tag:refs/tags/$tag"
    [[ $(git -C "$source_dir" rev-parse "refs/tags/$tag") == "$tag_object" ]]
    [[ $(git -C "$source_dir" rev-parse "$tag^{commit}") == "$commit" ]]
    git -C "$source_dir" checkout --quiet --detach "$commit"
    trusted_submodule "$source_dir"
fi
if [[ $phase == audit || $phase == all ]]; then
    comparisons=()
    if [[ $commit != "$baseline" ]]; then
        verified_checkout "$baseline" "$workspace/reviewed"
        comparisons+=(--compare "$workspace/reviewed")
    fi
    if [[ $previous != "$baseline" && $previous != "$commit" ]]; then
        verified_checkout "$previous" "$workspace/previous"
        comparisons+=(--compare "$workspace/previous")
    fi
    git -C "$source_dir" diff --stat "$previous" "$commit"
    python3 "$root/scripts/audit.py" "$source_dir" "${comparisons[@]}" --report "$workspace/audit-report.json"
    for patch in "$root"/patches/*.patch; do
        if ! git -C "$source_dir" -c core.whitespace=trailing-space,space-before-tab apply --index --whitespace=error "$patch" \
                2> "$workspace/patch-error.txt"; then
            cat "$workspace/patch-error.txt" >&2
            python3 - "$workspace" <<'PYTHON'
import json
from pathlib import Path
import re
import sys
workspace = Path(sys.argv[1])
matches = re.findall(r"^error: patch failed: ([^:\n]+):([0-9]+)$", (workspace / "patch-error.txt").read_text(), re.M)
findings = [{"path": path, "line": int(line), "rule": "patch-conflict"} for path, line in matches]
(workspace / "audit-report.json").write_text(json.dumps(findings, indent=2) + "\n")
PYTHON
            exit 1
        fi
    done
    while IFS= read -r path; do
        git -C "$source_dir" --literal-pathspecs rm -r --ignore-unmatch -- "$path"
    done < "$root/policy/removed-launcher-paths.txt"
    git -C "$source_dir" diff --cached --check
    python3 "$root/scripts/audit.py" "$source_dir" --applied --report "$workspace/audit-report.json"
fi
