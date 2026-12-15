"""Tests for the host service. Run from service/:  python -m unittest discover -s tests -v

A pseudo-terminal pair stands in for the Pico's USB serial port, so the real
SerialBridge / Agent code paths (open, write, read, reconnect) are exercised.
"""

import os
import select
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import Agent                      # noqa: E402
from collector import Collector, Stats, NA   # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
