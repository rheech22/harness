"""show — display a file or URL in a terminal-browser pane beside this Rex pane.

The browser runs inside a pane created with `rex split`, so it gets a real
terminal even when `show` is called from an agent's shell, which has no TTY.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from . import __version__
from .render import render_markdown_file

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "rex-show"


class ShowError(Exception):
    pass


def _run(*cmd: str) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise ShowError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed: {detail}")
    return result.stdout


def _json(*cmd: str):
    return json.loads(_run(*cmd))


# Pure helpers ------------------------------------------------------------------


def to_url(target: str, cwd: Path | None = None) -> str:
    """A local path becomes an absolute, percent-encoded file:// URL; a URL passes through."""
    path = Path(target).expanduser()
    if not path.is_absolute():
        path = (cwd or Path.cwd()) / path
    if path.exists():
        return "file://" + urllib.parse.quote(str(path.resolve()))
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("localhost") or "." in target:
        return target
    raise ShowError(f"no such file: {target}")


def window_of(view: dict, block_id: str) -> dict | None:
    """The window in a session view that holds block_id."""
    for window in view.get("windows", []):
        for layer in window.get("layers", []):
            if any(b.get("block_id") == block_id for b in layer.get("blocks", [])):
                return window
    return None


def window_blocks(window: dict) -> set[str]:
    return {b["block_id"] for layer in window.get("layers", []) for b in layer.get("blocks", [])}


def pick_browser(listing: dict, window: dict) -> tuple[str, str] | None:
    """(key, block) of a browser attached to a pane that really exists in window.

    terminal-browser can report a pane that Rex never created, so check both.
    """
    live = window_blocks(window)
    for browser in listing.get("browsers", []):
        pane = browser.get("pane") or {}
        if pane.get("tab") == window["window_id"] and pane.get("pane") in live:
            return browser["key"], pane["pane"]
    return None


# Rex and terminal-browser -------------------------------------------------------


def _check_prerequisites() -> str:
    block = os.environ.get("REX_BLOCK")
    if not block:
        raise ShowError("not in a Rex pane (REX_BLOCK is unset); show needs Rex and terminal-browser")
    for tool in ("rex", "terminal-browser"):
        if not shutil.which(tool):
            raise ShowError(f"{tool} is not on PATH; show needs Rex and terminal-browser")
    return block


def _current_window(block: str) -> dict:
    window = window_of(_json("rex", "session", "inspect", block, "--json"), block)
    if not window:
        raise ShowError(f"can't find the tab holding {block}")
    return window


def _listing() -> dict:
    try:
        return _json("terminal-browser", "ls", "--all", "--json")
    except (ShowError, json.JSONDecodeError):
        return {"browsers": []}


def _navigate(key: str, url: str) -> None:
    # agent-browser's `open` adds a tab; navigate the active tab in place instead.
    _run("terminal-browser", "action", "--browser", key, "--", "eval", f"location.assign({json.dumps(url)}); 'ok'")
    subprocess.run(["terminal-browser", "action", "--browser", key, "done"], capture_output=True)


def _open_pane(block: str, url: str, wait: float = 10.0) -> tuple[str, str | None]:
    created = _json(
        "rex", "split", "-b", block, "--split=right", "--label", "Browser", "--focus=false", "--json",
        "--", "terminal-browser", "open", "--no-merge", url,
    )
    pane = (created.get("block_ids") or [created.get("block_id")])[0]
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        for browser in _listing().get("browsers", []):
            if (browser.get("pane") or {}).get("pane") == pane:
                return pane, browser["key"]
        time.sleep(0.25)
    return pane, None


def _prepare(target: str) -> str:
    path = Path(target).expanduser()
    if path.is_file() and path.suffix.lower() in (".md", ".markdown"):
        CACHE.mkdir(parents=True, exist_ok=True)
        target = str(render_markdown_file(path, CACHE / f"{path.stem}.html"))
    return to_url(target)


def show(target: str, new: bool = False) -> str:
    block = _check_prerequisites()
    url = _prepare(target)
    window = _current_window(block)
    if not new:
        found = pick_browser(_listing(), window)
        if found:
            key, pane = found
            _navigate(key, url)
            return f"showing {url} in {pane} (browser {key})"
    pane, key = _open_pane(block, url)
    if key is None:
        return f"opened pane {pane}, but the browser hasn't registered yet"
    return f"showing {url} in {pane} (browser {key})"


def close() -> str:
    block = _check_prerequisites()
    found = pick_browser(_listing(), _current_window(block))
    if not found:
        return "no browser pane in this tab"
    _run("rex", "api", "call", "-s", block, "block.close", json.dumps({"block_id": found[1]}))
    return f"closed {found[1]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="show",
        description="Show a file, Markdown document or URL in a terminal-browser pane beside this Rex pane. "
        "Reuses this tab's browser pane, or opens one on the right. Markdown is rendered to HTML in "
        f"{CACHE}.",
    )
    parser.add_argument("target", nargs="?", help="file path or URL")
    parser.add_argument("--new", action="store_true", help="always open a new browser pane")
    parser.add_argument("--close", action="store_true", help="close this tab's browser pane")
    parser.add_argument("--version", action="version", version=f"show {__version__}")
    args = parser.parse_args(argv)
    try:
        if args.close:
            print(close())
        elif args.target:
            print(show(args.target, new=args.new))
        else:
            parser.print_help()
            return 1
    except ShowError as error:
        print(f"show: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
