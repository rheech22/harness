"""agent-usage: build the dashboard, print its data, or show it in a floating Rex pane."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from importlib import resources
from pathlib import Path

from . import __version__, collect

PANE_LABEL = "agent-usage"
FLOAT_BOUNDS = [0.05, 0.05, 0.9, 0.9]
DATA_TAG = '<script id="data" type="application/json">'
LIVE_PREFIX = ".agent-usage-live-"


def _payload(data: dict | None) -> str:
    # Keep the JSON from closing its <script> element.
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def render(data: dict | None, *, live: bool = False) -> str:
    template = resources.files("agent_usage").joinpath("page.html").read_text(encoding="utf-8")
    return template.replace("__LIVE__", str(live).lower(), 1).replace("__DATA__", _payload(data), 1)


def _write_text(path: Path, text: str) -> None:
    file = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    tmp = Path(file.name)
    try:
        with file:
            file.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_page(data: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_text(out, render(data))
    return out


REX_CANDIDATES = (
    Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex",
)


def _cached_data(page: Path) -> dict | None:
    try:
        _, tag, body = page.read_text(encoding="utf-8").partition(DATA_TAG)
        if tag:
            data = json.loads(body.partition("</script>")[0])
            if isinstance(data, dict) and isinstance(data.get("generated_at"), (int, float)):
                required = ("columns", "daily", "hourly", "sessions", "limits", "errors", "unpriced_models")
                if all(isinstance(data.get(key), list) for key in required):
                    return data
    except (OSError, ValueError):
        pass
    return None


def _build_ready(args: argparse.Namespace) -> int:
    import fcntl

    ready = args.live_dir / "refresh.js"
    try:
        data = collect.build(fetch_prices=not args.no_fetch, with_limits=not args.no_limits)
        # Separate panes can finish out of order. Publish only a newer snapshot to the shared cache.
        with args.out.with_name(f"{args.out.name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            cached = _cached_data(args.out)
            if cached is None or data["generated_at"] >= cached["generated_at"]:
                write_page(data, args.out)
        _write_text(ready, f"window.agentUsageRefresh({_payload(data)});\n")
    except Exception:
        _write_text(ready, "window.agentUsageRefresh(null);\n")
        raise
    return 0


def open_with_loading(args: argparse.Namespace) -> int:
    """Open the last complete dashboard while a detached process collects fresh data."""
    browser = shutil.which("terminal-browser")
    if not browser:
        print("agent-usage: terminal-browser is not installed; run `agent-usage` and open the printed page", file=sys.stderr)
        return 1
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - 86400
    for previous in out.parent.glob(f"{LIVE_PREFIX}*"):
        try:
            if not previous.is_symlink() and previous.is_dir() and previous.stat().st_mtime < cutoff:
                shutil.rmtree(previous, ignore_errors=True)
        except FileNotFoundError:
            continue
    live_dir = Path(tempfile.mkdtemp(prefix=LIVE_PREFIX, dir=out.parent))
    cached = _cached_data(out)
    if cached is not None and args.no_limits:
        cached.update(limits=[], plans={}, reset_credits=[], reset_credit_sources=[])
        for view in cached.get("host_views", {}).values():
            view.update(limits=[], plans={}, reset_credits=[], reset_credit_sources=[])
    dashboard = live_dir / "dashboard.html"
    _write_text(dashboard, render(cached, live=True))
    _write_text(live_dir / "refresh.js", "")
    command = [sys.executable, "-m", "agent_usage.cli", "_build-ready", "--out", str(out), "--live-dir", str(live_dir)]
    if args.no_fetch:
        command.append("--no-fetch")
    if args.no_limits:
        command.append("--no-limits")
    # A new session keeps the build alive after this process becomes the browser.
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    os.execv(browser, [browser, "open", str(dashboard)])
    return 0


def _rex_exe() -> str:
    # A Rex action runs with the server's environment, whose PATH may not hold the rex CLI.
    found = shutil.which("rex")
    if found:
        return found
    for candidate in REX_CANDIDATES:
        if candidate.exists():
            return str(candidate)
    return "rex"


def _rex(*args: str) -> str:
    return subprocess.run([_rex_exe(), *args], check=True, capture_output=True, text=True).stdout


def _floating_layer(block: str) -> str | None:
    """The floating layer in block's window that already shows the dashboard."""
    view = json.loads(_rex("api", "call", "-s", block, "session.view"))
    for window in view.get("windows") or []:
        layers = window.get("layers") or []
        if not any(b.get("block_id") == block for layer in layers for b in layer.get("blocks") or []):
            continue
        for layer in layers:
            if layer.get("kind") != "floating":
                continue
            if any(b.get("label") == PANE_LABEL for b in layer.get("blocks") or []):
                return layer.get("layer_id")
    return None


def toggle_float(block: str) -> str:
    """Close the dashboard if it floats in this window; otherwise open it floating over the window."""
    existing = _floating_layer(block)
    if existing:
        _rex("api", "call", "-s", block, "session.close_layer", json.dumps({"layer_id": existing}))
        return "closed"
    exe = shutil.which("agent-usage") or str(Path(sys.argv[0]).resolve())
    created = json.loads(_rex("split", "-b", block, "--focus=true", "--label", PANE_LABEL, "--json", "--", exe, "open"))
    new_block = created["block_ids"][0]
    _rex("api", "call", "-s", block, "session.float_block", json.dumps({"block_id": new_block, "bounds": FLOAT_BOUNDS}))
    return "opened"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-usage", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("command", nargs="?", default="build", choices=["build", "open", "float", "json", "install-collector", "_build-ready"],
                        help="build: write the page and print its path (default); open: build and show it in this terminal "
                             "with terminal-browser; float: toggle the dashboard in a floating Rex pane; json: print the data")
    parser.add_argument("--out", type=Path, default=collect.CACHE_DIR / "dashboard.html")
    parser.add_argument("--no-fetch", action="store_true", help="use the cached price table without refreshing it")
    parser.add_argument("--no-limits", action="store_true", help="skip subscription limits (no agy call)")
    parser.add_argument("--block", help="float: the Rex pane whose window gets the dashboard (default: REX_BLOCK)")
    parser.add_argument("--live-dir", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.command == "install-collector":
        from .hosts import install_collector
        print(install_collector())
        return 0

    if args.command == "float":
        block = args.block or os.environ.get("REX_BLOCK")
        if not block:
            print("agent-usage: float needs a Rex pane: run it inside one or pass --block", file=sys.stderr)
            return 2
        print(toggle_float(block))
        return 0

    if args.command == "open":
        return open_with_loading(args)

    if args.command == "_build-ready":
        if args.live_dir is None:
            parser.error("_build-ready requires --live-dir")
        return _build_ready(args)
    data = collect.build(fetch_prices=not args.no_fetch, with_limits=not args.no_limits)
    if args.command == "json":
        json.dump(data, sys.stdout, ensure_ascii=False)
        print()
        return 0
    page = write_page(data, args.out)
    print(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
