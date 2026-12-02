#!/usr/bin/env bash
# Regression test for subscription-router selection + its core seam.
# Exits non-zero on any failure. Run: bash run_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/scripts/self_test.py"
