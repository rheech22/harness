"""excalibridge command line."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import quote

from excalibridge import __version__, core


def _cfg(args) -> core.ProjectConfig:
    root = Path(args.root).resolve() if getattr(args, "root", None) else core.find_root()
    return core.ProjectConfig.load(root)


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ----------------------------------------------------------------- server lifecycle


def _server_alive(cfg: core.ProjectConfig) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{cfg.port}/_excalibridge/health", timeout=1.5) as r:
            info = json.loads(r.read())
            return info if info.get("root") == str(cfg.root) else {"ok": False, "other": info}
    except Exception:
        return None


def _start_daemon(cfg: core.ProjectConfig) -> None:
    rp = core.run_path(cfg.root)
    rp.parent.mkdir(parents=True, exist_ok=True)
    log = rp.with_suffix(".log")
    with log.open("ab") as lf:
        p = subprocess.Popen([sys.executable, "-m", "excalibridge.cli", "--root", str(cfg.root), "serve",
                              "--port", str(cfg.port), "--foreground"],
                             stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, start_new_session=True)
    rp.write_text(json.dumps({"pid": p.pid, "port": cfg.port, "root": str(cfg.root)}))
    for _ in range(40):
        time.sleep(0.1)
        if _server_alive(cfg):
            return
    raise SystemExit(f"server did not come up; see {log}")


def _stop_daemon(cfg: core.ProjectConfig) -> int | None:
    rp = core.run_path(cfg.root)
    if not rp.exists():
        return None
    info = json.loads(rp.read_text())
    pid = int(info["pid"])
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pid = None
    rp.unlink(missing_ok=True)
    if pid is not None:
        for _ in range(30):
            if _server_alive(cfg) is None:
                break
            time.sleep(0.1)
    return pid


def _ensure_daemon(cfg: core.ProjectConfig) -> bool:
    """Start the daemon if missing, or restart it if running an older version. Returns True if newly started."""
    alive = _server_alive(cfg)
    if alive and alive.get("ok"):
        if alive.get("version") == __version__:
            return False
        _stop_daemon(cfg)
        if _server_alive(cfg) is not None:
            raise SystemExit(
                f"excalibridge {alive.get('version')} is still serving port {cfg.port}; stop it before running {__version__}."
            )
    elif alive and alive.get("other"):
        raise SystemExit(
            f"port {cfg.port} is serving another root: {alive['other'].get('root')}. "
            f"Use `excalibridge config --port <n>`."
        )
    _start_daemon(cfg)
    return True


def cmd_serve(args):
    cfg = _cfg(args)
    if args.port:
        cfg.port = args.port
    if args.foreground:
        from excalibridge.server import serve
        return serve(cfg)
    if not _ensure_daemon(cfg):
        return print(f"already running on http://127.0.0.1:{cfg.port} for {cfg.root}")
    print(f"serving {cfg.root} on http://127.0.0.1:{cfg.port}")


def cmd_stop(args):
    cfg = _cfg(args)
    rp = core.run_path(cfg.root)
    if not rp.exists():
        return print("not running")
    pid = _stop_daemon(cfg)
    print(f"stopped pid {pid}" if pid is not None else "process already gone")


def cmd_status(args):
    cfg = _cfg(args)
    _print({"root": str(cfg.root), "port": cfg.port, "server": _server_alive(cfg), "notify": cfg.notify,
            "config": str(cfg.path), "inbox": str(core.inbox_path()), "version": __version__})


# ----------------------------------------------------------------- files


def cmd_new(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    path = cfg.root / rel
    if path.exists() and not args.force:
        raise SystemExit(f"{rel} exists (use --force to overwrite)")
    core.write_scene(path, core.empty_scene())
    core.mark_seen(cfg.root, rel)
    print(rel)


def _viewer_url(port: int, rel: str, rex_token: str = "") -> str:
    url = f"http://127.0.0.1:{port}/_excalibridge/viewer?file={quote(rel, safe='/')}"
    if rex_token:
        url += f"&rex_token={quote(rex_token, safe='')}"
    return url


def cmd_open(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    if not (cfg.root / rel).exists():
        core.write_scene(cfg.root / rel, core.empty_scene())
        core.mark_seen(cfg.root, rel)
    _ensure_daemon(cfg)
    rex_block = os.environ.get("REX_BLOCK", "").strip()
    rex_server = os.environ.get("REX_SERVER", "").strip()
    rex_token = core.register_rex_binding(cfg.root, rel, rex_block, rex_server) if rex_block else ""
    url = _viewer_url(cfg.port, rel, rex_token=rex_token)
    print(url)
    if not args.no_browser:
        from excalibridge import rex_pane
        if not args.system_browser and rex_pane.can_open_in_rex():
            try:
                rex_pane.open_url(url, new_pane=args.new_pane)
                return
            except rex_pane.RexPaneError as err:
                print(f"excalibridge: terminal-browser failed ({err}); falling back to system browser", file=sys.stderr)
        webbrowser.open(url)


def cmd_changes(args):
    cfg = _cfg(args)
    _print(core.changes_since_seen(cfg.root, core.rel_path(cfg.root, args.file), cfg.labels))


def cmd_embed(args):
    cfg = _cfg(args)
    at = tuple(float(v) for v in args.at.split(",")) if args.at else None
    if at is not None and len(at) != 2:
        raise ValueError("--at requires x,y")
    _print(core.add_embed(cfg.root, args.file, args.html, at=at, width=args.width, height=args.height))


def cmd_ask(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    at = tuple(float(v) for v in args.at.split(",")) if args.at else None
    _print(core.add_question(cfg.root, rel, args.question, title=args.title, at=at, width=args.width, labels=cfg.labels,
                             number=args.number, section=args.section))


def cmd_tidy(args):
    cfg = _cfg(args)
    _print(core.tidy(cfg.root, core.rel_path(cfg.root, args.file)))


def cmd_section(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    at = tuple(float(v) for v in args.at.split(",")) if args.at else None
    wrap_y = tuple(float(v) for v in args.wrap_y.split(",")) if args.wrap_y else None
    _print(core.add_section(cfg.root, rel, args.title, width=args.width, height=args.height, at=at, wrap_y=wrap_y))


def cmd_seen(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    core.mark_seen(cfg.root, rel)
    print(f"seen {rel}")


def cmd_reply(args):
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    at = tuple(float(v) for v in args.at.split(",")) if args.at else None
    out = core.add_reply(cfg.root, rel, args.text, near=args.near, at=at,
                         prefix=args.prefix if args.prefix is not None else cfg.labels["reply"],
                         color=args.color, font_size=args.size)
    _print(out)


def cmd_send(args):
    """Simulate the viewer's send button (useful for testing adapters)."""
    cfg = _cfg(args)
    rel = core.rel_path(cfg.root, args.file)
    body = json.dumps({"note": args.note or "", "changes": core.changes_since_seen(cfg.root, rel)["count"]}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{cfg.port}/_excalibridge/send?file={rel}", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        _print(json.loads(r.read()))


# ----------------------------------------------------------------- config


def cmd_config(args):
    cfg = _cfg(args)
    changed = False
    if args.port:
        cfg.port = args.port; changed = True
    for key, val in (args.label or []):
        cfg.labels[key] = val; changed = True
    if args.theme is not None:
        cfg.viewer_theme = args.theme
        changed = True
    if changed:
        cfg.save()
    _print({"root": str(cfg.root), "port": cfg.port, "notify": cfg.notify, "labels": cfg.labels,
            "viewer_theme": cfg.viewer_theme, "path": str(cfg.path)})


def cmd_notify(args):
    cfg = _cfg(args)
    if args.action == "list":
        return _print(cfg.notify)
    if args.action == "remove":
        before = len(cfg.notify)
        cfg.notify = [n for i, n in enumerate(cfg.notify) if str(i) != args.target and n.get("type") != args.target]
        cfg.save()
        return print(f"removed {before - len(cfg.notify)}")
    if args.action == "add":
        entry = {"type": args.kind}
        if args.kind == "rex":
            from excalibridge.adapters.rex import detect_target
            detected = detect_target()
            block = (args.block or detected.get("block") or "").strip()
            if not block:
                raise SystemExit("--block is required for rex outside a Rex pane (REX_BLOCK is unset)")
            entry["block"] = block
            server = (args.server or detected.get("server") or "").strip()
            if server:
                entry["server"] = server
            if args.enter_delay_ms is not None:
                entry["enter_delay_ms"] = args.enter_delay_ms
            had_rex = any(n.get("type") == "rex" for n in cfg.notify)
            cfg.notify = [n for n in cfg.notify if n.get("type") != "rex"]
            cfg.notify.append(entry)
            cfg.save()
            verb = "updated" if had_rex else "added"
            print(f"{verb} rex ({block})")
            return
        elif args.kind == "t3":
            if not args.url:
                raise SystemExit("--url is required for t3")
            entry["url"] = args.url
        elif args.kind == "herdr":
            if not args.target:
                raise SystemExit("--target is required for herdr (agent name or id)")
            entry["target"] = args.target
            entry["wait"] = bool(args.wait)
        elif args.kind == "command":
            if not args.run:
                raise SystemExit("--run is required for command")
            entry["run"] = args.run
        else:
            raise SystemExit(f"unknown adapter {args.kind}")
        cfg.notify.append(entry)
        cfg.save()
        print(f"added {args.kind}")
    if args.action == "test":
        from excalibridge.adapters import dispatch
        ev = core.make_event(cfg.root, args.file or "test.excalidraw", "adapter test", 0)
        _print(dispatch(ev, cfg.notify))


# ----------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="excalibridge", description="A shared Excalidraw canvas between you and your coding agent.")
    p.add_argument("--version", action="version", version=f"excalibridge {__version__}")
    p.add_argument("--root", help="project root (default: git top-level of the current directory)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("open", help="start the server if needed and open a canvas in the browser")
    s.add_argument("file")
    s.add_argument("--no-browser", action="store_true", help="print the URL without opening a browser")
    s.add_argument("--system-browser", action="store_true", help="open in the OS default browser even inside Rex")
    s.add_argument("--new-pane", action="store_true", help="open a new terminal-browser pane in Rex instead of reusing one")
    s.set_defaults(fn=cmd_open)

    s = sub.add_parser("embed", help="append an interactive project HTML page to a canvas")
    s.add_argument("file"); s.add_argument("html", help="existing project HTML path (not HTML source)")
    s.add_argument("--at", help="x,y; default: below existing content")
    s.add_argument("--width", type=float, default=640); s.add_argument("--height", type=float, default=440)
    s.set_defaults(fn=cmd_embed)

    s = sub.add_parser("new", help="create an empty .excalidraw file")
    s.add_argument("file"); s.add_argument("--force", action="store_true"); s.set_defaults(fn=cmd_new)

    s = sub.add_parser("changes", help="what changed since the agent last looked (JSON)")
    s.add_argument("file"); s.set_defaults(fn=cmd_changes)

    s = sub.add_parser("seen", help="mark the current file as seen by the agent")
    s.add_argument("file"); s.set_defaults(fn=cmd_seen)

    s = sub.add_parser("reply", help="add an agent reply (blue text) to the canvas")
    s.add_argument("file"); s.add_argument("text")
    s.add_argument("--near", help="element id to place the reply under")
    s.add_argument("--at", help="x,y coordinates instead of --near")
    s.add_argument("--prefix", default=None, help="defaults to the project's reply label"); s.add_argument("--color", default=core.AGENT_COLOR)
    s.add_argument("--size", type=int, default=12); s.set_defaults(fn=cmd_reply)

    s = sub.add_parser("ask", help="add a question card with an answer line for the user")
    s.add_argument("file"); s.add_argument("question"); s.add_argument("--title")
    s.add_argument("--at", help="x,y of the card; default: below everything"); s.add_argument("--width", type=float, default=420)
    s.add_argument("--number", type=int, help="force the question number (default: continue after existing Q<n> headings)")
    s.add_argument("--section", type=int, help="section index to place the card in (default: the latest section)")
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("tidy", help="space stacked sections apart and (re)apply section styling")
    s.add_argument("file"); s.set_defaults(fn=cmd_tidy)

    s = sub.add_parser("section", help="add a titled section (Excalidraw frame); new cards go into the latest section")
    s.add_argument("file"); s.add_argument("title")
    s.add_argument("--width", type=float, default=900); s.add_argument("--height", type=float, default=260)
    s.add_argument("--at", help="x,y; default: right of the last section, wrapping to a new row past the canvas width")
    s.add_argument("--wrap-y", help="y0,y1: wrap the existing elements whose top is in this range instead of placing a new empty section (write --wrap-y=-30,790 for a negative start)")
    s.set_defaults(fn=cmd_section)

    s = sub.add_parser("send", help="simulate the send button (for testing adapters)")
    s.add_argument("file"); s.add_argument("--note"); s.set_defaults(fn=cmd_send)

    s = sub.add_parser("serve", help="run the local server (daemon by default)")
    s.add_argument("--port", type=int); s.add_argument("--foreground", action="store_true"); s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("stop", help="stop the server for this project"); s.set_defaults(fn=cmd_stop)
    s = sub.add_parser("status", help="show server, config, and inbox locations"); s.set_defaults(fn=cmd_status)

    s = sub.add_parser("config", help="show or change project config")
    s.add_argument("--port", type=int)
    s.add_argument("--theme", choices=core.VIEWER_THEMES, help="set the project's viewer theme")
    s.add_argument("--label", nargs=2, action="append", metavar=("KEY", "TEXT"),
                   help="override a label, e.g. --label answer '답변: ' --label reply '답: '")
    s.set_defaults(fn=cmd_config)

    s = sub.add_parser("notify", help="manage wake-up adapters")
    s.add_argument("action", choices=["list", "add", "remove", "test"])
    s.add_argument("kind", nargs="?", help="rex | t3 | herdr | command (for add)")
    s.add_argument("--block", help="Rex block id or label (default: current $REX_BLOCK)")
    s.add_argument("--server", help="Rex server address or label (default: current $REX_SERVER)")
    s.add_argument("--enter-delay-ms", type=int, help="delay between rex send and Enter key in ms (default: 150)")
    s.add_argument("--url"); s.add_argument("--target"); s.add_argument("--wait", action="store_true")
    s.add_argument("--run"); s.add_argument("--file")
    s.set_defaults(fn=cmd_notify)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    if args.cmd == "notify" and args.action == "remove" and args.kind:
        args.target = args.target or args.kind
    args.fn(args)


if __name__ == "__main__":
    main()
