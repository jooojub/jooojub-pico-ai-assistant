"""
Serial bridge — manages the USB serial connection to the Pico.

Protocol (text, newline-terminated):
  Host → Pico:  TALK <text>
                LOVE
                HAPPY <text>
                IDLE
                MODE EYES | MODE MONITOR
                PAGE <n>
                STATS <cpu%> <mem%> <disk%> <tempC> <fanRPM> <uptime_s>
                      (-1 = value not available)
  Pico → Host:  READY   (on startup)

The bridge survives unplugging: any I/O error drops the connection, and the
caller (see agent.py) simply calls connect() again later.
"""

import threading
from typing import Callable, Optional

import serial
import serial.tools.list_ports

try:  # unplugging mid-flush raises termios.error, which is not an OSError
    from termios import error as _TermiosError
except ImportError:  # non-POSIX
    class _TermiosError(Exception):
        pass

_IO_ERRORS = (serial.SerialException, OSError, _TermiosError)

MAX_LINE = 4096
PICO_VID = 0x2E8A  # Raspberry Pi


def find_pico_port() -> Optional[str]:
    """Return the first serial port that belongs to a Raspberry Pi Pico."""
    for port in serial.tools.list_ports.comports():
        if port.vid == PICO_VID:
            return port.device
        if "pico" in (port.description or "").lower():
            return port.device
    return None


class CommandMixin:
    """Convenience helpers shared by every transport; needs `send(line) -> bool`."""


    def cmd_talk(self, text: str) -> bool:
        return self.send(f"TALK {text}")

    def cmd_love(self) -> bool:
        return self.send("LOVE")

    def cmd_happy(self, text: str) -> bool:
        return self.send(f"HAPPY {text}")

    def cmd_idle(self) -> bool:
        return self.send("IDLE")

    def cmd_mode(self, mode: str) -> bool:
        return self.send(f"MODE {mode.upper()}")

    def cmd_page(self, page: int) -> bool:
        return self.send(f"PAGE {int(page)}")

    def cmd_theme(self, theme: str) -> bool:
        return self.send(f"THEME {theme.upper()}")

    def cmd_face(self, style: str) -> bool:
        return self.send(f"FACE {style.upper()}")

    def cmd_worry(self, on: bool) -> bool:
        return self.send(f"WORRY {1 if on else 0}")

    def cmd_qr(self, payload: str, seconds: int = 120) -> bool:
        """Show a QR code on the Pico for `seconds` (it dismisses itself)."""
        if "\n" in payload or "\r" in payload or len(payload) > 300:
            return False
        return self.send(f"QR {int(seconds)} {payload}")

    def cmd_qr_off(self) -> bool:
        return self.send("QR 0")

    def cmd_wifi_config(self, ssid: str, password: str, host: str, port: int, token: str) -> bool:
        """Store WiFi + server settings on the Pico (tab separated; never logged)."""
        fields = [ssid, password, host, str(int(port)), token]
        if any("\t" in f or "\n" in f or "\r" in f for f in fields):
            return False
        return self.send("WIFICFG\t" + "\t".join(fields))

    def cmd_screen(self) -> bool:
        return self.send("SCREEN")

    def cmd_wifi_status(self) -> bool:
        return self.send("WIFI STATUS")

    def cmd_wifi_scan(self) -> bool:
        return self.send("WIFI SCAN")

    def cmd_wifi_clear(self) -> bool:
        return self.send("WIFICLEAR")

    def cmd_stats(self, cpu: int, mem: int, disk: int, temp: int, fan: int,
                  uptime: int) -> bool:
        return self.send(f"STATS {cpu} {mem} {disk} {temp} {fan} {uptime}")


class SerialBridge(CommandMixin):
    def __init__(self, port: Optional[str] = None, baudrate: int = 115200):
        self._port = port
        self._baudrate = baudrate
        self._serial: Optional[serial.Serial] = None
        self._lock = threading.Lock()
        self._on_message: Optional[Callable[[str], None]] = None
        self._last_open_error: Optional[str] = None  # avoid log spam while retrying

    def set_message_handler(self, handler: Callable[[str], None]) -> None:
        """Register a callback invoked for every line received from the Pico."""
        self._on_message = handler

    @property
    def is_connected(self) -> bool:
        ser = self._serial
        return ser is not None and ser.is_open

    def connect(self) -> bool:
        """Open the port (no-op if already open). Returns True when connected."""
        with self._lock:
            if self.is_connected:
                return True
            port = self._port or find_pico_port()
            if port is None:
                return False
            try:
                ser = serial.Serial(port, self._baudrate, timeout=1)
            except _IO_ERRORS as e:
                msg = f"Failed to open {port}: {e}"
                if msg != self._last_open_error:
                    print(f"[serial] {msg}")
                    self._last_open_error = msg
                return False
            self._last_open_error = None
            self._serial = ser
        threading.Thread(target=self._read_loop, args=(ser,), daemon=True).start()
        print(f"[serial] Connected on {port}")
        return True

    def disconnect(self) -> None:
        with self._lock:
            ser, self._serial = self._serial, None
        if ser is not None:
            try:
                ser.close()
            except _IO_ERRORS:
                pass
            print("[serial] Disconnected.")

    def send(self, command: str) -> bool:
        """Send a newline-terminated command to the Pico."""
        line = (command.replace("\r", " ").replace("\n", " ").strip() + "\n").encode()
        with self._lock:
            ser = self._serial
            if ser is None or not ser.is_open:
                return False
            try:
                ser.write(line)
                ser.flush()
                return True
            except _IO_ERRORS as e:
                print(f"[serial] Write error: {e}")
                self._drop_locked(ser)
                return False

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _drop_locked(self, ser: serial.Serial) -> None:
        """Forget `ser` if it is still the active port. Caller holds the lock."""
        if self._serial is ser:
            self._serial = None
        try:
            ser.close()
        except _IO_ERRORS:
            pass

    def _read_loop(self, ser: serial.Serial) -> None:
        buf = bytearray()
        while True:
            try:                                   # whole chunks: readline() goes byte by byte
                buf += ser.read(ser.in_waiting or 1)
            except (*_IO_ERRORS, TypeError):
                break
            if not ser.is_open:
                break
            *lines, rest = buf.split(b"\n")
            buf = rest[-MAX_LINE:]
            for raw in lines:
                line = raw.decode(errors="replace").strip()
                if line and self._on_message:
                    try:
                        self._on_message(line)
                    except Exception as e:  # never let a handler kill the reader
                        print(f"[serial] Message handler error: {e}")
        with self._lock:
            if self._serial is ser:
                print("[serial] Connection lost.")
                self._drop_locked(ser)
