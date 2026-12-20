"""
Monitoring agent — periodically collects server metrics and pushes them to
the Pico over the serial bridge. It also (re)connects to the Pico, so the
device can be unplugged and plugged back in at any time.
"""

import threading
import time
from typing import Callable, Optional

from collector import Collector, Stats


class Agent:
    def __init__(
        self,
        bridge,
        collector: Collector,
        interval: float = 2.0,
        default_mode: Optional[str] = None,
        default_theme: Optional[str] = None,
        reconnect_interval: float = 3.0,
        log: Callable[[str], None] = print,
    ):
        self._bridge = bridge
        self._collector = collector
        self._interval = interval
        self._default_mode = default_mode        # "eyes" | "monitor" | None
        self._default_theme = default_theme      # "minimal" | "gauge" | None
        self._reconnect_interval = reconnect_interval
        self._log = log
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._latest: Optional[Stats] = None
        self._was_connected = False
        self.pico_net: Optional[str] = None      # last "NET ..." status line from the Pico

    # -- lifecycle -----------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="agent", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    # -- public --------------------------------------------------------
    @property
    def latest(self) -> Optional[Stats]:
        with self._lock:
            return self._latest

    def handle_pico_message(self, line: str) -> None:
        """Bridge callback. READY means the Pico (re)booted: resync it."""
        self._log(f"[pico] {line}")
        if line.startswith("NET "):
            self.pico_net = line[4:]
        if line == "READY":
            self._sync_pico()

    # -- internals -----------------------------------------------------
    def _sync_pico(self) -> None:
        if self._default_theme:
            self._bridge.cmd_theme(self._default_theme)
        if self._default_mode:
            self._bridge.cmd_mode(self._default_mode)
        stats = self.latest
        if stats is not None:
            self._push(stats)

    def _push(self, s: Stats) -> bool:
        return self._bridge.cmd_stats(s.cpu, s.mem, s.disk, s.temp, s.fan, s.uptime)

    def _run(self) -> None:
        last_attempt = 0.0
        while not self._stop.is_set():
            connected = self._bridge.is_connected
            if self._was_connected and not connected:
                self._log("[agent] Pico disconnected")
                self._was_connected = False
            # (re)try the USB link while it is down, even if WiFi is carrying us
            if not getattr(self._bridge, "fully_connected", connected):
                now = time.monotonic()
                if now - last_attempt >= self._reconnect_interval:
                    last_attempt = now
                    self._bridge.connect()
            connected = self._bridge.is_connected
            if connected and not self._was_connected:
                self._was_connected = True
                self._log("[agent] Pico connected")
                self._sync_pico()

            try:
                stats = self._collector.collect()
            except Exception as e:  # keep the agent alive on sensor quirks
                self._log(f"[agent] collect failed: {e}")
            else:
                with self._lock:
                    self._latest = stats
                if self._bridge.is_connected:
                    self._push(stats)

            self._stop.wait(self._interval)
