"""Tests for the host service. Run from service/:  python -m unittest discover -s tests -v

A pseudo-terminal pair stands in for the Pico's USB serial port, so the real
SerialBridge / Agent code paths (open, write, read, reconnect) are exercised.
"""

import os
import select
import socket
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import Agent                      # noqa: E402
from alerts import Alert, AlertEngine, Thresholds  # noqa: E402
import watchers                               # noqa: E402
from collector import Collector, Stats, NA   # noqa: E402
from net_bridge import LinkGroup, NetBridge  # noqa: E402
from serial_bridge import SerialBridge       # noqa: E402


class FakePico:
    """The 'device' end of a pty; the bridge opens the other end."""

    def __init__(self):
        self.master, slave = os.openpty()
        self.path = os.ttyname(slave)
        self._slave = slave          # keep open so the pty survives bridge reopen
        self._buf = b""

    def read_line(self, timeout=2.0) -> str:
        deadline = time.monotonic() + timeout
        while b"\n" not in self._buf:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.master], [], [], left)[0]:
                raise TimeoutError(f"no line received, buffer={self._buf!r}")
            self._buf += os.read(self.master, 1024)
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode().strip()

    def read_until(self, prefix: str, timeout=2.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            line = self.read_line(max(0.05, deadline - time.monotonic()))
            if line.startswith(prefix):
                return line

    def write(self, text: str):
        os.write(self.master, text.encode())

    def close(self):
        for fd in (self.master, self._slave):
            try:
                os.close(fd)
            except OSError:
                pass


class FixedCollector:
    def __init__(self, stats):
        self.stats = stats

    def collect(self):
        return self.stats


class CollectorTest(unittest.TestCase):
    def test_values_in_range(self):
        s = Collector().collect()
        for name in ("cpu", "mem", "disk"):
            self.assertTrue(0 <= getattr(s, name) <= 100, name)
        self.assertTrue(s.temp == NA or 0 <= s.temp < 150)
        self.assertTrue(s.fan == NA or s.fan > 0)
        self.assertGreater(s.uptime, 0)

    def test_as_dict_uses_null_for_unavailable(self):
        d = Stats(1, 2, 3, NA, NA, 4).as_dict()
        self.assertIsNone(d["temp"])
        self.assertIsNone(d["fan"])
        self.assertEqual(d["cpu"], 1)


class BridgeAgentTest(unittest.TestCase):
    def setUp(self):
        self.pico = FakePico()
        self.bridge = SerialBridge(port=self.pico.path)

    def tearDown(self):
        self.bridge.disconnect()
        self.pico.close()

    def test_commands_are_single_lines(self):
        self.assertTrue(self.bridge.connect())
        self.bridge.cmd_talk("hello\nworld")
        self.assertEqual(self.pico.read_line(), "TALK hello world")
        self.bridge.cmd_mode("monitor")
        self.assertEqual(self.pico.read_line(), "MODE MONITOR")
        self.bridge.cmd_page(2)
        self.assertEqual(self.pico.read_line(), "PAGE 2")
        self.bridge.cmd_theme("gauge")
        self.assertEqual(self.pico.read_line(), "THEME GAUGE")

    def test_agent_pushes_stats_and_default_mode(self):
        stats = Stats(cpu=12, mem=34, disk=56, temp=47, fan=NA, uptime=789)
        agent = Agent(self.bridge, FixedCollector(stats), interval=0.05,
                      default_mode="monitor", default_theme="gauge",
                      reconnect_interval=0.05, log=lambda m: None)
        self.bridge.set_message_handler(agent.handle_pico_message)
        agent.start()
        try:
            self.assertEqual(self.pico.read_until("THEME"), "THEME GAUGE")
            self.assertEqual(self.pico.read_until("MODE"), "MODE MONITOR")
            self.assertEqual(self.pico.read_until("STATS"), "STATS 12 34 56 47 -1 789")
            self.assertEqual(agent.latest, stats)
        finally:
            agent.stop()

    def test_pico_ready_triggers_resync(self):
        stats = Stats(1, 2, 3, 4, 5, 6)
        agent = Agent(self.bridge, FixedCollector(stats), interval=5.0,
                      default_mode="eyes", reconnect_interval=0.05, log=lambda m: None)
        self.bridge.set_message_handler(agent.handle_pico_message)
        agent.start()
        try:
            self.pico.read_until("STATS")          # initial sync done
            self.pico.write("READY\n")              # Pico rebooted
            self.assertEqual(self.pico.read_until("MODE"), "MODE EYES")
            self.assertEqual(self.pico.read_until("STATS"), "STATS 1 2 3 4 5 6")
        finally:
            agent.stop()

    def test_survives_unplug_and_reconnects(self):
        agent = Agent(self.bridge, FixedCollector(Stats(1, 1, 1, 1, 1, 1)), interval=0.05,
                      reconnect_interval=0.05, log=lambda m: None)
        agent.start()
        try:
            self.pico.read_until("STATS")
            self.pico.close()                        # "unplug"
            deadline = time.monotonic() + 3
            while self.bridge.is_connected and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertFalse(self.bridge.is_connected)
            self.assertTrue(agent._thread.is_alive())   # agent keeps running

            # "plug in" a new device on a new pty and point the bridge at it
            self.pico = FakePico()
            self.bridge._port = self.pico.path
            self.assertIsNotNone(self.pico.read_until("STATS", timeout=3))
        finally:
            agent.stop()

    def test_send_without_device_returns_false(self):
        bridge = SerialBridge(port="/dev/does-not-exist")
        self.assertFalse(bridge.connect())
        self.assertFalse(bridge.is_connected)
        self.assertFalse(bridge.cmd_idle())


class NetBridgeTests(unittest.TestCase):
    TOKEN = "s3cret-token"

    def setUp(self):
        self.msgs = []
        self.net = NetBridge(self.TOKEN, host="127.0.0.1", port=0, log=lambda m: None)
        self.net.set_message_handler(self.msgs.append)
        self.net.start()

    def tearDown(self):
        self.net.stop()

    def _client(self, first_line=None):
        c = socket.create_connection(("127.0.0.1", self.net.port), timeout=2)
        if first_line is not None:
            c.sendall(first_line.encode())
        return c

    @staticmethod
    def _line(c):
        buf = b""
        while b"\n" not in buf:
            chunk = c.recv(256)
            if not chunk:
                return None
            buf += chunk
        return buf.split(b"\n", 1)[0].decode()

    def _wait(self, cond, timeout=2.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            time.sleep(0.01)
        return False

    def test_auth_then_commands_and_ready(self):
        c = self._client(f"AUTH {self.TOKEN}\n")
        self.assertEqual(self._line(c), "OK")
        self.assertTrue(self._wait(lambda: self.net.is_connected))
        self.net.cmd_stats(1, 2, 3, 4, -1, 5)
        self.assertEqual(self._line(c), "STATS 1 2 3 4 -1 5")
        c.sendall(b"READY\n")
        self.assertTrue(self._wait(lambda: self.msgs == ["READY"]))
        c.close()
        self.assertTrue(self._wait(lambda: not self.net.is_connected))

    def test_wrong_token_is_rejected(self):
        c = self._client("AUTH nope\n")
        self.assertIsNone(self._line(c))            # closed without OK
        self.assertFalse(self.net.is_connected)
        self.assertFalse(self.net.cmd_idle())

    def test_no_auth_line_times_out_or_garbage_rejected(self):
        c = self._client("STATS 1 2 3 4 5 6\n")
        self.assertIsNone(self._line(c))
        self.assertFalse(self.net.is_connected)

    def test_new_connection_replaces_old(self):
        a = self._client(f"AUTH {self.TOKEN}\n")
        self.assertEqual(self._line(a), "OK")
        self.assertTrue(self._wait(lambda: self.net.is_connected))
        b = self._client(f"AUTH {self.TOKEN}\n")
        self.assertEqual(self._line(b), "OK")
        self.assertIsNone(self._line(a))            # old one was closed
        self.net.cmd_idle()
        self.assertEqual(self._line(b), "IDLE")

    def test_wifi_config_line_and_validation(self):
        c = self._client(f"AUTH {self.TOKEN}\n")
        self._line(c)
        self._wait(lambda: self.net.is_connected)
        self.assertTrue(self.net.cmd_wifi_config("My WiFi", "pa ss", "10.0.0.5", 8765, "tok"))
        self.assertEqual(self._line(c), "WIFICFG\tMy WiFi\tpa ss\t10.0.0.5\t8765\ttok")
        self.assertFalse(self.net.cmd_wifi_config("bad\tssid", "x", "h", 1, "t"))

    def test_idle_link_gets_keepalives(self):
        net = NetBridge(self.TOKEN, host="127.0.0.1", port=0, log=lambda m: None, keepalive=0.05)
        net.start()
        self.addCleanup(net.stop)
        c = socket.create_connection(("127.0.0.1", net.port), timeout=2)
        self.addCleanup(c.close)
        c.sendall(f"AUTH {self.TOKEN}\n".encode())
        self.assertEqual(self._line(c), "OK")
        self.assertEqual(self._line(c), "PING")

    def test_wifi_ready_resyncs_only_without_usb(self):
        class Usb:
            is_connected = True
            def set_message_handler(self, h): pass
        usb, got = Usb(), []
        group = LinkGroup(usb, self.net)
        group.set_message_handler(got.append)
        self.net._on_message("READY")
        self.net._on_message("SCAN END 0")
        self.assertEqual(got, ["SCAN END 0"])
        usb.is_connected = False
        self.net._on_message("READY")
        self.assertEqual(got[-1], "READY")

    def test_link_group_prefers_usb_and_falls_back_to_wifi(self):
        class Usb:
            is_connected = False
            def __init__(self): self.sent = []
            def send(self, l): self.sent.append(l); return self.is_connected
            def connect(self): return self.is_connected
            def set_message_handler(self, h): pass
        usb = Usb()
        group = LinkGroup(usb, self.net)
        c = self._client(f"AUTH {self.TOKEN}\n")
        self._line(c)
        self._wait(lambda: self.net.is_connected)
        self.assertTrue(group.is_connected)
        self.assertFalse(group.fully_connected)
        group.cmd_idle()                              # USB down -> WiFi
        self.assertEqual(self._line(c), "IDLE")
        usb.is_connected = True
        group.cmd_love()                              # USB up -> USB only
        self.assertEqual(usb.sent[-1], "LOVE")
        c.settimeout(0.3)
        with self.assertRaises(socket.timeout):
            c.recv(16)


class RecBridge:
    """Records commands instead of talking to a device."""
    is_connected = True

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("cmd_"):
            return lambda *a: (self.calls.append((name[4:],) + a), True)[1]
        raise AttributeError(name)

    def connect(self):
        return True


def S(cpu=10, mem=10, disk=10, temp=40):
    return Stats(cpu, mem, disk, temp, NA, 100)


class AlertEngineTest(unittest.TestCase):
    def test_needs_sustained_breach_and_hysteresis(self):
        e = AlertEngine(Thresholds(cpu=90), sustain=3, hysteresis=5)
        self.assertEqual(e.update(S(cpu=95)), [])
        self.assertEqual(e.update(S(cpu=95)), [])
        self.assertEqual(e.update(S(cpu=10)), [])          # spike gone: counter resets
        for _ in range(2):
            e.update(S(cpu=95))
        self.assertEqual([a.key for a in e.update(S(cpu=95))], ["cpu"])
        self.assertEqual(len(e.update(S(cpu=88))), 1)       # inside hysteresis band: stays
        self.assertEqual(e.update(S(cpu=80)), [])           # below limit-5: clears

    def test_disabled_and_missing_sensor(self):
        e = AlertEngine(Thresholds(cpu=0, temp=80), sustain=1)
        self.assertEqual(e.update(S(cpu=100, temp=NA)), [])
        self.assertEqual(e.update(S(temp=85))[0].page, 2)

    def test_watcher_problem_raises_and_clears(self):
        e = AlertEngine(Thresholds(), sustain=2)
        p = [Alert("docker:plex", "plex exited")]
        self.assertEqual(e.update(S(), p), [])
        self.assertEqual([a.key for a in e.update(S(), p)], ["docker:plex"])
        self.assertEqual(e.update(S(), []), [])


class AgentAlertTest(unittest.TestCase):
    def make(self, **kw):
        b = RecBridge()
        c = FixedCollector(S())
        a = Agent(b, c, alerts=AlertEngine(Thresholds(temp=80), sustain=1), log=lambda m: None, **kw)
        return a, b, c

    def test_alert_switches_to_monitor_page_then_restores_mode(self):
        a, b, c = self.make(default_mode="eyes")
        c.stats = S(temp=90)
        a._evaluate(c.stats)
        self.assertIn(("mode", "monitor"), b.calls)
        self.assertIn(("page", 2), b.calls)
        self.assertEqual(a.alert_state()["active"][0]["key"], "temp")
        b.calls.clear()
        a._evaluate(S(temp=40))
        self.assertEqual(b.calls, [("mode", "eyes")])
        self.assertEqual(a.alert_state()["active"], [])

    def test_resync_on_reconnect_shows_active_alert(self):
        a, b, c = self.make(default_mode="eyes")
        a._evaluate(S(temp=90))
        b.calls.clear()
        a.handle_pico_message("READY")
        self.assertEqual(b.calls[:3], [("mode", "eyes"), ("mode", "monitor"), ("page", 2)])

    def test_rotation_only_when_calm_and_not_eyes(self):
        a, b, c = self.make(default_mode="monitor", rotate_seconds=5)
        a._last_rotate -= 10
        a._rotate_page()
        self.assertEqual(b.calls, [("page", 1)])
        b.calls.clear()
        a._last_rotate -= 10
        a._evaluate(S(temp=90))
        b.calls.clear()
        a._last_rotate -= 10
        a._rotate_page()
        self.assertEqual(b.calls, [])                       # paused during an alert
        e, eb, _ = self.make(default_mode="eyes", rotate_seconds=5)
        e._last_rotate -= 10
        e._rotate_page()
        self.assertEqual(eb.calls, [])


class WatcherTest(unittest.TestCase):
    def test_docker_watcher_reads_container_list(self):
        import http.server, json, socketserver, tempfile, threading

        body = json.dumps([
            {"Names": ["/up"], "State": "running", "Status": "Up 1 hour"},
            {"Names": ["/sick"], "State": "running", "Status": "Up 1 hour (unhealthy)"},
            {"Names": ["/dead"], "State": "exited", "Status": "Exited (1)"},
        ]).encode()
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.command, self.path))
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        class U(socketserver.UnixStreamServer):
            def get_request(self):
                r, _ = super().get_request()
                return r, ("local", 0)

        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "docker.sock")
            srv = U(path, H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                w = watchers.DockerWatcher(["up", "sick", "dead", "gone"], path)
                keys = sorted(p.key for p in w.check())
            finally:
                srv.shutdown()
                srv.server_close()
        self.assertEqual(keys, ["docker:dead", "docker:gone", "docker:sick"])
        self.assertEqual(w.status, "ok")
        self.assertEqual(seen, [("GET", "/containers/json?all=1")])

    def test_unreachable_socket_is_not_an_alert(self):
        w = watchers.DockerWatcher(["x"], "/nonexistent.sock")
        self.assertEqual(w.check(), [])
        self.assertTrue(w.status.startswith("unavailable"))

    def test_from_env(self):
        ws = watchers.from_env({"WATCH_DOCKER": "a, b", "WATCH_SYSTEMD": ""})
        self.assertEqual([w.name for w in ws], ["docker"])
        self.assertEqual(ws[0].containers, ["a", "b"])


class ApiAuthTest(unittest.TestCase):
    """Auth, pairing and settings through the real FastAPI app (no hardware)."""

    def setUp(self):
        import tempfile
        from fastapi.testclient import TestClient
        import api
        import auth as authmod
        from store import DeviceStore, SettingsStore, env_defaults
        self.api, self.authmod = api, authmod
        self.tmp = tempfile.TemporaryDirectory()
        self.bridge = RecBridge()
        self.bridge.fully_connected = True
        agent = Agent(self.bridge, FixedCollector(S()), alerts=AlertEngine(Thresholds(), sustain=1),
                      log=lambda m: None)
        self.agent = agent
        self.devices = DeviceStore(self.tmp.name)
        api.bridge, api.agent = self.bridge, agent
        api.devices = self.devices
        api.auth = authmod.Auth("admin-secret", self.devices)
        api.settings_store = SettingsStore(self.tmp.name, env_defaults({}))
        api.public_url = "https://pico.example.com"
        api.qr_on_pico = True
        api.pairing = authmod.Pairing(ttl=120)
        self.c = TestClient(api.app)
        self.admin = {"X-API-Key": "admin-secret"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_routes_need_a_key_but_health_is_open(self):
        self.assertEqual(self.c.get("/health").status_code, 200)
        for path in ("/stats", "/alerts", "/settings", "/devices", "/net"):
            self.assertEqual(self.c.get(path).status_code, 401, path)
            self.assertEqual(self.c.get(path, headers={"X-API-Key": "nope"}).status_code, 401, path)
        self.assertEqual(self.c.post("/mode", json={"mode": "eyes"}).status_code, 401)
        self.assertEqual(self.c.post("/wifi/clear").status_code, 401)
        self.assertEqual(self.c.get("/docs").status_code, 404)
        self.assertEqual(self.c.get("/devices", headers=self.admin).status_code, 200)

    def test_no_admin_key_configured_still_rejects(self):
        self.api.auth = self.authmod.Auth("", self.devices)
        self.assertEqual(self.c.get("/devices", headers={"X-API-Key": ""}).status_code, 401)

    def test_pair_flow_and_revoke(self):
        r = self.c.post("/pair/start", json={}, headers=self.admin).json()
        self.assertTrue(r["uri"].startswith("picoassistant://pair?u=https%3A%2F%2Fpico.example.com&c="))
        code = r["uri"].rsplit("c=", 1)[1]
        self.assertTrue(r["shown_on_pico"])
        self.assertEqual(self.bridge.calls[-1], ("qr", r["uri"], 120))
        red = self.c.post("/pair/redeem", json={"code": code.lower(), "name": "Pixel"})
        self.assertEqual(red.status_code, 200)
        token = red.json()["token"]
        self.assertEqual(self.bridge.calls[-1], ("qr_off",))
        # the device token works, the code does not work twice
        self.assertEqual(self.c.get("/devices", headers={"X-API-Key": token}).status_code, 200)
        self.assertEqual(self.c.post("/pair/redeem", json={"code": code}).status_code, 403)
        # only a hash is stored
        with open(os.path.join(self.tmp.name, "devices.json")) as f:
            self.assertNotIn(token, f.read())
        self.assertEqual(oct(os.stat(os.path.join(self.tmp.name, "devices.json")).st_mode & 0o777), "0o600")
        dev = self.c.get("/devices", headers=self.admin).json()["devices"][0]
        self.assertEqual(dev["name"], "Pixel")
        self.assertEqual(self.c.delete(f"/devices/{dev['id']}", headers=self.admin).status_code, 200)
        self.assertEqual(self.c.get("/devices", headers={"X-API-Key": token}).status_code, 401)

    def test_pairing_code_is_burned_after_too_many_guesses_and_expires(self):
        self.c.post("/pair/start", json={}, headers=self.admin)
        for _ in range(self.authmod.MAX_ATTEMPTS):
            self.assertEqual(self.c.post("/pair/redeem", json={"code": "WRONGWRONG"}).status_code, 403)
        code = self.api.pairing._code
        self.assertIsNone(code)
        p = self.authmod.Pairing(ttl=0.01)
        c = p.start()
        time.sleep(0.05)
        self.assertFalse(p.redeem(c))

    def test_pair_start_requires_public_url(self):
        self.api.public_url = ""
        self.assertEqual(self.c.post("/pair/start", json={}, headers=self.admin).status_code, 409)

    def test_settings_patch_persists_and_applies(self):
        r = self.c.patch("/settings", json={"alert_temp": 70, "rotate_seconds": 15,
                                            "default_mode": "eyes", "watch_docker": ["plex"]},
                         headers=self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.agent._alerts.thresholds.temp, 70)
        self.assertEqual(self.agent._rotate, 15)
        self.assertIn(("mode", "eyes"), self.bridge.calls)
        self.assertEqual([w.name for w in self.agent._watchers], ["docker"])
        # survives a restart of the store
        from store import SettingsStore, env_defaults
        again = SettingsStore(self.tmp.name, env_defaults({})).get()
        self.assertEqual((again.alert_temp, again.watch_docker), (70, ["plex"]))
        # bad input is rejected
        for bad in ({"alert_cpu": 500}, {"default_mode": "weird"}, {"watch_systemd": ["a b; rm"]}):
            self.assertEqual(self.c.patch("/settings", json=bad, headers=self.admin).status_code, 422, bad)


class ScreenTest(unittest.TestCase):
    # 4x1: three red pixels, one blue
    LINES = ["SHOT BEGIN 4 1", "SHOT D gfgA", "SHOT D AAAf", "SHOT END 6"]

    def grab(self, lines, ok=True):
        logged = []
        a = Agent(RecBridge(), FixedCollector(S()), log=logged.append)
        png = a.screen.grab(lambda: [a.handle_pico_message(l) for l in lines] and ok, timeout=0.05)
        self.assertEqual(logged, [])
        return png

    def test_png(self):
        import struct, zlib
        png = self.grab(self.LINES)
        self.assertEqual(struct.unpack(">II", png[16:24]), (4, 1))
        i = png.index(b"IDAT")
        raw = zlib.decompress(png[i + 4:i + 4 + struct.unpack(">I", png[i - 4:i])[0]])
        self.assertEqual(raw, b"\0" + b"\xff\0\0" * 3 + b"\0\0\xff")

    def test_damage_is_reported(self):
        from screen import ScreenError
        L = self.LINES
        for lines in ([L[0], L[1], L[3]], L[:3], [L[0], "SHOT D !!", L[3]], L[1:],
                      ["SHOT BEGIN 5 1"] + L[1:], ["SHOT BEGIN 3 1"] + L[1:]):
            with self.assertRaises(ScreenError):
                self.grab(lines)


class RelinkTest(unittest.TestCase):
    def test_usb_coming_back_resyncs_even_if_wifi_looked_connected(self):
        class B(RecBridge):
            fully_connected = True
            def connect(self): self.fully_connected = True; return True
        b = B()
        a = Agent(b, FixedCollector(S()), interval=0.01, reconnect_interval=0.0,
                  default_theme="gauge", log=lambda m: None)
        a.start()
        self.addCleanup(a.stop)
        def themes(): return b.calls.count(("theme", "gauge"))
        def wait(n):
            end = time.monotonic() + 2
            while themes() < n and time.monotonic() < end: time.sleep(0.01)
        wait(1)
        time.sleep(0.05)
        self.assertEqual(themes(), 1)
        b.fully_connected = False               # Pico rebooted; is_connected stays True
        wait(2)
        self.assertEqual(themes(), 2)

    def test_commands_are_spaced_out(self):
        class Usb:
            is_connected = True
            def __init__(self): self.at = []
            def send(self, l): self.at.append(time.monotonic()); return True
        usb = Usb()
        g = LinkGroup(usb)
        g.cmd_face("buddy"); g.cmd_theme("gauge")
        self.assertGreater(usb.at[1] - usb.at[0], 0.1)


class WifiStateTest(unittest.TestCase):
    def make(self):
        b = RecBridge()
        return Agent(b, FixedCollector(S()), log=lambda m: self.logged.append(m)), b

    def setUp(self):
        self.logged = []

    def test_failure_reason_survives_retries_until_online(self):
        a, _ = self.make()
        a.wifi.expect_connect()
        for m in ("joining", "join failed (-3)", "backoff", "join", "joining"):
            a.handle_pico_message("NET " + m)
        self.assertEqual((a.wifi.state, a.wifi.error), ("connecting", "bad_password"))
        a.handle_pico_message("NET online 192.168.0.9")
        self.assertEqual((a.wifi.state, a.wifi.error), ("online", None))

    def test_specific_reason_is_not_hidden_by_connection_lost(self):
        a, _ = self.make()
        a.handle_pico_message("NET auth rejected")
        a.handle_pico_message("NET connection lost")
        self.assertEqual(a.wifi.error, "server_auth")

    def test_scan_collects_sorts_and_is_not_logged(self):
        a, _ = self.make()

        def send():
            for l in ("SCAN -70 1 my home wifi", "SCAN -40 0 END", "SCAN -80 1 my home wifi",
                      "SCAN junk", "SCAN END 3"):
                a.handle_pico_message(l)
            return True
        nets = a.wifi.scan(send, timeout=1)
        self.assertEqual(nets, [{"ssid": "END", "rssi": -40, "secured": False},
                                {"ssid": "my home wifi", "rssi": -70, "secured": True}])
        self.assertEqual(self.logged, [])
        a.handle_pico_message("SCAN END 3")                     # duplicate from the other link

    def test_scan_failures(self):
        from wifi_state import ScanError
        a, _ = self.make()
        for send, text in ((lambda: False, "not connected"), (lambda: True, "did not answer"),
                           (lambda: a.handle_pico_message("SCAN FAIL") or True, "could not")):
            with self.assertRaisesRegex(ScanError, text):
                a.wifi.scan(send, timeout=0.05)


class FaceSettingsTest(unittest.TestCase):
    def make(self, **kw):
        b = RecBridge()
        a = Agent(b, FixedCollector(S()), alerts=AlertEngine(Thresholds(temp=80), sustain=1),
                  log=lambda m: None, **kw)
        return a, b

    def settings(self, **kw):
        from store import env_defaults
        st = env_defaults({})
        st.alert_sustain = 1
        for k, v in kw.items():
            setattr(st, k, v)
        return st

    def test_style_is_sent_on_change_and_on_reconnect(self):
        a, b = self.make()
        a.apply_settings(self.settings(eyes_style="oval"))
        self.assertEqual(b.calls, [("face", "oval")])
        b.calls.clear()
        a.handle_pico_message("READY")
        self.assertEqual(b.calls[0], ("face", "oval"))

    def test_worried_face_on_alert_instead_of_monitor(self):
        a, b = self.make(default_mode="eyes")
        a.apply_settings(self.settings(alert_action="face", default_mode="eyes"))
        b.calls.clear()
        a._evaluate(S(temp=90))
        self.assertEqual(b.calls, [("worry", True)])           # stays in eyes mode
        b.calls.clear()
        a._evaluate(S(temp=90))
        self.assertEqual(b.calls, [])                           # not re-sent every sample
        a._evaluate(S(temp=40))
        self.assertEqual(b.calls, [("worry", False)])

    def test_switching_action_during_an_alert_moves_the_view(self):
        a, b = self.make(default_mode="eyes")
        a._evaluate(S(temp=90))                                 # default action: monitor
        b.calls.clear()
        a.apply_settings(self.settings(alert_action="face", default_mode="eyes"))
        self.assertIn(("mode", "eyes"), b.calls)
        self.assertEqual(b.calls[-1], ("worry", True))

    def test_reboot_while_alert_active_shows_worry_again(self):
        a, b = self.make()
        a.apply_settings(self.settings(alert_action="face"))
        a._evaluate(S(temp=90))
        b.calls.clear()
        a.handle_pico_message("READY")
        self.assertEqual(b.calls, [("worry", True), ("wifi_status",)])


if __name__ == "__main__":
    unittest.main()
