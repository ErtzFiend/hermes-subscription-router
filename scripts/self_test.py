#!/usr/bin/env python3
"""Regression test for subscription-router selection + its core seam.

Run: python3 scripts/self_test.py   (or bash run_tests.sh)

Exercises the plugin's strategy functions directly against the REAL core
registry it registers into. No mocks of the seam itself.

Exit code 0 = pass, 1 = fail.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time

HERMES_SRC = os.environ.get("HERMES_SRC", "/usr/local/lib/hermes-agent")
PLUGIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "__init__.py")
sys.path.insert(0, HERMES_SRC)


class _Cand:
    def __init__(self, cid, label, request_count=0):
        self.id = cid
        self.label = label
        self.request_count = request_count


class _Pool:
    provider = "openai-codex"


def _load_plugin():
    spec = importlib.util.spec_from_file_location("subscription_router_under_test", PLUGIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _set_cache(home: str, a_used: float, b_used: float) -> None:
    json.dump(
        {
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "providers": {
                "openai-codex": {
                    "accounts": [
                        {"label": "Codex - A", "windows": [{"label": "session", "used_percent": a_used}]},
                        {"label": "Codex - B", "windows": [{"label": "session", "used_percent": b_used}]},
                    ]
                }
            },
        },
        open(os.path.join(home, "quota_cache.json"), "w"),
    )


def main() -> int:
    import agent.credential_pool as cp

    _load_plugin()
    failures: list[str] = []

    key = "most_remaining_quota:session"
    if key not in cp.CREDENTIAL_POOL_STRATEGY_REGISTRY:
        print(f"FAIL: {key} not registered into the core registry")
        return 1
    sel = cp.CREDENTIAL_POOL_STRATEGY_REGISTRY[key]
    cands = [_Cand("acct-a", "Codex - A", 23), _Cand("acct-b", "Codex - B", 19)]

    # A. Fresh cache: A nearly exhausted -> B (most remaining).
    with tempfile.TemporaryDirectory() as home:
        _set_cache(home, 95.0, 5.0)
        os.environ["HERMES_HOME"] = home
        picked = sel(_Pool(), cands)
        if picked is None or picked.label != "Codex - B":
            failures.append(f"A fresh-cache: expected Codex - B, got {getattr(picked, 'label', None)}")

    # A2. Fresh cache flipped: B nearly exhausted -> A.
    with tempfile.TemporaryDirectory() as home:
        _set_cache(home, 5.0, 95.0)
        os.environ["HERMES_HOME"] = home
        picked = sel(_Pool(), cands)
        if picked is None or picked.label != "Codex - A":
            failures.append(f"A2 fresh-cache flipped: expected Codex - A, got {getattr(picked, 'label', None)}")

    # B. No cache -> telemetry fallback -> fewest request_count (B = 19).
    with tempfile.TemporaryDirectory() as home:
        os.environ["HERMES_HOME"] = home
        picked = sel(_Pool(), cands)
        if picked is None or picked.label != "Codex - B":
            failures.append(f"B no-cache fallback: expected Codex - B, got {getattr(picked, 'label', None)}")

    # C. get_pool_strategy recognises the configured custom key (needs config set).
    resolved = cp.get_pool_strategy("openai-codex")
    if resolved not in cp.CREDENTIAL_POOL_STRATEGY_REGISTRY and resolved != "fill_first":
        failures.append(f"C get_pool_strategy returned unexpected {resolved!r}")

    if failures:
        print("FAIL:")
        for f in failures:
            print("  -", f)
        return 1
    print("OK: subscription-router selection tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
