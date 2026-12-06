import json
import sqlite3
from argparse import Namespace
from pathlib import Path

import pytest

from agent_usage import antigravity, claude, cli, codex, limits, pricing
from agent_usage.cli import render
from agent_usage.records import merge_copies, record


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return path


def test_claude_reads_assistant_usage_and_merges_streamed_copies(tmp_path):
    usage = {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 20,
             "cache_creation": {"ephemeral_1h_input_tokens": 5}, "output_tokens": 7}
    rows = [
        {"type": "assistant", "timestamp": "2026-12-01T00:00:00Z", "sessionId": "s", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-opus-5-5", "usage": {**usage, "output_tokens": 3}}},
        {"type": "assistant", "timestamp": "2026-12-01T00:00:01Z", "sessionId": "s", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-opus-5-5", "usage": usage}},
        {"type": "assistant", "timestamp": "2026-12-01T00:00:02Z", "sessionId": "s", "requestId": "r2",
         "message": {"id": "m2", "model": "<synthetic>", "usage": usage}},
        {"type": "user", "timestamp": "2026-12-01T00:00:03Z", "message": {"usage": usage}},
    ]
    found = merge_copies(claude.read(write_jsonl(tmp_path / "a.jsonl", rows)))
    assert len(found) == 1
    r = found[0]
    assert (r["uncached"], r["cached"], r["cache_write"], r["cache_write_1h"], r["output"]) == (10, 100, 20, 5, 7)


def test_codex_prefers_the_response_ledger_over_token_count_events(tmp_path):
    usage = {"input_tokens": 120, "cached_input_tokens": 100, "cache_write_input_tokens": 0, "output_tokens": 9, "reasoning_output_tokens": 4}
    rows = [
        {"type": "session_meta", "timestamp": "2026-12-01T00:00:00Z", "payload": {"id": "t1"}},
        {"type": "turn_context", "timestamp": "2026-12-01T00:00:01Z", "payload": {"model": "gpt-6.2-sol"}},
        {"type": "token_usage_record", "timestamp": "2026-12-01T00:00:02Z", "payload": {"response_id": "resp_1", "model": "gpt-6.2-sol", "usage": usage}},
        {"type": "event_msg", "timestamp": "2026-12-01T00:00:02Z", "payload": {"type": "token_count", "info": {"last_token_usage": usage, "total_token_usage": usage},
         "rate_limits": {"primary": {"used_percent": 21.0, "window_minutes": 10080, "resets_at": 1796888688}}}},
    ]
    found, snapshot = codex.read(write_jsonl(tmp_path / "r.jsonl", rows))
    assert len(found) == 1 and found[0]["key"] == "codex:resp:resp_1"
    assert (found[0]["uncached"], found[0]["cached"], found[0]["output"], found[0]["reasoning"]) == (20, 100, 9, 4)
    window = limits.codex(snapshot)[0]
    assert window["name"] == "Weekly" and window["used_percent"] == 21.0 and window["resets_at"] == 1796888688000


def test_codex_events_skip_repeats_markers_and_a_forks_copied_burst(tmp_path):
    def count(ts: str, total: int, last: int) -> dict:
        return {"type": "event_msg", "timestamp": ts, "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": last, "output_tokens": 1, "total_tokens": last + 1},
            "total_token_usage": {"input_tokens": total, "output_tokens": 1, "total_tokens": total + 1}}}}
    rows = [
        {"type": "session_meta", "timestamp": "2026-12-01T00:00:00.000Z", "payload": {"id": "fork", "forked_from_id": "parent"}},
        count("2026-12-01T00:00:00.500Z", 50, 50),   # copied from the parent: skipped
        count("2026-12-01T00:00:05Z", 80, 30),
        count("2026-12-01T00:00:06Z", 80, 30),       # same cumulative total: skipped
        {"type": "event_msg", "timestamp": "2026-12-01T00:00:07Z", "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": 0, "output_tokens": 0}, "total_token_usage": {"input_tokens": 81}}}},  # marker
    ]
    found, _ = codex.read(write_jsonl(tmp_path / "f.jsonl", rows))
    assert [r["uncached"] for r in found] == [30]


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def field(number: int, value: int | bytes) -> bytes:
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    return varint(number << 3 | 2) + varint(len(value)) + value


