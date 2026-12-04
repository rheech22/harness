"""Subscription limits: one list of windows per provider.

Each window is {provider, name, used_percent, resets_at (epoch ms or None), captured_at (epoch ms)}.
"""

from __future__ import annotations

import json
import os
import re
import select
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

ACCOUNT_CACHE_S = 300


def _iso_ms(value: str | None) -> int | None:
    if not value:
        return None
    try:
        ms = int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None
    return ms if ms > 0 else None


def _window_name(minutes: int | None) -> str:
    if not minutes:
        return "Limit"
    if minutes % 10080 == 0:
        return "Weekly" if minutes == 10080 else f"{minutes // 10080} weeks"
    if minutes % 1440 == 0:
        return f"{minutes // 1440} days"
    return f"{minutes // 60} hours" if minutes % 60 == 0 else f"{minutes} minutes"


def codex(snapshot: dict | None) -> list[dict]:
    """The latest rate_limits a Codex rollout recorded."""
    if not snapshot:
        return []
    out = []
    for slot in ("primary", "secondary"):
        w = snapshot.get(slot)
        if not isinstance(w, dict) or w.get("used_percent") is None:
            continue
        resets = w.get("resets_at")
        out.append({
            "provider": "codex", "name": _window_name(w.get("window_minutes")),
            "used_percent": float(w["used_percent"]),
            "resets_at": int(resets) * 1000 if resets else None,
            "captured_at": snapshot.get("ts"),
        })
    return out


def antigravity(timeout_s: float = 20) -> list[dict]:
    """`agy usage --json`; a bucket reset at the Unix epoch has not started yet."""
    exe = shutil.which("agy")
    if not exe:
        return []
    try:
        proc = subprocess.run([exe, "usage", "--json"], capture_output=True, text=True, timeout=timeout_s)
        data = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    now = int(time.time() * 1000)
    out = []
    for group in ((data.get("command") or {}).get("data") or {}).get("groups") or []:
        for b in group.get("buckets") or []:
            remaining = b.get("remaining_fraction")
            if remaining is None:
                continue
            window = {"5h": "5 hours", "weekly": "Weekly"}.get(b.get("window"), b.get("window") or "Limit")
            out.append({
                "provider": "antigravity", "name": f"{group.get('name', '')} · {window}".strip(" ·"),
                "used_percent": round((1 - float(remaining)) * 100, 1),
                "resets_at": _iso_ms(b.get("reset_time")), "captured_at": now,
            })
    return out


def claude(cache_dir: Path) -> list[dict]:
    """The rate limits the Claude Code status line last received (saved by the harness status line)."""
    try:
        saved = json.loads((cache_dir / "claude-limits.json").read_text())
    except (OSError, ValueError):
        return []
    captured = _iso_ms(saved.get("captured_at"))
    rate_limits = saved.get("rate_limits") or {}
    out = []
    # Status line input: {"five_hour": {...}, "seven_day": {...}} with used_percentage and resets_at in seconds.
    for key, label in (("five_hour", "5 hours"), ("seven_day", "Weekly"), ("seven_day_opus", "Weekly · Opus"), ("seven_day_sonnet", "Weekly · Sonnet")):
        w = rate_limits.get(key)
        if isinstance(w, dict) and w.get("used_percentage") is not None:
            resets = w.get("resets_at")
            out.append({
                "provider": "claude", "name": label, "used_percent": float(w["used_percentage"]),
                "resets_at": int(resets) * 1000 if isinstance(resets, (int, float)) else _iso_ms(resets),
                "captured_at": captured,
            })
    # Row form some versions send: {"limits": [{kind, percent, resets_at, scope}]}.
    limits = rate_limits.get("limits") or []
    for w in limits:
        if not isinstance(w, dict) or w.get("percent") is None:
            continue
        scope = ((w.get("scope") or {}).get("model") or {}).get("display_name")
        label = {"session": "5 hours", "weekly_all": "Weekly", "weekly_scoped": "Weekly"}.get(w.get("kind"), w.get("group") or w.get("kind") or "Limit")
        out.append({
            "provider": "claude", "name": f"{label} · {scope}" if scope else label,
            "used_percent": float(w["percent"]), "resets_at": _iso_ms(w.get("resets_at")), "captured_at": captured,
        })
    return out


