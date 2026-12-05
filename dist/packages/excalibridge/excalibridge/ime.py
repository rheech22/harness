"""macOS input source watcher so terminal-browser can auto-sync Korean IME mode.

Inside terminal-browser, macOS intercepts the user's Hangul/English toggle key at the OS level
and forwards plain ASCII keys to Chromium. Reading `com.apple.HIToolbox` / `AppleSelectedInputSources`
via CoreFoundation (`cfprefsd`) stays live in a background daemon without Carbon's main-thread TIS
cache.
"""

from __future__ import annotations

import ctypes
import plistlib
import sys
import threading
import time
from typing import Any

_UTF8 = 0x08000100
_PLIST_BINARY = 200
_POLL_INTERVAL = 0.15


def extract_source_id(items: list[dict[str, Any]]) -> str:
    """Pick the active keyboard/input-mode identifier from HIToolbox AppleSelectedInputSources."""
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("InputSourceKind") == "Non Keyboard Input Method":
            continue
        for field in ("Input Mode", "KeyboardLayout Name", "Bundle ID"):
            val = item.get(field)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def is_korean_input_source(source_id: str) -> bool:
    low = (source_id or "").lower()
    return any(tok in low for tok in ("korean", "hangul", ".han", "sebul"))


def _load_cf():
    if sys.platform != "darwin":
        return None
    try:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    except OSError:
        return None

    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFPreferencesAppSynchronize.argtypes = [ctypes.c_void_p]
    cf.CFPreferencesAppSynchronize.restype = ctypes.c_bool
    cf.CFPreferencesCopyAppValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFPreferencesCopyAppValue.restype = ctypes.c_void_p
    cf.CFPropertyListCreateData.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_ulong, ctypes.c_void_p,
    ]
    cf.CFPropertyListCreateData.restype = ctypes.c_void_p
    cf.CFDataGetLength.argtypes = [ctypes.c_void_p]
    cf.CFDataGetLength.restype = ctypes.c_long
    cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
    cf.CFDataGetBytePtr.restype = ctypes.c_void_p
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    app_str = cf.CFStringCreateWithCString(None, b"com.apple.HIToolbox", _UTF8)
    key_str = cf.CFStringCreateWithCString(None, b"AppleSelectedInputSources", _UTF8)
    if not app_str or not key_str:
        if app_str:
            cf.CFRelease(app_str)
        if key_str:
            cf.CFRelease(key_str)
        return None
    return cf, app_str, key_str


def _read_source_id(cf, app_str, key_str) -> str:
    cf.CFPreferencesAppSynchronize(app_str)
    val = cf.CFPreferencesCopyAppValue(key_str, app_str)
    if not val:
        return ""
    data = None
    try:
        data = cf.CFPropertyListCreateData(None, val, _PLIST_BINARY, 0, None)
        if not data:
            return ""
        n = cf.CFDataGetLength(data)
        ptr = cf.CFDataGetBytePtr(data)
        if not ptr or n <= 0:
            return ""
        parsed = plistlib.loads(ctypes.string_at(ptr, n))
        return extract_source_id(parsed) if isinstance(parsed, list) else ""
    except Exception:
        return ""
    finally:
        if data:
            cf.CFRelease(data)
        cf.CFRelease(val)


class InputSourceWatcher:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._version = 0
        self._source = ""
        self._supported = False
        self._started = False

    def start(self) -> None:
        with self._cond:
            if self._started:
                return
            loaded = _load_cf()
            if loaded:
                self._source = _read_source_id(*loaded)
                self._supported = True
                threading.Thread(
                    target=self._poll, args=loaded, name="excalibridge-ime", daemon=True,
                ).start()
            self._started = True

    def _poll(self, cf, app_str, key_str) -> None:
        while True:
            # Distributed notifications are serviced by the main run loop, not this thread.
            time.sleep(_POLL_INTERVAL)
            source = _read_source_id(cf, app_str, key_str)
            with self._cond:
                if source != self._source:
                    self._source = source
                    self._version += 1
                    self._cond.notify_all()

    def snapshot(self) -> tuple[int, dict]:
        self.start()
        with self._cond:
            return self._version, {
                "supported": self._supported,
                "korean": is_korean_input_source(self._source),
                "source": self._source,
            }

    def wait_change(self, since_version: int, timeout: float = 20.0) -> tuple[int, dict]:
        self.start()
        with self._cond:
            if self._version == since_version:
                self._cond.wait(timeout=timeout)
            return self._version, {
                "supported": self._supported,
                "korean": is_korean_input_source(self._source),
                "source": self._source,
            }


_WATCHER = InputSourceWatcher()


def watcher() -> InputSourceWatcher:
    return _WATCHER