def test_antigravity_decodes_generations_and_merges_by_call_id(tmp_path):
    usage = field(1, 1532) + field(2, 1000) + field(3, 50) + field(5, 400) + field(9, 30) + field(11, b"call-1")
    when = field(1, 1796400000) + field(2, 0)
    generation = field(1, field(3, 1532) + field(4, usage) + field(9, field(4, when)) + field(19, b"Gemini 4 Neon"))
    db = tmp_path / "conv.db"
    con = sqlite3.connect(db)
    con.execute("create table gen_metadata (idx integer primary key, data blob)")
    con.executemany("insert into gen_metadata values (?, ?)", [(0, generation), (1, generation)])
    con.commit()
    con.close()
    candidates, models = antigravity.read(db)
    assert len(candidates) == 2 and models == {1532: "gemini-4-neon"}
    [r] = antigravity.resolve(candidates, models)
    assert r["model"] == "gemini-4-neon" and r["ts"] == 1796400000000
    assert (r["uncached"], r["cached"], r["output"], r["reasoning"]) == (1000, 400, 50, 30)
    assert antigravity.rate_model("gemini-pro-orchestrator-neon") == "gemini-4-neon"


def test_cost_splits_cache_reads_and_one_hour_writes():
    rates = {"input_cost_per_token": 1.0, "output_cost_per_token": 10.0, "cache_read_input_token_cost": 0.1,
             "cache_creation_input_token_cost": 1.25, "cache_creation_input_token_cost_above_1hr": 2.0}
    r = record("claude", "m", "s", 0, "k", uncached=2, cached=10, cache_write=4, cache_write_1h=1, output=3)
    assert pricing.cost(r, rates) == 2 * 1.0 + 10 * 0.1 + 3 * 1.25 + 1 * 2.0 + 3 * 10.0
    unpriced = record("claude", "m", "s", 0, "k", reported_cost=0.5)
    assert pricing.cost(unpriced, None) == 0.5


def test_price_lookup_finds_provider_prefixed_and_dated_ids():
    table = {"anthropic/claude-opus-5-5": {"input_cost_per_token": 4e-6}, "gpt-6.2-sol": {"input_cost_per_token": 2e-6}}
    idx = pricing.index(table)
    assert pricing.lookup(idx, "claude-opus-5-5")["input_cost_per_token"] == 4e-6
    assert pricing.lookup(idx, "gpt-6.2-sol-20261101")["input_cost_per_token"] == 2e-6
    assert pricing.lookup(idx, "opus") is None


def test_claude_limits_come_from_the_saved_status_line_input(tmp_path):
    (tmp_path / "claude-limits.json").write_text(json.dumps({
        "captured_at": "2026-12-04T17:28:38Z",
        "rate_limits": {"five_hour": {"used_percentage": 12, "resets_at": 1796410000}, "seven_day": {"used_percentage": 82, "resets_at": 1796734800}},
    }))
    windows = limits.claude(tmp_path)
    assert [(w["name"], w["used_percent"]) for w in windows] == [("5 hours", 12.0), ("Weekly", 82.0)]
    assert limits.claude(tmp_path / "missing") == []


def test_page_embeds_data_without_closing_its_script():
    page = render({"columns": [], "daily": [], "hourly": [], "sessions": [], "limits": [], "unpriced_models": ["</script><b>"],
                   "errors": [], "generated_at": 0, "scan_seconds": 0})
    assert "__DATA__" not in page
    assert "</script><b>" not in page


@pytest.fixture
def dashboard_data():
    return {
        "generated_at": 1796446800000, "columns": [], "daily": [], "hourly": [],
        "sessions": [], "limits": [], "errors": [], "unpriced_models": [],
    }


