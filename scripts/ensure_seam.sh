#!/usr/bin/env bash
# Idempotently ensure the credential-pool strategy seam exists in the installed
# Hermes core. `hermes update` autostashes local core edits and does NOT restore
# them, which silently removes the seam that subscription-router depends on.
#
# Safe to run on a timer: exits 0 immediately when the seam is already present.
set -euo pipefail

HERMES_SRC="${HERMES_SRC:-/usr/local/lib/hermes-agent}"
CORE="$HERMES_SRC/agent/credential_pool.py"
SEL="$HERMES_SRC/agent/credential_pool_selection.py"
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH="$SELF_DIR/../patches/router-core-seam.patch"
LOG="${SEAM_LOG:-${HERMES_HOME:-$HOME/.hermes}/logs/subscription-seam.log}"
GATEWAY_UNIT="${GATEWAY_UNIT:-hermes-gateway.service}"

mkdir -p "$(dirname "$LOG")"
ts() { date -u +%FT%TZ; }

have_seam() {
  grep -q 'def register_credential_pool_strategy' "$CORE" 2>/dev/null \
    && grep -q 'CREDENTIAL_POOL_STRATEGY_REGISTRY' "$SEL" 2>/dev/null
}

if have_seam; then
  exit 0
fi

echo "$(ts) seam missing — re-applying $PATCH" >>"$LOG"
if ( cd "$HERMES_SRC" && patch -p1 --forward --no-backup-if-mismatch <"$PATCH" ) >>"$LOG" 2>&1; then
  echo "$(ts) seam re-applied" >>"$LOG"
  if have_seam; then
    # The running gateway loaded the plugin before the seam existed; restart so
    # it picks the seam up. Best-effort — never fail the guard on this.
    if systemctl is-active --quiet "$GATEWAY_UNIT" 2>/dev/null; then
      systemctl restart "$GATEWAY_UNIT" >>"$LOG" 2>&1 \
        && echo "$(ts) restarted $GATEWAY_UNIT to load the restored seam" >>"$LOG"
    fi
    exit 0
  fi
  echo "$(ts) ERROR: patch applied but seam still not detected" >>"$LOG"
  exit 1
fi

echo "$(ts) ERROR: failed to re-apply seam patch — failover is degraded until fixed." >>"$LOG"
echo "$(ts)   manual: ( cd $HERMES_SRC && patch -p1 < $PATCH )" >>"$LOG"
exit 1
