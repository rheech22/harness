"""One usage record per model call, shared by every provider reader."""

from __future__ import annotations

from typing import TypedDict

TOKEN_FIELDS = ("uncached", "cached", "cache_write", "cache_write_1h", "output", "reasoning")


class Record(TypedDict):
    provider: str  # "claude" | "codex" | "antigravity"
    model: str
    session: str
    ts: int  # epoch milliseconds
    key: str  # identity of the model call, for removing copies across files
    uncached: int  # input tokens not served from cache
    cached: int  # input tokens read from cache
    cache_write: int  # input tokens written to cache (all TTLs)
    cache_write_1h: int  # the part of cache_write with a one-hour TTL
    output: int  # output tokens, reasoning included
    reasoning: int  # the part of output spent on reasoning
    reported_cost: float | None  # cost the transcript itself reports, if any
    fast: bool


def record(provider: str, model: str, session: str, ts: int, key: str, **tokens: int | float | bool | None) -> Record:
    base: Record = {
        "provider": provider, "model": model, "session": session, "ts": ts, "key": key,
        "uncached": 0, "cached": 0, "cache_write": 0, "cache_write_1h": 0, "output": 0, "reasoning": 0,
        "reported_cost": None, "fast": False,
    }
    base.update(tokens)  # type: ignore[typeddict-item]
    return base


def total_tokens(r: Record) -> int:
    return r["uncached"] + r["cached"] + r["cache_write"] + r["output"]


def merge_copies(records: list[Record]) -> list[Record]:
    """Collapse records that share a key, keeping the largest value of each token field.

    Resumed and forked transcripts copy earlier calls, sometimes with partial usage, so the
    largest value is the most complete one.
    """
    merged: dict[str, Record] = {}
    for r in records:
        seen = merged.get(r["key"])
        if seen is None:
            merged[r["key"]] = dict(r)  # type: ignore[assignment]
            continue
        for field in TOKEN_FIELDS:
            seen[field] = max(seen[field], r[field])  # type: ignore[literal-required]
        seen["ts"] = min(seen["ts"], r["ts"])
        if not seen["model"]:
            seen["model"] = r["model"]
        if seen["reported_cost"] is None:
            seen["reported_cost"] = r["reported_cost"]
    return list(merged.values())
