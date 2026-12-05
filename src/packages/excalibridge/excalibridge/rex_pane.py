"""Open the Excalidraw viewer in a terminal-browser pane beside the current Rex pane.

Agent shells have no TTY, so `terminal-browser open --split` cannot split directly.
Creating the pane with `rex split` gives terminal-browser a real PTY, and reusing an
existing terminal-browser pane in the same Rex tab avoids stacking extra splits.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from urllib.parse import parse_qs, urlparse

from excalibridge.adapters.rex import find_rex


class RexPaneError(Exception):
    pass


def _run(*cmd: str, timeout: float = 10.0) -> str:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as err:
        raise RexPaneError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed: {err}") from err
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RexPaneError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed: {detail}")
    return result.stdout


def _json(*cmd: str, timeout: float = 10.0):
    raw = _run(*cmd, timeout=timeout)
    start = raw.find("{")
    if start < 0:
        raise RexPaneError(f"expected JSON from {cmd[0]}: {raw[:200]}")
    return json.loads(raw[start:])


def can_open_in_rex() -> bool:
    """True when running in a Rex pane with both `rex` and `terminal-browser` available."""
    return bool(os.environ.get("REX_BLOCK", "").strip() and find_rex() and shutil.which("terminal-browser"))


def window_of(view: dict, block_id: str) -> dict | None:
    """The window in a Rex session inspect view that contains block_id."""
    for window in view.get("windows", []):
        for layer in window.get("layers", []):
            if any(b.get("block_id") == block_id for b in layer.get("blocks", [])):
                return window
    return None


def window_blocks(window: dict) -> set[str]:
    return {b["block_id"] for layer in window.get("layers", []) for b in layer.get("blocks", [])}


def pick_browser(listing: dict, window: dict) -> dict | None:
    """A terminal-browser entry attached to a live pane in the current Rex window."""
    live = window_blocks(window)
    for browser in listing.get("browsers", []):
        pane = browser.get("pane") or {}
        if pane.get("tab") == window.get("window_id") and pane.get("pane") in live:
            return browser
    return None


def _url_key(url: str) -> tuple[str, str, str, str] | None:
    u = urlparse(url)
    if u.path != "/_excalibridge/viewer":
        return None
    qs = parse_qs(u.query)
    file_rel = qs.get("file", [""])[0]
    if not file_rel:
        return None
    token = qs.get("rex_token", [""])[0]
    return (u.netloc, u.path, file_rel, token)


def pick_matching_tab(browser: dict, url: str) -> str | None:
    """Find an existing tab already showing the exact same canvas and Rex binding."""
    target = _url_key(url)
    if target is None:
        return None
    for tab in browser.get("tabs", []):
        tab_id = tab.get("id")
        tab_url = str(tab.get("url") or "")
        if tab_id is not None and _url_key(tab_url) == target:
            return str(tab_id)
    return None


def _listing(tb: str) -> dict:
    try:
        return _json(tb, "ls", "--all", "--json")
    except (RexPaneError, json.JSONDecodeError, subprocess.TimeoutExpired):
        return {"browsers": []}


def _focus_tab(tb: str, key: str, tab_id: str) -> None:
    _run(tb, "action", "--browser", key, "--tab", tab_id, "--follow", "--", "eval", "'ok'")
    subprocess.run([tb, "action", "--browser", key, "done"], capture_output=True)


def _open_new_tab(tb: str, key: str, url: str) -> None:
    _run(tb, "new-tab", "--browser", key, url)


def _open_split_pane(rex_exe: str, tb: str, block: str, url: str, server: str = "", wait: float = 10.0) -> tuple[str, str | None]:
    base = [rex_exe] + (["-S", server] if server else [])
    created = _json(
        *base, "split", "-b", block, "--split=right", "--label", "Excalidraw", "--focus=false", "--json",
        "--", tb, "open", "--no-merge", url,
    )
    pane = (created.get("block_ids") or [created.get("block_id")])[0]
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        for browser in _listing(tb).get("browsers", []):
            if (browser.get("pane") or {}).get("pane") == pane:
                return pane, str(browser["key"])
        time.sleep(0.25)
    raise RexPaneError(f"terminal-browser did not register in pane {pane} within {wait:.0f}s")


def open_url(url: str, *, new_pane: bool = False) -> dict:
    """Open `url` in a terminal-browser pane beside the current Rex pane."""
    block = os.environ.get("REX_BLOCK", "").strip()
    if not block:
        raise RexPaneError("not in a Rex pane (REX_BLOCK is unset)")
    rex_exe = find_rex()
    if not rex_exe:
        raise RexPaneError("rex is not on PATH")
    tb = shutil.which("terminal-browser")
    if not tb:
        raise RexPaneError("terminal-browser is not on PATH")
    server = os.environ.get("REX_SERVER", "").strip()
    base = [rex_exe] + (["-S", server] if server else [])

    if not new_pane:
        window = window_of(_json(*base, "session", "inspect", block, "--json"), block)
        if window:
            browser = pick_browser(_listing(tb), window)
            if browser:
                key = str(browser["key"])
                pane = str((browser.get("pane") or {}).get("pane") or "")
                tab_id = pick_matching_tab(browser, url)
                if tab_id is not None:
                    _focus_tab(tb, key, tab_id)
                    return {"mode": "reuse-tab", "pane": pane, "browser": key, "tab": tab_id}
                _open_new_tab(tb, key, url)
                return {"mode": "new-tab", "pane": pane, "browser": key}

    pane, key = _open_split_pane(rex_exe, tb, block, url, server=server)
    return {"mode": "split", "pane": pane, "browser": key}
