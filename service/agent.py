"""
Monitoring agent — periodically collects server metrics and pushes them to
the Pico over the serial bridge. It also (re)connects to the Pico, so the
device can be unplugged and plugged back in at any time.
"""

import threading
import time
from typing import Callable, Optional

from alerts import Alert, AlertEngine
from collector import Collector, Stats
from screen import ScreenGrabber
from wifi_state import WifiState


class Agent:
    def __init__(
        self,
        bridge,
        collector: Collector,
        interval: float = 2.0,
        default_mode: Optional[str] = None,
        default_theme: Optional[str] = None,
        reconnect_interval: float = 3.0,
        alerts: Optional[AlertEngine] = None,
        watchers: Optional[list] = None,
        watch_interval: float = 15.0,
        rotate_seconds: float = 0.0,
        log: Callable[[str], None] = print,
    ):
        self._bridge = bridge
        self._collector = collector
        self._interval = interval
        self._default_mode = default_mode        # "eyes" | "monitor" | None
        self._default_theme = default_theme      # "minimal" | "gauge" | None
        self._eyes_style: Optional[str] = None   # "original" | "round" | "oval" | "cat" | "buddy" | None
        self._alert_action = "monitor"           # "monitor" | "face"
        self._worried = False                    # worried face currently shown on the Pico
        self._reconnect_interval = reconnect_interval
        self._log = log
        self._alerts = alerts
        self._watchers = watchers or []
        self._watch_interval = watch_interval
        self._rotate = rotate_seconds
        self._problems: list = []
        self._last_watch = 0.0
        self._last_rotate = time.monotonic()
        self._page = 0
        self._active: list = []
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._latest: Optional[Stats] = None
        self._was_connected = False
        self.wifi = WifiState()
        self.screen = ScreenGrabber()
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

    def apply_settings(self, st, docker_socket: str = "/var/run/docker.sock") -> None:
        """Apply runtime settings (store.Settings) without a restart."""
        import watchers as watchers_mod
        if self._alerts:
            t = self._alerts.thresholds
            t.cpu, t.mem, t.disk, t.temp = st.alert_cpu, st.alert_mem, st.alert_disk, st.alert_temp
            self._alerts.sustain = max(1, st.alert_sustain)
        self._rotate = st.rotate_seconds
        mode_changed = (st.default_mode or None) != self._default_mode
        theme_changed = (st.default_theme or None) != self._default_theme
        self._default_mode = st.default_mode or None
        self._default_theme = st.default_theme or None
        style_changed = (st.eyes_style or None) != self._eyes_style
        self._eyes_style = st.eyes_style or None
        old_action, self._alert_action = self._alert_action, st.alert_action
        self._watchers = watchers_mod.build(st.watch_docker, st.watch_systemd, docker_socket)
        self._problems = []
        self._last_watch = 0.0
        if self._bridge.is_connected and style_changed and self._eyes_style:
            self._bridge.cmd_face(self._eyes_style)
        if self._active and old_action != self._alert_action and self._bridge.is_connected:
            self._clear_view(old_action)
            self._show_alert(self._active[0])
        if self._bridge.is_connected and not self._active:
            if theme_changed and self._default_theme:
                self._bridge.cmd_theme(self._default_theme)
            if mode_changed and self._default_mode:
                self._bridge.cmd_mode(self._default_mode)

    def alert_state(self) -> dict:
        eng = self._alerts
        return {
            "active": [{"key": a.key, "message": a.message} for a in self._active],
            "thresholds": eng.thresholds.as_dict() if eng else None,
            "watchers": {w.name: w.status for w in self._watchers},
            "rotate_seconds": self._rotate,
        }

    def handle_pico_message(self, line: str) -> None:
        """Bridge callback. READY means the Pico (re)booted: resync it."""
        if line.startswith("SCAN "):              # not logged: names of the neighbours' networks
            self.wifi.on_scan(line[5:])
            return
        if line.startswith("SHOT "):
            self.screen.on_line(line[5:])
            return
        self._log(f"[pico] {line}")
        if line.startswith("NET "):
            self.pico_net = line[4:]
            self.wifi.on_net(line[4:])
        if line == "READY":
            self._sync_pico()

    # -- internals -----------------------------------------------------
    def _sync_pico(self) -> None:
        self._worried = False                     # a rebooted Pico starts calm
        if self._eyes_style:
            self._bridge.cmd_face(self._eyes_style)
        if self._default_theme:
            self._bridge.cmd_theme(self._default_theme)
        if self._default_mode:
            self._bridge.cmd_mode(self._default_mode)
        if self._active:
            self._show_alert(self._active[0])
        stats = self.latest
        if stats is not None:
            self._push(stats)
        self._bridge.cmd_wifi_status()            # answered with a "NET ..." line on USB

    def _show_alert(self, alert: Alert) -> None:
        """Show the alert: worried face, or the monitor page that explains it."""
        if self._alert_action == "face":
            if not self._worried:
                self._worried = self._bridge.cmd_worry(True)
            return
        self._bridge.cmd_mode("monitor")
        self._bridge.cmd_page(alert.page)
        self._page = alert.page
        self._last_rotate = time.monotonic()

    def _clear_view(self, action: str) -> None:
        """Undo what _show_alert did, once nothing is wrong any more."""
        if action == "face":
            if self._worried:
                self._bridge.cmd_worry(False)
                self._worried = False
        elif self._default_mode:
            self._bridge.cmd_mode(self._default_mode)

    def _evaluate(self, stats: Stats) -> None:
        if self._watchers and time.monotonic() - self._last_watch >= self._watch_interval:
            self._last_watch = time.monotonic()
            problems = []
            for w in self._watchers:
                try:
                    problems += w.check()
                except Exception as e:  # a watcher must never kill the agent
                    self._log(f"[agent] watcher {w.name} failed: {e}")
            self._problems = problems
        if not self._alerts:
            return
        active = self._alerts.update(stats, self._problems)
        old = {a.key for a in self._active}
        new = [a for a in active if a.key not in old]
        cleared = old - {a.key for a in active}
        self._active = active
        for a in new:
            self._log(f"[alert] {a.message}")
        for k in cleared:
            self._log(f"[alert] cleared: {k}")
        if new and self._bridge.is_connected:
            self._show_alert(new[0])
        elif cleared and not active and self._bridge.is_connected:
            self._clear_view(self._alert_action)

    def _rotate_page(self) -> None:
        if (self._rotate > 0 and not self._active and self._default_mode != "eyes"
                and self._bridge.is_connected
                and time.monotonic() - self._last_rotate >= self._rotate):
            self._last_rotate = time.monotonic()
            self._page = (self._page + 1) % 3
            self._bridge.cmd_page(self._page)

    def _push(self, s: Stats) -> bool:
        return self._bridge.cmd_stats(s.cpu, s.mem, s.disk, s.temp, s.fan, s.uptime)

    def _run(self) -> None:
        last_attempt = 0.0
        while not self._stop.is_set():
            connected = self._bridge.is_connected
            relinked = False
            if self._was_connected and not connected:
                self._log("[agent] Pico disconnected")
                self._was_connected = False
            # (re)try the USB link while it is down, even if WiFi is carrying us
            if not getattr(self._bridge, "fully_connected", connected):
                now = time.monotonic()
                if now - last_attempt >= self._reconnect_interval:
                    last_attempt = now
                    self._bridge.connect()
                    # USB came (back) up: the Pico has usually rebooted, even when a
                    # stale WiFi connection makes it look connected all along.
                    relinked = getattr(self._bridge, "fully_connected", False)
            connected = self._bridge.is_connected
            if connected and (relinked or not self._was_connected):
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
                self._evaluate(stats)
                self._rotate_page()
                if self._bridge.is_connected:
                    self._push(stats)

            self._stop.wait(self._interval)