# --- account reads, cached because each one starts the CLI ---------------------

def _cached(cache_dir: Path, name: str, read):
    path = cache_dir / f"{name}.json"
    try:
        if time.time() - path.stat().st_mtime < ACCOUNT_CACHE_S:
            return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    value = read()
    if value is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(value))
        tmp.replace(path)
    return value


def _codex_rpc(timeout_s: float = 20) -> dict | None:
    """account/rateLimits/read through `codex app-server`; Codex handles its own sign-in."""
    exe = shutil.which("codex")
    if not exe:
        return None
    try:
        proc = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None
    try:
        def send(message: dict) -> None:
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()

        def reply(request_id: int) -> dict | None:
            end = time.time() + timeout_s
            while time.time() < end:
                ready, _, _ = select.select([proc.stdout], [], [], 0.5)
                if not ready:
                    continue
                line = proc.stdout.readline()
                if not line:
                    return None
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if message.get("id") == request_id:
                    return message
            return None

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "agent-usage", "version": "0"}}})
        if reply(1) is None:
            return None
        send({"jsonrpc": "2.0", "method": "initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": None})
        message = reply(2)
        return (message or {}).get("result")
    except (OSError, ValueError):
        return None
    finally:
        proc.kill()


def codex_account(cache_dir: Path) -> tuple[list[dict], list[dict], str | None]:
    """Limit windows, reset credits and plan from the Codex account."""
    result = _cached(cache_dir, "codex-account", _codex_rpc)
    if not result:
        return [], [], None
    limits = result.get("rateLimits") or {}
    now = int(time.time() * 1000)
    windows = []
    for slot in ("primary", "secondary"):
        w = limits.get(slot)
        if isinstance(w, dict) and w.get("usedPercent") is not None:
            windows.append({
                "provider": "codex", "name": _window_name(w.get("windowDurationMins")),
                "used_percent": float(w["usedPercent"]),
                "resets_at": int(w["resetsAt"]) * 1000 if w.get("resetsAt") else None, "captured_at": now,
            })
    credits = []
    for c in (result.get("rateLimitResetCredits") or {}).get("credits") or []:
        if c.get("status") != "available":
            continue
        credits.append({
            "provider": "codex", "title": c.get("title") or "Reset", "description": c.get("description") or "",
            "expires_at": int(c["expiresAt"]) * 1000 if c.get("expiresAt") else None,
            "granted_at": int(c["grantedAt"]) * 1000 if c.get("grantedAt") else None,
        })
    return windows, credits, limits.get("planType")


USAGE_LINE = re.compile(r"^Current (week|session)(?: \(([^)]+)\))?: (\d+(?:\.\d+)?)% used(?: · resets (.+))?$")


