"""agent-usage: build the dashboard, print its data, or show it in a floating Rex pane."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import __version__, collect

PANE_LABEL = "agent-usage"
FLOAT_BOUNDS = [0.05, 0.05, 0.9, 0.9]


def render(data: dict) -> str:
    template = resources.files("agent_usage").joinpath("page.html").read_text(encoding="utf-8")
    # Keep the JSON from closing its <script> element.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace("__DATA__", payload)


def write_page(data: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(render(data), encoding="utf-8")
    tmp.replace(out)
    return out


REX_CANDIDATES = (
    Path.home() / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex",
)


def _write_ready(page: Path) -> None:
    ready = page.with_name("ready.js")
    tmp = ready.with_suffix(".tmp")
    tmp.write_text(f"location.replace({json.dumps(page.name)} + '?' + Date.now());\n", encoding="utf-8")
    tmp.replace(ready)


def open_with_loading(args: argparse.Namespace) -> int:
    """Show a spinner at once, build the dashboard in a detached process, and let the spinner page follow it."""
    browser = shutil.which("terminal-browser")
    if not browser:
        print("agent-usage: terminal-browser is not installed; run `agent-usage` and open the printed page", file=sys.stderr)
        return 1
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_name("ready.js").unlink(missing_ok=True)
    loading = out.with_name("loading.html")
    loading.write_text(resources.files("agent_usage").joinpath("loading.html").read_text(encoding="utf-8"), encoding="utf-8")
    exe = shutil.which("agent-usage") or str(Path(sys.argv[0]).resolve())
    command = [exe, "_build-ready", "--out", str(out)] + (["--no-fetch"] if args.no_fetch else []) + (["--no-limits"] if args.no_limits else [])
    # A new session keeps the build alive after this process becomes the browser.
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    os.execv(browser, [browser, "open", str(loading)])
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
    parser.add_argument("command", nargs="?", default="build", choices=["build", "open", "float", "json", "_build-ready"],
                        help="build: write the page and print its path (default); open: build and show it in this terminal "
                             "with terminal-browser; float: toggle the dashboard in a floating Rex pane; json: print the data")
    parser.add_argument("--out", type=Path, default=collect.CACHE_DIR / "dashboard.html")
    parser.add_argument("--no-fetch", action="store_true", help="use the cached price table without refreshing it")
    parser.add_argument("--no-limits", action="store_true", help="skip subscription limits (no agy call)")
    parser.add_argument("--block", help="float: the Rex pane whose window gets the dashboard (default: REX_BLOCK)")
    args = parser.parse_args(argv)

    if args.command == "float":
        block = args.block or os.environ.get("REX_BLOCK")
        if not block:
            print("agent-usage: float needs a Rex pane: run it inside one or pass --block", file=sys.stderr)
            return 2
        print(toggle_float(block))
        return 0

    if args.command == "open":
        return open_with_loading(args)

    data = collect.build(fetch_prices=not args.no_fetch, with_limits=not args.no_limits)
    if args.command == "_build-ready":
        page = write_page(data, args.out)
        _write_ready(page)
        return 0
    if args.command == "json":
        json.dump(data, sys.stdout, ensure_ascii=False)
        print()
        return 0
    page = write_page(data, args.out)
    print(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
