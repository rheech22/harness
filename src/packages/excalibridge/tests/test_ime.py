import json
import os
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.request import urlopen

os.environ.setdefault("EXCALIBRIDGE_HOME", tempfile.mkdtemp())

from excalibridge import core, ime  # noqa: E402
from excalibridge.server import make_handler  # noqa: E402


class InputSourceParsingTests(unittest.TestCase):
    def test_extract_source_id_skips_non_keyboard_methods(self):
        korean = [
            {"InputSourceKind": "Non Keyboard Input Method", "Bundle ID": "com.apple.PressAndHold"},
            {"InputSourceKind": "Input Mode", "Bundle ID": "org.youknowone.inputmethod.Gureum",
             "Input Mode": "org.youknowone.inputmethod.Gureum.han2"},
        ]
        english = [
            {"InputSourceKind": "Non Keyboard Input Method", "Bundle ID": "com.apple.PressAndHold"},
            {"InputSourceKind": "Keyboard Layout", "KeyboardLayout Name": "ABC", "KeyboardLayout ID": 252},
        ]
        self.assertEqual(ime.extract_source_id(korean), "org.youknowone.inputmethod.Gureum.han2")
        self.assertEqual(ime.extract_source_id(english), "ABC")
        self.assertEqual(ime.extract_source_id([]), "")

    def test_is_korean_input_source(self):
        for sid in ("org.youknowone.inputmethod.Gureum.han2", "com.apple.inputmethod.Korean.2SetKorean",
                    "com.apple.inputmethod.Korean.390Sebulshik"):
            self.assertTrue(ime.is_korean_input_source(sid), sid)
        for sid in ("ABC", "com.apple.keylayout.US", "com.apple.inputmethod.Kotoeri.RomajiTyping.Japanese", ""):
            self.assertFalse(ime.is_korean_input_source(sid), sid)


class ImeEndpointTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        handler = make_handler(core.ProjectConfig(root))
        self.stream_finished = threading.Event()
        finished = self.stream_finished

        class ObservedHandler(handler):
            def finish(self):
                super().finish()
                finished.set()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ObservedHandler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join()))
        self.url = f"http://127.0.0.1:{self.server.server_port}/_excalibridge/ime"

    def test_once_returns_watcher_snapshot(self):
        state = {"supported": True, "korean": True, "source": "org.youknowone.inputmethod.Gureum.han2"}
        fake = mock.Mock()
        fake.snapshot.return_value = (3, state)
        with mock.patch.object(ime, "watcher", return_value=fake):
            with urlopen(self.url + "?once=1", timeout=5) as r:
                self.assertEqual(json.loads(r.read()), state)

    def test_disables_event_source_reconnect_when_unsupported(self):
        fake = mock.Mock()
        fake.snapshot.return_value = (0, {"supported": False, "korean": False, "source": ""})
        with mock.patch.object(ime, "watcher", return_value=fake):
            with urlopen(self.url, timeout=5) as r:
                self.assertEqual(r.status, 204)
                self.assertEqual(r.read(), b"")
        fake.wait_change.assert_not_called()

    def test_stream_delivers_source_changes_and_stops_after_disconnect(self):
        english = {"supported": True, "korean": False, "source": "ABC"}
        korean = {"supported": True, "korean": True, "source": "Gureum.han2"}
        fake = mock.Mock()
        fake.snapshot.return_value = (0, english)

        def wait_change(version, timeout):
            if version == 0:
                return 1, korean
            time.sleep(timeout)
            return 1, korean

        fake.wait_change.side_effect = wait_change
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(connection.close)
        with mock.patch.object(ime, "watcher", return_value=fake):
            connection.request("GET", "/_excalibridge/ime")
            with connection.getresponse() as response:
                self.assertEqual(response.headers.get_content_type(), "text/event-stream")
                for state in (english, korean):
                    self.assertEqual(response.readline(), f"data: {json.dumps(state)}\n".encode())
                    self.assertEqual(response.readline(), b"\n")
            connection.close()
            self.assertTrue(self.stream_finished.wait(3), "SSE handler kept running after client disconnected")


if __name__ == "__main__":
    unittest.main()