def _parse_reset(text: str | None, now: datetime) -> int | None:
    """'Dec 8 at 10pm (Asia/Seoul)' or '4:30am (Asia/Seoul)', read in the local zone."""
    if not text:
        return None
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    m = re.fullmatch(r"(?:([A-Za-z]{3}) (\d{1,2}) at )?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.IGNORECASE)
    if not m:
        return None
    month, day, hour, minute, half = m.groups()
    hour = int(hour) % 12 + (12 if half.lower() == "pm" else 0)
    minute = int(minute or 0)
    if month:
        # A year keeps strptime from refusing day-of-month without one.
        when = datetime.strptime(f"{now.year} {month} {day}", "%Y %b %d").replace(hour=hour, minute=minute)
        if when < now.replace(hour=0, minute=0, second=0, microsecond=0):
            when = when.replace(year=now.year + 1)
    else:
        when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when < now:
            when = datetime.fromtimestamp(when.timestamp() + 86400)
    return int(when.timestamp() * 1000)


def parse_claude_usage(text: str, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    out = []
    for line in text.splitlines():
        m = USAGE_LINE.match(line.strip())
        if not m:
            continue
        period, scope, pct, reset = m.groups()
        base = "5 hours" if period == "session" else "Weekly"
        name = base if not scope or scope == "all models" else f"{base} · {scope}"
        out.append({"provider": "claude", "name": name, "used_percent": float(pct),
                    "resets_at": _parse_reset(reset, now), "captured_at": int(now.timestamp() * 1000)})
    return out


def _claude_usage_text(timeout_s: float = 60) -> str | None:
    """`claude -p /usage`: Claude Code reads its own sign-in; nothing is saved as a session."""
    exe = shutil.which("claude")
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence"],
                                  cwd=cwd, capture_output=True, text=True, timeout=timeout_s)
        events = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    for event in events if isinstance(events, list) else [events]:
        if isinstance(event, dict) and event.get("type") == "result" and isinstance(event.get("result"), str):
            return event["result"]
    return None


def claude_account(cache_dir: Path) -> list[dict]:
    text = _cached(cache_dir, "claude-usage", lambda: (lambda t: {"text": t} if t else None)(_claude_usage_text()))
    return parse_claude_usage(text["text"]) if text else []


# --- Claude reset credits: only the account usage API reports them ---------------

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
RESET_KINDS = {
    "session": ("5-hour reset", "Refills the 5-hour limit."),
    "weekly": ("Weekly reset", "Refills the weekly limit."),
    "fable": ("Fable reset", "Refills the Fable allowance and gives back what Fable used of the weekly limit."),
    "full": ("Full reset", "Refills the 5-hour and weekly limits."),
}


def _claude_token() -> str | None:
    """The Claude Code sign-in from the macOS Keychain, or from ~/.claude/.credentials.json elsewhere."""
    raw = None
    if shutil.which("security"):
        try:
            proc = subprocess.run(["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
                                  capture_output=True, text=True, timeout=30)
            raw = proc.stdout if proc.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            raw = None
    if raw is None:
        base = os.environ.get("CLAUDE_CONFIG_DIR")
        try:
            raw = ((Path(base).expanduser() if base else Path.home() / ".claude") / ".credentials.json").read_text()
        except OSError:
            return None
    try:
        return json.loads(raw)["claudeAiOauth"]["accessToken"]
    except (ValueError, KeyError, TypeError):
        return None


def _grant_kind(grant: dict) -> str:
    """Claude Code's grouping: giving back weekly usage marks a Fable reset, else the declared type, else what it clears."""
    if grant.get("gives_back_weekly"):
        return "fable"
    if grant.get("type") in RESET_KINDS:
        return grant["type"]
    clears = grant.get("clears") or []
    session = "five_hour" in clears
    other = any(c != "five_hour" for c in clears)
    return "session" if session and not other else "weekly" if other and not session else "full"


def parse_claude_credits(usage: dict) -> list[dict]:
    program = usage.get("cedar_ember") or {}
    out = []
    for grant in program.get("grants") or []:
        if not isinstance(grant, dict) or not grant.get("resets_left") or grant.get("paused"):
            continue
        title, description = RESET_KINDS[_grant_kind(grant)]
        for _ in range(int(grant["resets_left"])):
            out.append({"provider": "claude", "title": title, "description": description,
                        "expires_at": _iso_ms(grant.get("ends_at")), "granted_at": None})
    return out


def _claude_usage_api(timeout_s: float = 20) -> dict | None:
    import urllib.request

    token = _claude_token()
    if not token:
        return None
    version = "0"
    exe = shutil.which("claude")
    if exe:
        try:
            version = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout.split()[0]
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
    # The endpoint answers 429 to clients that do not identify as Claude Code.
    request = urllib.request.Request(CLAUDE_USAGE_URL, headers={
        "Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20", "User-Agent": f"claude-code/{version}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            usage = json.loads(response.read())
    except (OSError, ValueError):
        return None
    # Only the parsed credits are cached; the token never leaves this function.
    return {"credits": parse_claude_credits(usage)}


def claude_credits(cache_dir: Path) -> list[dict] | None:
    """Available Claude reset credits, or None when the account could not be read."""
    result = _cached(cache_dir, "claude-credits", _claude_usage_api)
    return None if result is None else result["credits"]
