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

PICO_VID = 0x2E8A  # Raspberry Pi


def find_pico_port() -> Optional[str]:
    """Return the first serial port that belongs to a Raspberry Pi Pico."""
    for port in serial.tools.list_ports.comports():
        if port.vid == PICO_VID:
            return port.device
        if "pico" in (port.description or "").lower():
            return port.device
    return None


class SerialBridge:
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
            except (serial.SerialException, OSError) as e:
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
            except (serial.SerialException, OSError):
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
            except (serial.SerialException, OSError) as e:
                print(f"[serial] Write error: {e}")
                self._drop_locked(ser)
                return False

    # ------------------------------------------------------------------
    # Convenience command helpers
    # ------------------------------------------------------------------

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

    def cmd_stats(self, cpu: int, mem: int, disk: int, temp: int, fan: int,
                  uptime: int) -> bool:
        return self.send(f"STATS {cpu} {mem} {disk} {temp} {fan} {uptime}")

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _drop_locked(self, ser: serial.Serial) -> None:
        """Forget `ser` if it is still the active port. Caller holds the lock."""
        if self._serial is ser:
            self._serial = None
        try:
            ser.close()
        except (serial.SerialException, OSError):
            pass

    def _read_loop(self, ser: serial.Serial) -> None:
        while True:
            try:
                raw = ser.readline()
            except (serial.SerialException, OSError, TypeError):
                break
            if not ser.is_open:
                break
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
