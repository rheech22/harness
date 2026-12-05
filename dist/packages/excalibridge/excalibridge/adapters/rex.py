"""Rex adapter: send the wake-up prompt into a Rex terminal block via `rex send` + `rex send-key enter`.

Config: {"type": "rex", "block": "<block id or label>", "server": "<optional>", "enter_delay_ms": 150}
If the send event carries `rex_block` (from a viewer URL bound to a Rex pane), that target takes precedence.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

_MACOS_REX_BIN = Path.home() / (
    "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/"
    "Rex Server.app/Contents/MacOS/rex"
)
DEFAULT_ENTER_DELAY_MS = 150
_LOCKS_GUARD = threading.Lock()
_TARGET_LOCKS: dict[tuple[str, str], threading.Lock] = {}


def _target_lock(server: str, block: str) -> threading.Lock:
    key = (server, block)
    with _LOCKS_GUARD:
        lock = _TARGET_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _TARGET_LOCKS[key] = lock
        return lock


def find_rex() -> str | None:
    """Locate the `rex` CLI, even from a background server launched outside a Rex pane."""
    found = shutil.which("rex")
    if found:
        return found
    bin_dir = os.environ.get("REX_BIN_DIR")
    if bin_dir:
        candidate = Path(bin_dir) / "rex"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    if _MACOS_REX_BIN.is_file() and os.access(_MACOS_REX_BIN, os.X_OK):
        return str(_MACOS_REX_BIN)
    return None


def detect_target() -> dict[str, str]:
    """Detect the current Rex block and server from environment variables or `rex whoami --json`."""
    block = os.environ.get("REX_BLOCK", "").strip()
    server = os.environ.get("REX_SERVER", "").strip()
    if block and server:
        return {"block": block, "server": server}
    exe = find_rex()
    if exe:
        try:
            cmd = [exe] + (["-S", server] if server else []) + ["whoami", "--json"]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if p.returncode == 0 and p.stdout.strip():
                info = json.loads(p.stdout)
                block = block or str(info.get("block_id") or "").strip()
                server = server or str(info.get("endpoint") or "").strip()
        except Exception:
            pass
    out: dict[str, str] = {}
    if block:
        out["block"] = block
    if server:
        out["server"] = server
    return out


def _validate_arg(value: str, label: str) -> str | None:
    if not value:
        return f"rex adapter requires a {label}"
    if value.startswith("-") or any(ord(c) < 32 for c in value):
        return f"invalid rex {label}: {value!r}"
    return None


def _single_line(text: str) -> str:
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def notify(event: dict, config: dict) -> dict:
    exe = find_rex()
    if not exe:
        return {"ok": False, "error": "rex not found on PATH"}

    block = str(event.get("rex_block") or config.get("block") or "").strip()
    err = _validate_arg(block, "block")
    if err:
        return {"ok": False, "error": err}

    server = str(event.get("rex_server") or config.get("server") or "").strip()
    if server:
        err = _validate_arg(server, "server")
        if err:
            return {"ok": False, "error": err}

    timeout = float(config.get("timeout", 10))
    delay_ms = max(0, int(config.get("enter_delay_ms", DEFAULT_ENTER_DELAY_MS)))
    base = [exe] + (["-S", server] if server else [])

    message = _single_line(str(event.get("message", "")))
    with _target_lock(server, block):
        p_send = subprocess.run(
            [*base, "send", "-b", block],
            input=message,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if p_send.returncode != 0:
            return {
                "ok": False,
                "block": block,
                "step": "send",
                "code": p_send.returncode,
                "stderr": p_send.stderr.strip()[-300:],
            }

        if delay_ms > 0:
            time.sleep(delay_ms / 1000.0)

        p_key = subprocess.run(
            [*base, "send-key", "-b", block, "enter"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if p_key.returncode != 0:
            return {
                "ok": False,
                "block": block,
                "step": "send-key",
                "code": p_key.returncode,
                "stderr": p_key.stderr.strip()[-300:],
            }

    return {"ok": True, "block": block}
