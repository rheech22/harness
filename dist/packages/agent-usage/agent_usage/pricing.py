"""API-equivalent prices from LiteLLM's public price table, cached for a day."""

from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

from .records import Record

PRICES_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
MAX_AGE_S = 24 * 3600
# Family aliases that never name one priced model.
UNPRICEABLE = {"<synthetic>", "opus", "sonnet", "haiku", "fable"}


def load(cache_dir: Path, fetch: bool = True) -> dict:
    path = cache_dir / "prices.json"
    fresh = path.exists() and time.time() - path.stat().st_mtime < MAX_AGE_S
    if fetch and not fresh:
        try:
            req = urllib.request.Request(PRICES_URL, headers={"User-Agent": "agent-usage"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read()
            json.loads(body)
            cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(body)
            tmp.replace(path)
        except (OSError, ValueError):
            pass  # keep the stale table, or price nothing
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def index(table: dict) -> dict[str, dict]:
    """Model id → rates, with bare aliases for provider-prefixed ids (first-party providers first)."""
    out: dict[str, dict] = {}
    for name, rates in table.items():
        if isinstance(rates, dict) and "input_cost_per_token" in rates:
            out.setdefault(name.lower(), rates)
    preferred = ("anthropic/", "openai/", "gemini/", "vertex_ai/")
    for name in sorted(table, key=lambda n: not n.lower().startswith(preferred)):
        rates = table[name]
        if not isinstance(rates, dict) or "input_cost_per_token" not in rates:
            continue
        bare = name.lower().rsplit("/", 1)[-1]
        if bare.startswith("anthropic."):
            bare = bare[len("anthropic."):]
        out.setdefault(bare, rates)
    return out


def lookup(rates: dict[str, dict], model: str) -> dict | None:
    m = re.sub(r"\[.*\]$", "", model.lower()).strip()
    if not m or m in UNPRICEABLE:
        return None
    for candidate in (m, re.sub(r"-\d{8}$", "", m), m.replace(".", "-"), m.replace("-", ".", 1)):
        if candidate in rates:
            return rates[candidate]
    return None


def cost(r: Record, rates: dict | None) -> float | None:
    """uncached·input + cached·cache_read + 5m writes·write + 1h writes·write_1h + output·output."""
    if rates is None:
        return r["reported_cost"]
    rin = rates.get("input_cost_per_token") or 0.0
    rout = rates.get("output_cost_per_token") or 0.0
    rread = rates.get("cache_read_input_token_cost", rin)
    rwrite = rates.get("cache_creation_input_token_cost", rin)
    rwrite_1h = rates.get("cache_creation_input_token_cost_above_1hr", rwrite)
    short_writes = r["cache_write"] - r["cache_write_1h"]
    return (r["uncached"] * rin + r["cached"] * rread + short_writes * rwrite
            + r["cache_write_1h"] * rwrite_1h + r["output"] * rout)


def cost_parts(r: Record, rates: dict | None) -> tuple[float, float, float, float, float] | None:
    """(input, cache read, cache write, output, cache savings) in USD, or None without a price."""
    if rates is None:
        return None
    rin = rates.get("input_cost_per_token") or 0.0
    rout = rates.get("output_cost_per_token") or 0.0
    rread = rates.get("cache_read_input_token_cost", rin)
    rwrite = rates.get("cache_creation_input_token_cost", rin)
    rwrite_1h = rates.get("cache_creation_input_token_cost_above_1hr", rwrite)
    write = (r["cache_write"] - r["cache_write_1h"]) * rwrite + r["cache_write_1h"] * rwrite_1h
    # What the cached input would have cost as uncached input.
    savings = r["cached"] * max(0.0, rin - rread)
    return r["uncached"] * rin, r["cached"] * rread, write, r["output"] * rout, savings
