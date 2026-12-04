"""Claude Code: assistant messages in ~/.claude/projects/**/*.jsonl."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .records import Record, record

SKIPPED_MODELS = {"", "<synthetic>"}


def root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base).expanduser() if base else Path.home() / ".claude") / "projects"


def files() -> list[Path]:
    base = root()
    return sorted(base.rglob("*.jsonl")) if base.is_dir() else []


def parse_ts(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def _usage_record(model: str, session: str, ts: int, key: str, usage: dict, cost: float | None) -> Record:
    cache_creation = usage.get("cache_creation") or {}
    return record(
        "claude", model, session, ts, key,
        uncached=int(usage.get("input_tokens") or 0),
        cached=int(usage.get("cache_read_input_tokens") or 0),
        cache_write=int(usage.get("cache_creation_input_tokens") or 0),
        cache_write_1h=int(cache_creation.get("ephemeral_1h_input_tokens") or 0),
        output=int(usage.get("output_tokens") or 0),
        reported_cost=cost,
        fast=usage.get("speed") == "fast",
    )


def read(path: Path) -> list[Record]:
    out: list[Record] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = row.get("message") or {}
            usage = message.get("usage")
            if row.get("type") != "assistant" or not isinstance(usage, dict):
                continue
            model = message.get("model") or ""
            ts = parse_ts(row.get("timestamp"))
            if model in SKIPPED_MODELS or ts is None:
                continue
            session = row.get("sessionId") or path.stem
            # A streamed reply is written as several lines with the same message id and request id.
            key = f"claude:{message.get('id')}:{row.get('requestId')}"
            cost = row.get("costUSD")
            out.append(_usage_record(model, session, ts, key, usage, float(cost) if cost is not None else None))
            # Advisor calls made inside the turn are billed under their own model.
            for i, it in enumerate(usage.get("iterations") or []):
                if isinstance(it, dict) and it.get("type") == "advisor_message" and it.get("model"):
                    out.append(_usage_record(it["model"], session, ts, f"{key}:advisor:{i}", it, None))
    return out
