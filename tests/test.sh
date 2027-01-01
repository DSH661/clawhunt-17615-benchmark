#!/usr/bin/env bash
# Harbor verification entry for #17615 (EMR cross-module evolution, 55 checks).
# Reference only on the authoring host (no bash/Docker executed there); syntax checked.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_ROOT="$(cd "$HERE/.." && pwd)"
TARGET="${TARGET:-/workspace}"
OUT="${OUT:-/tmp/emr-17615-verifier-report.json}"
export PYTHONUTF8=1
export EMR_DB_HOST="${EMR_DB_HOST:-127.0.0.1}"
export EMR_DB_PORT="${EMR_DB_PORT:-5432}"
export EMR_DB_USER="${EMR_DB_USER:-postgres}"
export EMR_DB_PASSWORD="${EMR_DB_PASSWORD:-}"
# The verifier drives its own scratch databases through these variables.
export EMR_VERIFY_PG_HOST="${EMR_VERIFY_PG_HOST:-$EMR_DB_HOST}"
export EMR_VERIFY_PG_PORT="${EMR_VERIFY_PG_PORT:-$EMR_DB_PORT}"
export EMR_VERIFY_PG_USER="${EMR_VERIFY_PG_USER:-$EMR_DB_USER}"
export EMR_VERIFY_PG_PASSWORD="${EMR_VERIFY_PG_PASSWORD:-$EMR_DB_PASSWORD}"
python -X utf8 "$PKG_ROOT/verifier/run_verifier.py" --target "$TARGET" --label harbor --out "$OUT"
