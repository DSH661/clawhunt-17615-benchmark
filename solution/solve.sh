#!/usr/bin/env bash
# Harbor reference-solution entry for #17615 — reference only (authoring host has no bash/Docker; syntax checked with bash -n when available).
# Applies solution/reference-solution.patch to the task workspace (default /workspace).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_ROOT="$(cd "$HERE/.." && pwd)"
TARGET="${TARGET:-/workspace}"
cd "$TARGET"
git -c core.autocrlf=false apply --whitespace=nowarn "$PKG_ROOT/solution/reference-solution.patch"
echo "reference-solution.patch applied to $TARGET"
