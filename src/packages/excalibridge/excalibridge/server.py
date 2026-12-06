"""Local HTTP server: serves the project root and the viewer, and exposes the bridge endpoints.

GET  /_excalibridge/viewer?file=<rel>   the Excalidraw viewer for one file
GET  /_excalibridge/mtime?file=<rel>    file mtime, used by the viewer to reload external changes
GET  /_excalibridge/changes?file=<rel>  diff against the agent's last-seen copy
POST /_excalibridge/save?file=<rel>     body: scene JSON
POST /_excalibridge/send?file=<rel>     body: {scene, note, changes}; saves, then notifies adapters
POST /_excalibridge/seen?file=<rel>     copy the file into the seen store
"""

from __future__ import annotations

import json
import os
import select
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from excalibridge import __version__, core, ime
from excalibridge.adapters import dispatch

VIEWER = Path(__file__).parent / "viewer" / "index.html"
PREFIX = "/_excalibridge/"


def _effective_notify(notify_configs: list[dict], rex_block: str = "", rex_server: str = "") -> list[dict]:
    if not rex_block:
        return list(notify_configs)
    out: list[dict] = []
    bound_added = False
    for entry in notify_configs:
        if entry.get("type") == "rex":
            if bound_added:
                continue
            merged = {k: v for k, v in entry.items() if k not in ("block", "server")}
            merged["type"] = "rex"
            merged["block"] = rex_block
            if rex_server:
                merged["server"] = rex_server
            out.append(merged)
            bound_added = True
        else:
            out.append(entry)
    if not bound_added:
        entry = {"type": "rex", "block": rex_block}
        if rex_server:
            entry["server"] = rex_server
        out.append(entry)
    return out


def make_handler(cfg: core.ProjectConfig):
    root = cfg.root
    saw_config_file = [cfg.path.exists()]

    def live_config() -> core.ProjectConfig:
        if cfg.path.exists():
            saw_config_file[0] = True
            try:
                return core.ProjectConfig.load(root)
            except (OSError, json.JSONDecodeError, ValueError) as e:
                print(f"excalibridge: failed to reload config {cfg.path}: {e}", file=sys.stderr, flush=True)
                return cfg
        return core.ProjectConfig(root=root.resolve()) if saw_config_file[0] else cfg

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(root), **k)

        def send_head(self):
            # SimpleHTTPRequestHandler follows symlinks; project content must stay in root.
            target = Path(self.translate_path(self.path)).resolve()
            if not target.is_relative_to(root.resolve()):
                self.send_error(403, "outside the project root")
                return None
            return super().send_head()

        # -- helpers
        def _json(self, obj, code=200):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _rel(self, u):
            try:
                return core.rel_path(root, parse_qs(u.query).get("file", [""])[0])
            except ValueError as e:
                self._json({"ok": False, "error": str(e)}, 403)
                return None

        def _body(self):
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *a):  # quiet
            pass

        # -- routes
        def do_GET(self):
            u = urlparse(self.path)
            if not u.path.startswith(PREFIX):
                return super().do_GET()
            op = u.path[len(PREFIX):]
            if op in ("embeddable.mjs", "hangul-ime.mjs"):
                data = (VIEWER.parent / op).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if op == "viewer":
                theme = live_config().viewer_theme
                html = VIEWER.read_bytes().replace(
                    b'data-viewer-theme="default"', f'data-viewer-theme="{theme}"'.encode(), 1,
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                return self.wfile.write(html)
            if op == "health":
                return self._json({"ok": True, "version": __version__, "root": str(root)})
            if op == "ime":
                w = ime.watcher()
                ver, state = w.snapshot()
                if parse_qs(u.query).get("once", [""])[0] == "1":
                    return self._json(state)
                if not state["supported"]:
                    # EventSource stops reconnecting after a 204.
                    self.send_response(204)
                    return self.end_headers()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Connection", "close")
                self.end_headers()
                # No Content-Length: the stream ends when this handler closes the connection.
                self.close_connection = True
                try:
                    self.connection.settimeout(5.0)
                    frame = f"data: {json.dumps(state)}\n\n".encode()
                    # A streaming client sends no further data. Readability signals EOF or a new request.
                    while not select.select([self.connection], [], [], 0)[0]:
                        if frame:
                            self.wfile.write(frame)
                            self.wfile.flush()
                            heartbeat_at = time.monotonic() + 20.0
                        next_ver, next_state = w.wait_change(ver, timeout=1.0)
                        if next_ver != ver:
                            ver = next_ver
                            frame = f"data: {json.dumps(next_state)}\n\n".encode()
                        elif time.monotonic() >= heartbeat_at:
                            frame = b": keepalive\n\n"
                        else:
                            frame = None
                except OSError:
                    return
            rel = self._rel(u)
            if rel is None:
                return
            if not (root / rel).exists():
                return self._json({"ok": False, "error": "not found"}, 404)
            if op == "mtime":
                return self._json({"mtime": os.stat(root / rel).st_mtime})
            if op == "changes":
                return self._json(core.changes_since_seen(root, rel, live_config().labels))
            return self._json({"ok": False, "error": "unknown op"}, 404)

        def do_POST(self):
            u = urlparse(self.path)
            if not u.path.startswith(PREFIX):
                return self._json({"ok": False, "error": "not found"}, 404)
            op = u.path[len(PREFIX):]
            rel = self._rel(u)
            if rel is None:
                return
            if op == "seen":
                core.mark_seen(root, rel)
                return self._json({"ok": True, "seen": rel})
            body = self._body()
            if op == "save":
                core.write_scene(root / rel, body)
                return self._json({"ok": True, "file": rel, "elements": len(body.get("elements", []))})
            if op == "send":
                if body.get("scene"):
                    core.write_scene(root / rel, body["scene"])
                event = core.make_event(root, rel, body.get("note", ""), int(body.get("changes", 0)))
                rex_token = body.get("rex_token") if isinstance(body.get("rex_token"), str) else ""
                binding = core.resolve_rex_binding(root, rex_token.strip(), rel)
                rex_block = binding["block"] if binding else ""
                rex_server = binding.get("server", "") if binding else ""
                if rex_block:
                    event["rex_block"] = rex_block
                    if rex_server:
                        event["rex_server"] = rex_server
                live_cfg = live_config()
                results = dispatch(event, _effective_notify(live_cfg.notify, rex_block, rex_server))
                return self._json({"ok": True, "file": rel, "results": results})
            return self._json({"ok": False, "error": "unknown op"}, 404)

    return Handler


def serve(cfg: core.ProjectConfig, host: str = "127.0.0.1") -> None:
    httpd = ThreadingHTTPServer((host, cfg.port), make_handler(cfg))
    httpd.daemon_threads = True
    print(f"excalibridge {__version__} serving {cfg.root} on http://{host}:{cfg.port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
