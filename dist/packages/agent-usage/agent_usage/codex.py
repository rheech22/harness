"""Codex: rollout files in ~/.codex/sessions/**/*.jsonl.

Newer rollouts write one token_usage_record per model response, keyed by response_id; that
ledger is used when present. Older rollouts only have token_count events, whose
last_token_usage is the usage of the latest response.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .claude import parse_ts
from .records import Record, record

FORK_COPY_WINDOW_MS = 1000


def root() -> Path:
    base = os.environ.get("CODEX_HOME")
    return (Path(base).expanduser() if base else Path.home() / ".codex") / "sessions"


def files() -> list[Path]:
    base = root()
    return sorted(base.rglob("*.jsonl")) if base.is_dir() else []


def _usage_record(model: str, session: str, ts: int, key: str, usage: dict, fast: bool) -> Record | None:
    cached = int(usage.get("cached_input_tokens") or 0)
    cache_write = int(usage.get("cache_write_input_tokens") or 0)
    output = int(usage.get("output_tokens") or 0)
    # input_tokens counts the cached part too.
    uncached = max(0, int(usage.get("input_tokens") or 0) - cached - cache_write)
    if uncached + cached + cache_write + output == 0:
        return None  # context-size and compaction markers
    reasoning = min(output, int(usage.get("reasoning_output_tokens") or 0))
    return record("codex", model, session, ts, key, uncached=uncached, cached=cached,
                  cache_write=cache_write, output=output, reasoning=reasoning, fast=fast)


def read(path: Path) -> tuple[list[Record], dict | None]:
    """Records in one rollout, and the latest rate_limits snapshot it holds (with its timestamp)."""
    ledger: list[Record] = []
    events: list[Record] = []
    limits: dict | None = None
    session = path.stem
    model = ""
    fast = False
    meta_ts: int | None = None
    forked = False
    previous_total: dict | None = None
    previous_last: dict | None = None
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = row.get("type")
            payload = row.get("payload") or {}
            ts = parse_ts(row.get("timestamp"))
            if kind == "session_meta" and meta_ts is None:
                session = payload.get("id") or payload.get("session_id") or session
                meta_ts = ts
                source = payload.get("source")
                spawned = isinstance(source, dict) and (((source.get("subagent") or {}).get("thread_spawn") or {}).get("parent_thread_id"))
                forked = bool(payload.get("forked_from_id") or spawned)
            elif kind == "turn_context":
                model = payload.get("model") or model
            elif kind == "event_msg" and payload.get("type") == "thread_settings_applied":
                tier = (payload.get("thread_settings") or {}).get("service_tier")
                fast = tier in ("priority", "fast")
            elif kind == "token_usage_record" and ts is not None:
                usage = payload.get("usage") or {}
                response = payload.get("response_id")
                key = f"codex:resp:{response}" if response else f"codex:{session}:{ts}"
                r = _usage_record(payload.get("model") or model, payload.get("session_id") or session, ts, key, usage, fast)
                if r:
                    ledger.append(r)
            elif kind == "event_msg" and payload.get("type") == "token_count" and ts is not None:
                if isinstance(payload.get("rate_limits"), dict):
                    limits = {"ts": ts, **payload["rate_limits"]}
                info = payload.get("info") or {}
                last = info.get("last_token_usage")
                total = info.get("total_token_usage")
                if not isinstance(last, dict):
                    continue
                # The same cumulative total repeated means no new response.
                if total is not None and total == previous_total:
                    continue
                if total is None and last == previous_last:
                    continue
                previous_total, previous_last = total, last
                # A fork starts with a burst of usage copied from its parent.
                if forked and meta_ts is not None and ts <= meta_ts + FORK_COPY_WINDOW_MS:
                    continue
                r = _usage_record(model, session, ts, f"codex:{session}:{ts}:{last.get('total_tokens')}", last, fast)
                if r:
                    events.append(r)
    return (ledger if ledger else events), limits