def test_open_serves_the_cached_dashboard_before_the_worker_runs(tmp_path, monkeypatch, dashboard_data):
    out = tmp_path / "dashboard.html"
    cli.write_page(dashboard_data, out)
    commands = []
    pages = []
    monkeypatch.setattr(cli.shutil, "which", lambda _: "/test/browser")
    monkeypatch.setattr(cli.subprocess, "Popen", lambda command, **_: commands.append(command))
    monkeypatch.setattr(cli.os, "execv", lambda _, args: pages.append(Path(args[-1])))
    args = Namespace(out=out, no_fetch=False, no_limits=False)

    assert cli.open_with_loading(args) == 0
    assert cli.open_with_loading(args) == 0

    first, second = pages
    assert cli._cached_data(first) == dashboard_data
    assert cli._cached_data(second) == dashboard_data
    assert first.parent != second.parent
    assert [command[-4:] for command in commands] == [
        ["--out", str(out), "--live-dir", str(first.parent)],
        ["--out", str(out), "--live-dir", str(second.parent)],
    ]


def test_background_worker_keeps_the_newest_cache_and_notifies_on_failure(tmp_path, monkeypatch, dashboard_data):
    out = tmp_path / "dashboard.html"
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    args = Namespace(out=out, live_dir=first, no_fetch=False, no_limits=False)
    monkeypatch.setattr(cli.collect, "build", lambda **_: dashboard_data)
    assert cli._build_ready(args) == 0
    assert cli._cached_data(out) == dashboard_data
    script = (first / "refresh.js").read_text()
    assert json.loads(script.removeprefix("window.agentUsageRefresh(").removesuffix(");\n")) == dashboard_data

    older = dict(dashboard_data, generated_at=1796446799000)
    args.live_dir = second
    monkeypatch.setattr(cli.collect, "build", lambda **_: older)
    assert cli._build_ready(args) == 0
    assert cli._cached_data(out) == dashboard_data

    def fail(**_):
        raise OSError("collection unavailable")

    monkeypatch.setattr(cli.collect, "build", fail)
    with pytest.raises(OSError, match="collection unavailable"):
        cli._build_ready(args)
    assert cli._cached_data(out) == dashboard_data
    assert (second / "refresh.js").read_text() == "window.agentUsageRefresh(null);\n"


def test_claude_usage_text_gives_overall_and_fable_weekly_windows():
    from datetime import datetime
    text = ("Current week (all models): 82% used · resets Dec 8 at 10pm (Asia/Seoul)\n"
            "Current week (Fable): 98% used · resets Dec 8 at 10pm (Asia/Seoul)\n"
            "Current session: 12% used · resets 4:30am (Asia/Seoul)\n")
    windows = limits.parse_claude_usage(text, now=datetime(2026, 12, 5, 2, 40))
    assert [(w["name"], w["used_percent"]) for w in windows] == [("Weekly", 82.0), ("Weekly · Fable", 98.0), ("5 hours", 12.0)]
    assert datetime.fromtimestamp(windows[0]["resets_at"] / 1000) == datetime(2026, 12, 8, 22, 0)
    assert datetime.fromtimestamp(windows[2]["resets_at"] / 1000) == datetime(2026, 12, 5, 4, 30)


def test_claude_credits_group_grants_like_claude_code():
    usage = {"cedar_ember": {"grants": [
        {"id": "a", "resets_left": 2, "gives_back_weekly": True, "ends_at": "2026-12-20T00:00:00Z"},
        {"id": "b", "resets_left": 1, "clears": ["five_hour"]},
        {"id": "c", "resets_left": 1, "clears": ["five_hour", "seven_day"]},
        {"id": "d", "resets_left": 0, "type": "weekly"},
        {"id": "e", "resets_left": 1, "type": "weekly", "paused": True},
    ]}}
    assert [c["title"] for c in limits.parse_claude_credits(usage)] == ["Fable reset", "Fable reset", "5-hour reset", "Full reset"]
    assert limits.parse_claude_credits({"cedar_ember": None}) == []
