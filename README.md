# subscription-router

Quota-aware **credential selection** for Hermes Agent credential pools. Choose which pooled
subscription account gets used with one of three deterministic strategies, each over a weekly or
session quota window:

| Strategy key | Behavior |
|---|---|
| `ending_soonest` *(default)* | Pick the account whose selected window resets soonest. |
| `least_remaining_quota` | Pick the account with the least quota left in the window (burn down near-empty accounts first). |
| `most_remaining_quota` | Pick the account with the most quota left (spread load onto the fullest account). |

Window suffix: `:weekly` or `:session` (e.g. `least_remaining_quota:session`). No suffix = weekly.

## How it works

The plugin registers six selection strategies into a small, generic core seam
(`register_credential_pool_strategy()` in `agent/credential_pool.py`). The Hermes credential pool
then consults the plugin when it selects an account for the configured provider. The plugin reads
`$HERMES_HOME/quota_cache.json` (the same cache the desktop Quota widget uses) and scores only
accounts it can identify **by exact id or label match** — it never guesses by position or name
similarity, never reads or copies API keys from the cache, and never touches secrets.

Safety semantics:

- Cache must exist and be fresh (≤ 30 min old; future-skewed caches rejected). Otherwise the
  plugin falls back to **pool-native load balancing** (pick the pooled credential with the fewest
  `request_count` — the same signal the built-in `least_used` strategy uses), so subscription
  failover keeps working even when no quota telemetry is available. A cache that is present but has
  no usable record for the provider/window also falls back this way.
- Accounts in cooldown / lockout (`cooldown_until` / `locked_until` in the future) are skipped.
- Accounts with no matching quota record, or no data for the requested window, are skipped.
- Ties break deterministically by account order in the pool.
- Zero-remaining accounts are treated as legitimately exhausted: under `most_remaining_quota`
  they simply score lowest and lose; under the other strategies they win only if their reset is
  genuinely soonest — the pool's own exhausted-credential cooldown still applies upstream.

## Requirements

- Hermes with the **credential-pool strategy seam**: a small generic registry
  (`register_credential_pool_strategy()` in `agent/credential_pool.py`, consulted by
  `get_pool_strategy()` and `CredentialPoolSelectionMixin._strategy_pick()`). Stock Hermes does not
  ship it. The seam lives in [`patches/router-core-seam.patch`](patches/router-core-seam.patch) and is
  (re-)applied by [`scripts/ensure_seam.sh`](scripts/ensure_seam.sh) — run it by hand, or rely on the
  installed `hermes-subscription-seam.timer` (every 10 min, idempotent). Without the seam the plugin
  cannot import and offers no selection.
- *(Optional)* `~/.hermes/quota_cache.json` with provider quota data (produced by the community
  `quota` plugin's fetchers). When absent or stale the plugin uses the load-balancing fallback
  described above — a quota cache is a refinement, not a hard dependency.

### Why the seam is not just "installed once"

`hermes update` autostashes local core edits and does **not** restore them. On 2026-11-30 that
silently removed the seam; on 2026-12-02 the plugin failed to import, the configured strategy fell
back to `fill_first`, and a Codex session (and its subagents) never failed over to the second
subscription. `scripts/ensure_seam.sh` + the timer re-assert the seam after every update and restart
the gateway when they had to repair it.

## Install

```bash
# from the release archive
mkdir -p ~/.hermes/plugins/subscription-router
tar -xzf subscription-router-1.0.1.tar.gz -C ~/.hermes/plugins/
```

## Configure

`config.yaml` (top level, per provider):

```yaml
credential_pool_strategies:
  openrouter: most_remaining_quota:weekly   # or any of the six keys below
```

Valid keys: `ending_soonest:weekly` *(default)*, `ending_soonest:session`,
`least_remaining_quota:weekly`, `least_remaining_quota:session`,
`most_remaining_quota:weekly`, `most_remaining_quota:session`.

Optionally register the delegation provider so routes are labelled with the active
strategy/window:

```yaml
plugins:
  enabled:
    - subscription-router
delegation:
  backends:
    subscription-router:
      strategy: "Most Remaining Quota"   # observability/label only
      window: weekly
```

Per-task strategy/window overrides are deliberately **not** supported: the credential pool
selects accounts per provider from config, so a per-task value could only relabel the route.
Selecting a strategy is a one-line config change.

## Test

```bash
HERMES_SRC=/path/to/hermes-agent ./run_tests.sh
```

Two suites run:

1. **Integration tests** (`tests/test_subscription_router.py`) against a Hermes checkout that has the
   seam applied — they drive the real `CredentialPool._select_unlocked()` path and prove each
   strategy changes the selected account. Needs `pytest ruamel.yaml pyyaml`.
2. **Selection self-test** (`scripts/self_test.py`) — loads the plugin into the live core registry and
   proves (a) a fresh quota cache steers selection to the most-remaining account (both directions) and
   (b) with no cache the telemetry fallback spreads load.

`RUN_TESTS=1 ./build.sh` runs both before packaging the release archives.

## Durability

The seam is a local core change, and `hermes update` drops local core edits. Installed on this host:

- `hermes-subscription-seam.timer` / `.service` — runs `scripts/ensure_seam.sh` every 10 min
  (and 3 min after boot). It no-ops when the seam is present; otherwise it re-applies
  `patches/router-core-seam.patch` and restarts `hermes-gateway.service`.
- Log: `$HERMES_HOME/logs/subscription-seam.log` (default `~/.hermes/logs/...`).

If a future core release changes the patched lines enough that `patch` cannot apply, the guard logs
an error and exits non-zero — failover is degraded until the patch (or the seam) is refreshed by hand.

## Rollback

Remove the `credential_pool_strategies` entry (or change the key back to a built-in strategy such
as `earliest_weekly_reset`) and remove the plugin directory. The seam itself is inert when no
plugin strategies are registered.

## License

MIT — Copyright (c) 2026 ErtzFiend.
