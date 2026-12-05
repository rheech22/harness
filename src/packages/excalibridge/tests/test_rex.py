import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

os.environ.setdefault("EXCALIBRIDGE_HOME", tempfile.mkdtemp())

from excalibridge import cli, core, rex_pane  # noqa: E402
from excalibridge.adapters import BUILTIN, rex as rex_adapter  # noqa: E402
from excalibridge.server import _effective_notify, make_handler  # noqa: E402


def _completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class RexAdapterTests(unittest.TestCase):
    def test_builtin_registers_rex_and_preserves_existing(self):
        self.assertEqual(BUILTIN["rex"], "excalibridge.adapters.rex")
        for kind in ("inbox", "t3", "herdr", "command"):
            self.assertIn(kind, BUILTIN)

    def test_notify_sends_single_line_stdin_then_enter_with_server(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return _completed(0)

        ev = {"message": "line 1\nline 2\r\nline 3", "rex_block": "block:from-url", "rex_server": "unix:///tmp/rex.sock"}
        cfg = {"type": "rex", "block": "block:from-config", "server": "unix:///tmp/old.sock", "enter_delay_ms": 0}
        with mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run", side_effect=fake_run):
            res = rex_adapter.notify(ev, cfg)

        self.assertEqual(res, {"ok": True, "block": "block:from-url"})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], ["/bin/rex", "-S", "unix:///tmp/rex.sock", "send", "-b", "block:from-url"])
        self.assertEqual(calls[0][1]["input"], "line 1 line 2 line 3")
        self.assertEqual(calls[1][0], ["/bin/rex", "-S", "unix:///tmp/rex.sock", "send-key", "-b", "block:from-url", "enter"])

    def test_notify_serializes_concurrent_sends_to_same_block(self):
        events = []

        def fake_run(cmd, **kwargs):
            op = cmd[1]
            if op == "send":
                events.append(("send", kwargs["input"]))
            else:
                events.append(("enter",))
            return _completed(0)

        cfg = {"type": "rex", "block": "block:shared", "enter_delay_ms": 50}
        with mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run", side_effect=fake_run):
            t1 = threading.Thread(target=rex_adapter.notify, args=({"message": "first"}, cfg))
            t2 = threading.Thread(target=rex_adapter.notify, args=({"message": "second"}, cfg))
            t1.start()
            time.sleep(0.01)
            t2.start()
            t1.join()
            t2.join()

        self.assertEqual(len(events), 4)
        self.assertEqual(events[0][0], "send")
        self.assertEqual(events[1], ("enter",))
        self.assertEqual(events[2][0], "send")
        self.assertEqual(events[3], ("enter",))

    def test_notify_rejects_missing_or_unsafe_block_and_server(self):
        with mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run") as run_mock:
            for bad_cfg in [
                {"type": "rex"},
                {"type": "rex", "block": "-flag"},
                {"type": "rex", "block": "blk\nnewline"},
                {"type": "rex", "block": "block:ok", "server": "-bad"},
            ]:
                res = rex_adapter.notify({"message": "hi"}, bad_cfg)
                self.assertFalse(res["ok"])
                self.assertIn("error", res)
            run_mock.assert_not_called()

    def test_notify_stops_before_enter_when_send_fails(self):
        with mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run", return_value=_completed(1, stderr="block not found")) as run_mock:
            res = rex_adapter.notify({"message": "hi"}, {"type": "rex", "block": "block:dead", "enter_delay_ms": 0})
        self.assertFalse(res["ok"])
        self.assertEqual(res["step"], "send")
        self.assertEqual(res["code"], 1)
        self.assertIn("block not found", res["stderr"])
        self.assertEqual(run_mock.call_count, 1)

    def test_notify_reports_send_key_failure(self):
        with mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run", side_effect=[_completed(0), _completed(2, stderr="key err")]):
            res = rex_adapter.notify({"message": "hi"}, {"type": "rex", "block": "block:1", "enter_delay_ms": 0})
        self.assertFalse(res["ok"])
        self.assertEqual(res["step"], "send-key")
        self.assertEqual(res["code"], 2)

    def test_notify_handles_missing_rex_binary(self):
        with mock.patch.object(rex_adapter, "find_rex", return_value=None):
            res = rex_adapter.notify({"message": "hi"}, {"type": "rex", "block": "block:1"})
        self.assertFalse(res["ok"])
        self.assertIn("rex not found", res["error"])

    def test_detect_target_falls_back_to_whoami(self):
        whoami = json.dumps({"block_id": "block:whoami", "endpoint": "unix:///tmp/s.sock"})
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(rex_adapter, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_adapter.subprocess, "run", return_value=_completed(0, stdout=whoami)):
            self.assertEqual(rex_adapter.detect_target(), {"block": "block:whoami", "server": "unix:///tmp/s.sock"})


class ServerLiveReloadAndBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rel = "diagram.excalidraw"
        core.write_scene(self.root / self.rel, core.empty_scene())
        core.mark_seen(self.root, self.rel)

    def _start_server(self, cfg: core.ProjectConfig):
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cfg))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return f"http://127.0.0.1:{server.server_port}"

    def _post_send(self, base: str, payload: dict, rel: str | None = None) -> dict:
        req = Request(
            f"{base}/_excalibridge/send?file={rel or self.rel}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as r:
            return json.loads(r.read())

    def test_effective_notify_does_not_leak_default_server_into_bound_pane(self):
        existing = [
            {"type": "rex", "block": "block:old", "enter_delay_ms": 250, "server": "unix:///other-host"},
            {"type": "rex", "block": "block:older"},
            {"type": "command", "run": "true"},
        ]
        # Bound pane with no explicit server must NOT inherit `unix:///other-host`.
        self.assertEqual(
            _effective_notify(existing, "block:new", ""),
            [
                {"type": "rex", "block": "block:new", "enter_delay_ms": 250},
                {"type": "command", "run": "true"},
            ],
        )
        self.assertEqual(
            _effective_notify(existing, "block:new", "unix:///new"),
            [
                {"type": "rex", "block": "block:new", "enter_delay_ms": 250, "server": "unix:///new"},
                {"type": "command", "run": "true"},
            ],
        )
        self.assertEqual(_effective_notify([], "block:only"), [{"type": "rex", "block": "block:only"}])

    def test_server_reloads_notify_and_labels_without_restart_and_handles_deletion(self):
        cfg = core.ProjectConfig.load(self.root)
        cfg.save()
        base = self._start_server(cfg)

        # Add a question card with a custom Korean answer label saved AFTER server startup.
        updated = core.ProjectConfig.load(self.root)
        updated.notify = [{"type": "rex", "block": "block:disk"}]
        updated.labels["answer"] = "답변: "
        updated.save()

        q = core.add_question(self.root, self.rel, "proceed?", title="check", labels=updated.labels)
        core.mark_seen(self.root, self.rel)
        scene = core.read_scene(self.root / self.rel)
        ans = next(e for e in scene["elements"] if e["id"] == q["answerId"])
        ans["text"] = ans["originalText"] = "답변: yes"
        ans["version"] += 1
        core.write_scene(self.root / self.rel, scene)

        with urlopen(f"{base}/_excalibridge/hangul-ime.mjs") as r:
            self.assertIn("javascript", r.headers["Content-Type"])
            self.assertIn(b"attachHangulIME", r.read())

        with urlopen(f"{base}/_excalibridge/changes?file={self.rel}") as r:
            changes = json.loads(r.read())
        self.assertEqual(changes["count"], 1)
        self.assertEqual(changes["modified"][0]["role"], "answer")
        self.assertEqual(changes["modified"][0]["answer"], "yes")

        seen_calls = []

        def fake_rex_notify(event, adapter_cfg):
            seen_calls.append((event, adapter_cfg))
            return {"ok": True, "block": adapter_cfg["block"]}

        with mock.patch.object(rex_adapter, "notify", side_effect=fake_rex_notify):
            out = self._post_send(base, {"note": "hi", "changes": 1})
        self.assertTrue(out["ok"])
        self.assertEqual(len(seen_calls), 1)
        self.assertEqual(seen_calls[0][1]["block"], "block:disk")

        # Deleting the config file clears adapters rather than keeping startup config.
        cfg.path.unlink()
        seen_calls.clear()
        with mock.patch.object(rex_adapter, "notify", side_effect=fake_rex_notify):
            out = self._post_send(base, {"note": "after delete", "changes": 1})
        self.assertTrue(out["ok"])
        self.assertEqual(seen_calls, [])

    def test_server_accepts_only_issued_rex_token_and_ignores_raw_rex_block(self):
        cfg = core.ProjectConfig.load(self.root)
        cfg.save()
        base = self._start_server(cfg)

        seen_calls = []

        def fake_rex_notify(event, adapter_cfg):
            seen_calls.append((event, adapter_cfg))
            return {"ok": True, "block": adapter_cfg["block"]}

        # Raw rex_block / rex_server without a server-registered token must be ignored.
        with mock.patch.object(rex_adapter, "notify", side_effect=fake_rex_notify):
            out = self._post_send(base, {"note": "forged", "changes": 1, "rex_block": "block:evil", "rex_server": "unix:///evil"})
        self.assertTrue(out["ok"])
        self.assertEqual(seen_calls, [])

        # Issued token for self.rel authorizes only self.rel.
        token = core.register_rex_binding(self.root, self.rel, "block:B", "unix:///s")
        self.assertEqual(core.register_rex_binding(self.root, self.rel, "block:B", "unix:///s"), token)
        other_rel = "other.excalidraw"
        core.write_scene(self.root / other_rel, core.empty_scene())

        with mock.patch.object(rex_adapter, "notify", side_effect=fake_rex_notify):
            self._post_send(base, {"note": "wrong file", "changes": 1, "rex_token": token}, rel=other_rel)
        self.assertEqual(seen_calls, [])

        with mock.patch.object(rex_adapter, "notify", side_effect=fake_rex_notify):
            out = self._post_send(base, {"note": "from pane B", "changes": 2, "rex_token": token})
        self.assertTrue(out["ok"])
        self.assertEqual(len(seen_calls), 1)
        self.assertEqual(seen_calls[0][0]["rex_block"], "block:B")
        self.assertEqual(seen_calls[0][1], {"type": "rex", "block": "block:B", "server": "unix:///s"})


class RexPaneTests(unittest.TestCase):
    def test_pick_browser_and_exact_tab_matching(self):
        window = {
            "window_id": "window:1",
            "layers": [{"blocks": [{"block_id": "block:agent"}, {"block_id": "block:browser"}]}],
        }
        url_a = "http://127.0.0.1:8765/_excalibridge/viewer?file=a.excalidraw&rex_token=tokA"
        url_b_same_file = "http://127.0.0.1:8765/_excalibridge/viewer?file=a.excalidraw&rex_token=tokB"
        url_other_file = "http://127.0.0.1:8765/_excalibridge/viewer?file=b.excalidraw&rex_token=tokA"
        listing = {
            "browsers": [
                {"key": "dead", "pane": {"tab": "window:1", "pane": "block:closed"}, "tabs": []},
                {"key": "other", "pane": {"tab": "window:2", "pane": "block:browser"}, "tabs": []},
                {
                    "key": "live",
                    "pane": {"tab": "window:1", "pane": "block:browser"},
                    "tabs": [
                        {"id": 1, "url": "http://localhost:3000/"},
                        {"id": 2, "url": url_a},
                    ],
                },
            ]
        }
        browser = rex_pane.pick_browser(listing, window)
        self.assertIsNotNone(browser)
        self.assertEqual(browser["key"], "live")
        # Exact file + token matches tab 2.
        self.assertEqual(rex_pane.pick_matching_tab(browser, url_a), "2")
        # Different pane token or different file must NOT overwrite pane A's tab.
        self.assertIsNone(rex_pane.pick_matching_tab(browser, url_b_same_file))
        self.assertIsNone(rex_pane.pick_matching_tab(browser, url_other_file))

    def test_open_url_focuses_exact_matching_tab_without_reload(self):
        url = "http://127.0.0.1:8765/_excalibridge/viewer?file=a.excalidraw&rex_token=tok1"
        view = {"windows": [{"window_id": "window:1", "layers": [{"blocks": [{"block_id": "block:1"}, {"block_id": "block:b"}]}]}]}
        listing = {"browsers": [{"key": "k1", "pane": {"tab": "window:1", "pane": "block:b"}, "tabs": [{"id": 7, "url": url}]}]}
        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:1"}, clear=True), \
             mock.patch.object(rex_pane, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_pane.shutil, "which", return_value="/bin/terminal-browser"), \
             mock.patch.object(rex_pane, "_json", return_value=view), \
             mock.patch.object(rex_pane, "_listing", return_value=listing), \
             mock.patch.object(rex_pane, "_focus_tab") as focus_mock:
            res = rex_pane.open_url(url)
        self.assertEqual(res, {"mode": "reuse-tab", "pane": "block:b", "browser": "k1", "tab": "7"})
        focus_mock.assert_called_once_with("/bin/terminal-browser", "k1", "7")

    def test_open_url_opens_new_tab_for_different_pane_or_file(self):
        url_a = "http://127.0.0.1:8765/_excalibridge/viewer?file=a.excalidraw&rex_token=tokA"
        url_b = "http://127.0.0.1:8765/_excalibridge/viewer?file=a.excalidraw&rex_token=tokB"
        view = {"windows": [{"window_id": "window:1", "layers": [{"blocks": [{"block_id": "block:2"}, {"block_id": "block:b"}]}]}]}
        listing = {"browsers": [{"key": "k1", "pane": {"tab": "window:1", "pane": "block:b"}, "tabs": [{"id": 1, "url": url_a}]}]}
        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:2"}, clear=True), \
             mock.patch.object(rex_pane, "find_rex", return_value="/bin/rex"), \
             mock.patch.object(rex_pane.shutil, "which", return_value="/bin/terminal-browser"), \
             mock.patch.object(rex_pane, "_json", return_value=view), \
             mock.patch.object(rex_pane, "_listing", return_value=listing), \
             mock.patch.object(rex_pane, "_open_new_tab") as tab_mock:
            res = rex_pane.open_url(url_b)
        self.assertEqual(res, {"mode": "new-tab", "pane": "block:b", "browser": "k1"})
        tab_mock.assert_called_once_with("/bin/terminal-browser", "k1", url_b)

    def test_open_split_raises_on_registration_timeout_and_subprocess_timeout(self):
        with mock.patch.object(rex_pane, "_json", return_value={"block_id": "block:new"}), \
             mock.patch.object(rex_pane, "_listing", return_value={"browsers": []}):
            with self.assertRaises(rex_pane.RexPaneError):
                rex_pane._open_split_pane("/bin/rex", "/bin/tb", "block:1", "http://127.0.0.1/v", wait=0.0)

        with mock.patch.object(rex_pane.subprocess, "run", side_effect=subprocess.TimeoutExpired(["rex"], 1)):
            with self.assertRaises(rex_pane.RexPaneError):
                rex_pane._run("rex", "split")


class CliRexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_notify_add_rex_detects_env_and_replaces_existing_rex(self):
        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:first", "REX_SERVER": "unix:///s"}, clear=False):
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli.main(["--root", str(self.root), "notify", "add", "rex"])
            self.assertIn("added rex (block:first)", buf.getvalue())

        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:second", "REX_SERVER": "unix:///s"}, clear=False):
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli.main(["--root", str(self.root), "notify", "add", "rex", "--enter-delay-ms", "200"])
            self.assertIn("updated rex (block:second)", buf.getvalue())

        cfg = core.ProjectConfig.load(self.root)
        self.assertEqual(cfg.notify, [{"type": "rex", "block": "block:second", "server": "unix:///s", "enter_delay_ms": 200}])

    def test_notify_add_rex_requires_block_outside_rex(self):
        with mock.patch.object(rex_adapter, "detect_target", return_value={}):
            with self.assertRaises(SystemExit):
                cli.main(["--root", str(self.root), "notify", "add", "rex"])

    def test_open_in_rex_issues_token_and_uses_terminal_browser(self):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:abc", "REX_SERVER": "unix:///s"}, clear=False), \
             mock.patch.object(cli, "_ensure_daemon", return_value=False), \
             mock.patch.object(rex_pane, "can_open_in_rex", return_value=True), \
             mock.patch.object(rex_pane, "open_url") as open_pane_mock, \
             mock.patch.object(cli.webbrowser, "open") as web_mock, \
             redirect_stdout(buf):
            cli.main(["--root", str(self.root), "open", "a.excalidraw"])
        printed = buf.getvalue().strip()
        qs = parse_qs(urlparse(printed).query)
        self.assertEqual(qs["file"], ["a.excalidraw"])
        self.assertNotIn("rex_block", qs)
        token = qs["rex_token"][0]
        self.assertEqual(core.resolve_rex_binding(self.root, token, "a.excalidraw"), {"block": "block:abc", "server": "unix:///s"})
        open_pane_mock.assert_called_once_with(printed, new_pane=False)
        web_mock.assert_not_called()

    def test_open_falls_back_to_system_browser_when_rex_pane_fails(self):
        buf = io.StringIO()
        err_buf = io.StringIO()
        with mock.patch.dict(os.environ, {"REX_BLOCK": "block:abc"}, clear=False), \
             mock.patch.object(cli, "_ensure_daemon", return_value=False), \
             mock.patch.object(rex_pane, "can_open_in_rex", return_value=True), \
             mock.patch.object(rex_pane, "open_url", side_effect=rex_pane.RexPaneError("timeout")), \
             mock.patch.object(cli.webbrowser, "open") as web_mock, \
             redirect_stdout(buf), redirect_stderr(err_buf):
            cli.main(["--root", str(self.root), "open", "a.excalidraw"])
        printed = buf.getvalue().strip()
        web_mock.assert_called_once_with(printed)
        self.assertIn("falling back to system browser", err_buf.getvalue())

    def test_ensure_daemon_restarts_outdated_daemon_version(self):
        cfg = core.ProjectConfig.load(self.root)
        with mock.patch.object(cli, "_server_alive", side_effect=[{"ok": True, "version": "0.7.1", "root": str(cfg.root)}, None]), \
             mock.patch.object(cli, "_stop_daemon", return_value=12345) as stop_mock, \
             mock.patch.object(cli, "_start_daemon") as start_mock:
            started = cli._ensure_daemon(cfg)
        self.assertTrue(started)
        stop_mock.assert_called_once_with(cfg)
        start_mock.assert_called_once_with(cfg)


if __name__ == "__main__":
    unittest.main()
