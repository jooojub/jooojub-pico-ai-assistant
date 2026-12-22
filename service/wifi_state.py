"""
What the Pico tells us about its WiFi: turns "NET ..." lines into a small state
the app can show, and collects "SCAN ..." lines into a network list.
"""

import threading
from typing import Optional

_CONNECTING = {"join", "joining", "resolve", "resolving", "connect", "connecting", "auth", "backoff"}

# "NET <message>" -> error code for the app. An error stays until the Pico is
# online or gets new settings, because the Pico keeps retrying in between.
_ERRORS = {
    "join failed (-3)": "bad_password",
    "join failed (-2)": "not_found",
    "dns error": "server_dns",
    "dns failed": "server_dns",
    "connect timeout": "server_unreachable",
    "auth rejected": "server_auth",
    "auth timeout": "server_auth",
    "radio init failed": "radio_failed",
    "config invalid": "bad_config",
}
_LOST = {"connection lost", "server silent", "wifi link lost"}


class ScanError(Exception):
    pass


class ScanBusy(ScanError):
    pass


class WifiState:
    def __init__(self) -> None:
        self.state: Optional[str] = None      # None (unknown) | off | connecting | online
        self.error: Optional[str] = None
        self._scan_lock = threading.Lock()
        self._scan_done = threading.Event()
        self._scan_ok = False
        self._found: Optional[dict] = None    # ssid -> entry while a scan is running

    def expect_connect(self) -> None:
        """New settings are about to be sent: forget the previous outcome."""
        self.state, self.error = "connecting", None

    def on_net(self, msg: str) -> None:
        word = msg.split(" ", 1)[0]
        if word == "online":
            self.state, self.error = "online", None
        elif msg in ("off", "not configured", "config cleared"):
            self.state, self.error = "off", None
        elif msg in _CONNECTING:
            self.state = "connecting"
        elif msg in _ERRORS:
            self.error = _ERRORS[msg]
        elif msg.startswith("join failed"):
            self.error = "join_failed"
        elif msg in _LOST and self.error is None:   # keep a more specific reason
            self.error = "connection_lost"

    # -- scan ----------------------------------------------------------
    def on_scan(self, rest: str) -> None:
        found = self._found
        if found is None:
            return                                  # late or duplicate answer
        parts = rest.split(" ", 2)
        if parts[0] in ("END", "FAIL"):
            self._scan_ok = parts[0] == "END"
            self._scan_done.set()
            return
        try:
            rssi, secured, ssid = int(parts[0]), parts[1] == "1", parts[2]
        except (ValueError, IndexError):
            return
        if ssid not in found or rssi > found[ssid]["rssi"]:
            found[ssid] = {"ssid": ssid, "rssi": rssi, "secured": secured}

    def scan(self, send, timeout: float = 20.0) -> list:
        """Run one scan; `send()` asks the Pico. Strongest network first."""
        if not self._scan_lock.acquire(blocking=False):
            raise ScanBusy("A scan is already running")
        try:
            self._scan_done.clear()
            self._scan_ok = False
            self._found = {}
            if not send():
                raise ScanError("Pico is not connected")
            if not self._scan_done.wait(timeout):
                raise ScanError("Pico did not answer the scan (firmware without WIFI SCAN?)")
            if not self._scan_ok:
                raise ScanError("The Pico could not scan")
            return sorted(self._found.values(), key=lambda n: -n["rssi"])
        finally:
            self._found = None
            self._scan_lock.release()
