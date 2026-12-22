"""
Network transport — a small TCP server the Pico connects to over WiFi.

Handshake (text lines, newline-terminated):
  Pico → server : AUTH <token>
  server → Pico : OK            (or the connection is closed)
After that the line protocol is identical to the USB serial one
(STATS/MODE/PAGE/THEME/TALK... down, READY up).

Only one Pico is served at a time; a new authenticated connection replaces
the old one. The token is compared in constant time. There is no TLS: keep
the port on a trusted LAN.
"""

import hmac
import socket
import threading
import time
from typing import Callable, Optional

from serial_bridge import CommandMixin

MAX_LINE = 512
AUTH_TIMEOUT = 5.0
# The Pico drops a link that is silent for 30 s, and WiFi is silent while USB
# carries the traffic. The firmware ignores unknown lines such as PING.
KEEPALIVE_SECONDS = 10.0


class NetBridge(CommandMixin):
    def __init__(self, token: str, host: str = "0.0.0.0", port: int = 8765,
                 log: Callable[[str], None] = print, keepalive: float = KEEPALIVE_SECONDS):
        if not token:
            raise ValueError("NetBridge needs a non-empty token")
        self._token = token.encode()
        self._host = host
        self._port = port
        self._log = log
        self._keepalive = keepalive
        self._lock = threading.Lock()
        self._client: Optional[socket.socket] = None
        self._on_message: Optional[Callable[[str], None]] = None
        self._listener: Optional[socket.socket] = None
        self._stop = threading.Event()

    # -- lifecycle -----------------------------------------------------
    def start(self) -> None:
        ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ls.bind((self._host, self._port))
        ls.listen(4)
        ls.settimeout(0.5)
        self._listener = ls
        self._port = ls.getsockname()[1]            # resolves port 0 in tests
        threading.Thread(target=self._accept_loop, name="net-accept", daemon=True).start()
        threading.Thread(target=self._keepalive_loop, name="net-keepalive", daemon=True).start()
        self._log(f"[net] Listening on {self._host}:{self._port}")

    def stop(self) -> None:
        self._stop.set()
        if self._listener:
            self._listener.close()
        self.disconnect()

    @property
    def port(self) -> int:
        return self._port

    # -- bridge interface ----------------------------------------------
    def set_message_handler(self, handler: Callable[[str], None]) -> None:
        self._on_message = handler

    @property
    def is_connected(self) -> bool:
        return self._client is not None

    def connect(self) -> bool:
        """Clients connect to us; nothing to do."""
        return self.is_connected

    def disconnect(self) -> None:
        with self._lock:
            c, self._client = self._client, None
        if c is not None:
            self._close(c)

    def send(self, command: str) -> bool:
        line = (command.replace("\r", " ").replace("\n", " ").strip() + "\n").encode()
        with self._lock:
            c = self._client
            if c is None:
                return False
            try:
                c.sendall(line)
                return True
            except OSError as e:
                self._log(f"[net] Write error: {e}")
                self._client = None
        self._close(c)
        return False

    # -- internals -----------------------------------------------------
    @staticmethod
    def _close(c: socket.socket) -> None:
        try:
            c.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            c.close()
        except OSError:
            pass

    def _keepalive_loop(self) -> None:
        while not self._stop.wait(self._keepalive):
            self.send("PING")

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, addr = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn, addr), daemon=True).start()

    @staticmethod
    def _readline(conn: socket.socket, buf: bytearray) -> Optional[str]:
        """Next complete line from the stream, or None on EOF/overflow/timeout."""
        while True:
            i = buf.find(b"\n")
            if i >= 0:
                line = bytes(buf[:i]).decode(errors="replace").strip()
                del buf[:i + 1]
                return line
            if len(buf) > MAX_LINE:
                return None
            try:
                chunk = conn.recv(256)
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk

    def _serve(self, conn: socket.socket, addr) -> None:
        buf = bytearray()
        conn.settimeout(AUTH_TIMEOUT)
        first = self._readline(conn, buf)
        ok = (first is not None and first.startswith("AUTH ")
              and hmac.compare_digest(first[5:].encode(), self._token))
        if not ok:
            self._log(f"[net] Rejected connection from {addr[0]}")
            self._close(conn)
            return

        # Dead-peer detection without app-level heartbeats.
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for opt, val in (("TCP_KEEPIDLE", 15), ("TCP_KEEPINTVL", 5), ("TCP_KEEPCNT", 3)):
            if hasattr(socket, opt):
                conn.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), val)
        conn.settimeout(None)
        try:
            conn.sendall(b"OK\n")
        except OSError:
            self._close(conn)
            return

        with self._lock:
            old, self._client = self._client, conn
        if old is not None:
            self._close(old)
        self._log(f"[net] Pico connected from {addr[0]}")

        while True:
            line = self._readline(conn, buf)
            if line is None:
                break
            if line and self._on_message:
                try:
                    self._on_message(line)
                except Exception as e:
                    self._log(f"[net] Message handler error: {e}")
        with self._lock:
            if self._client is conn:
                self._client = None
                self._log("[net] Pico disconnected")
        self._close(conn)


# Older firmware keeps only the last command that arrives within one pass of its main loop.
COMMAND_GAP = 0.12


class LinkGroup(CommandMixin):
    """USB serial and/or WiFi behind one interface.

    Commands go to the USB link when it is up (lowest latency), otherwise to
    the network link, so STATS samples are never delivered twice.
    """

    def __init__(self, serial_link, net_link=None):
        self.serial = serial_link
        self.net = net_link
        self._pace = threading.Lock()
        self._last_command = 0.0

    def set_message_handler(self, handler: Callable[[str], None]) -> None:
        self.serial.set_message_handler(handler)
        if self.net:
            self.net.set_message_handler(lambda line: self._from_net(handler, line))

    def _from_net(self, handler: Callable[[str], None], line: str) -> None:
        # READY over WiFi means "link up", not "rebooted". While USB is in charge
        # it must not trigger a resync, which would reset the screen mode.
        if line == "READY" and self.serial.is_connected:
            return
        handler(line)

    @property
    def is_connected(self) -> bool:
        return self.serial.is_connected or bool(self.net and self.net.is_connected)

    @property
    def fully_connected(self) -> bool:
        """True when there is nothing left to (re)connect: USB is up."""
        return self.serial.is_connected

    def connect(self) -> bool:
        self.serial.connect()
        return self.is_connected

    def disconnect(self) -> None:
        self.serial.disconnect()
        if self.net:
            self.net.disconnect()

    def send(self, command: str) -> bool:
        if command.startswith("STATS "):
            return self._send(command)
        with self._pace:
            wait = self._last_command + COMMAND_GAP - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_command = time.monotonic()
            return self._send(command)

    def _send(self, command: str) -> bool:
        if self.serial.send(command):
            return True
        return bool(self.net and self.net.send(command))
