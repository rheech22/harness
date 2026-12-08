"""Scan every provider, price the records, and bucket them for the dashboard."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path

from . import antigravity, claude, codex, limits, pricing
from .records import Record, merge_copies

CACHE_DIR = Path.home() / ".cache" / "agent-usage"
DAYS = 90
HOURS = 48


def scan(cache_dir: Path = CACHE_DIR) -> tuple[list[Record], dict | None, list[str]]:
    """All records, the latest Codex rate-limit snapshot, and files that could not be read."""
    from .scan_cache import ScanCache
    cache = ScanCache(cache_dir)
    records: list[Record] = []
    errors: list[str] = []
    for path in claude.files():
        try:
            records += cache.read("claude", path, claude.read)
        except OSError:
            errors.append(str(path))
    codex_limits: dict | None = None
    for path in codex.files():
        try:
            found, snapshot = cache.read("codex", path, codex.read)
        except OSError:
            errors.append(str(path))
            continue
        records += found
        if snapshot and (codex_limits is None or snapshot["ts"] > codex_limits["ts"]):
            codex_limits = snapshot
    candidates: list[dict] = []
    models: dict[int, str] = {}
    for path in antigravity.files():
        try:
            found_candidates, found_models = cache.read("antigravity", path, antigravity.read)
        except Exception:  # a database being written or in an unknown layout
            errors.append(str(path))
            continue
        candidates += found_candidates
        for k, v in found_models.items():
            models.setdefault(k, v)
    cache.close()
    records = merge_copies(records) + antigravity.resolve(candidates, models)
    return records, codex_limits, errors


def _day_start(ms: int) -> int:
    d = datetime.fromtimestamp(ms / 1000).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(d.timestamp() * 1000)


def _hour_start(ms: int) -> int:
    d = datetime.fromtimestamp(ms / 1000).replace(minute=0, second=0, microsecond=0)
    return int(d.timestamp() * 1000)


def aggregate(records: list[Record], codex_snapshot: dict | None, errors: list[str],
              rates: dict, with_limits: bool = True, cache_dir: Path = CACHE_DIR) -> dict:
    started = time.time()
    now = int(time.time() * 1000)
    day_floor = _day_start(int((datetime.now() - timedelta(days=DAYS - 1)).timestamp() * 1000))
    hour_floor = _hour_start(now - (HOURS - 1) * 3600 * 1000)

    daily: dict[tuple, list] = {}
    hourly: dict[tuple, list] = {}
    sessions: dict[tuple, set] = {}
    unpriced: dict[str, int] = {}
    for r in records:
        if r["ts"] < day_floor:
            continue
        lookup_model = antigravity.rate_model(r["model"]) if r["provider"] == "antigravity" else r["model"]
        model_rates = pricing.lookup(rates, lookup_model)
        cost = pricing.cost(r, model_rates)
        parts = pricing.cost_parts(r, model_rates) or (0.0, 0.0, 0.0, 0.0, 0.0)
        if cost is None:
            unpriced[f"{r['provider']}/{r['model']}"] = unpriced.get(f"{r['provider']}/{r['model']}", 0) + 1
        values = [r["uncached"], r["cached"], r["cache_write"], r["output"], r["reasoning"], cost or 0.0, 1,
                  0 if cost is not None else 1, *parts]
        for buckets, start in ((daily, _day_start(r["ts"])), (hourly, _hour_start(r["ts"]) if r["ts"] >= hour_floor else None)):
            if start is None:
                continue
            key = (start, r["provider"], r["model"])
            row = buckets.setdefault(key, [0, 0, 0, 0, 0, 0.0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0])
            for i, v in enumerate(values):
                row[i] += v
        sessions.setdefault((_day_start(r["ts"]), r["provider"]), set()).add(r["session"])

    def rows(buckets: dict) -> list[list]:
        return [[k[0], k[1], k[2], *v[:5], round(v[5], 6), v[6], v[7], *(round(x, 6) for x in v[8:])] for k, v in sorted(buckets.items())]

    windows: list[dict] = []
    credits: list[dict] = []
    credit_sources: list[str] = []
    plans: dict[str, str] = {}
    if with_limits:
        # Account reads are the freshest; the status line file and rollout snapshots are fallbacks.
        claude_windows = limits.claude_account(cache_dir) or limits.claude(cache_dir)
        codex_windows, credits, codex_plan = limits.codex_account(cache_dir)
        if codex_plan:
            plans["codex"] = codex_plan
        windows = claude_windows + (codex_windows or limits.codex(codex_snapshot)) + limits.antigravity()
        claude_credits = limits.claude_credits(cache_dir)
        credits = (claude_credits or []) + credits
        credit_sources = [name for name, ok in (("claude", claude_credits is not None), ("codex", bool(codex_plan))) if ok]
    return {
        "generated_at": now,
        "columns": ["start", "provider", "model", "uncached", "cached", "cache_write", "output", "reasoning", "cost", "calls", "unpriced_calls",
                    "cost_input", "cost_cache_read", "cost_cache_write", "cost_output", "cache_savings"],
        "daily": rows(daily),
        "hourly": rows(hourly),
        "sessions": [[k[0], k[1], len(v)] for k, v in sorted(sessions.items())],
        "limits": windows,
        "reset_credits": credits,
        "reset_credit_sources": credit_sources,
        "plans": plans,
        "unpriced_models": sorted(unpriced, key=lambda m: -unpriced[m]),
        "errors": errors,
        "scan_seconds": round(time.time() - started, 2),
    }


def build(fetch_prices: bool = True, with_limits: bool = True, cache_dir: Path = CACHE_DIR) -> dict:
    from . import hosts

    rates = pricing.index(pricing.load(cache_dir, fetch=fetch_prices))
    records, codex_snapshot, errors = scan(cache_dir)
    store = hosts.Store(cache_dir)
    local_id = hosts.local_id(cache_dir)
    records = store.save_records(local_id, records)
    local = aggregate(records, codex_snapshot, errors, rates, False, cache_dir)
    previous = next((h for h in store.statuses() if h["id"] == local_id), None)
    if previous:
        local.update(previous["account"])
    # Publish usage before potentially slow subscription queries.
    hosts.publish(cache_dir / "snapshot.json", hosts.snapshot(local_id, records, local))
    if with_limits:
        local = aggregate(records, codex_snapshot, errors, rates, True, cache_dir)
    snapshot = hosts.snapshot(local_id, records, local)
    hosts.publish(cache_dir / "snapshot.json", snapshot)
    store.accept(snapshot, "This Mac", local=True)
    hosts.sync(store)
    views = {}
    all_records = []
    statuses = store.statuses()
    for host in statuses:
        host_records = store.records(host["id"])
        all_records.extend(host_records)
        view = aggregate(host_records, None, [], rates, False, cache_dir)
        if with_limits:
            view.update(host["account"])
        view["generated_at"] = host["captured_at"]
        views[host["id"]] = view
        del host["account"]
    result = aggregate(merge_copies(all_records), None, errors, rates, False, cache_dir)
    # No account identity is available: limits are selected per host, never added.
    result.update(hosts= statuses, host_views=views, local_host=local_id)
    return result
