"""
Screenshots of the Pico display: sends SCREEN, collects the "SHOT ..." lines
(format: src/shot.h) and turns them into a PNG.
"""

import base64
import binascii
import struct
import threading
import zlib
from typing import Optional

MAX_BYTES = 400_000          # far above the worst case of a 240x240 screen


class ScreenError(Exception):
    pass


class ScreenBusy(ScreenError):
    pass


def unpack(data: bytes, pixels: int) -> bytes:
    """Undo the run-length code; returns exactly `pixels` big-endian RGB565 values."""
    out = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        size = 2 if c >= 128 else (c + 1) * 2
        chunk = data[i + 1:i + 1 + size]
        if len(chunk) != size:
            raise ValueError("truncated data")
        out += chunk * (c - 126) if c >= 128 else chunk
        i += 1 + size
        if len(out) > pixels * 2:
            raise ValueError("too many pixels")
    if len(out) != pixels * 2:
        raise ValueError("missing pixels")
    return bytes(out)


def to_png(w: int, h: int, rgb565: bytes) -> bytes:
    rows = bytearray()
    for y in range(h):
        rows.append(0)                                   # filter: none
        for (v,) in struct.iter_unpack(">H", rgb565[y * w * 2:(y + 1) * w * 2]):
            r, g, b = v >> 11, (v >> 5) & 63, v & 31
            rows += bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


class ScreenGrabber:
    def __init__(self) -> None:
        self._busy = threading.Lock()
        self._done = threading.Event()
        self._data: Optional[bytearray] = None    # None: nobody is waiting
        self._size = (0, 0)
        self._ok = False

    def on_line(self, rest: str) -> None:
        """Handle what follows "SHOT "."""
        data = self._data
        if data is None:
            return
        kind, _, arg = rest.partition(" ")
        try:
            if kind == "BEGIN":
                w, h = (int(x) for x in arg.split())
                if not (0 < w <= 320 and 0 < h <= 320):
                    raise ValueError("size")
                data.clear()
                self._size = (w, h)
            elif kind == "D":
                data += base64.b64decode(arg, validate=True)
                if len(data) > MAX_BYTES:
                    raise ValueError("too long")
            elif kind == "END":
                self._ok = self._size != (0, 0) and int(arg) == len(data)
                self._done.set()
        except (ValueError, binascii.Error):
            self._done.set()                      # _ok stays False

    def grab(self, send, timeout: float = 8.0) -> bytes:
        """Ask for one screenshot; `send()` transmits the request. Returns a PNG."""
        if not self._busy.acquire(blocking=False):
            raise ScreenBusy("A screenshot is already being taken")
        try:
            self._done.clear()
            self._ok = False
            self._size = (0, 0)
            self._data = bytearray()
            if not send():
                raise ScreenError("Pico is not connected")
            if not self._done.wait(timeout):
                raise ScreenError("Pico did not send its screen (firmware without SCREEN?)")
            if not self._ok:
                raise ScreenError("The screenshot arrived damaged, try again")
            w, h = self._size
            try:
                return to_png(w, h, unpack(bytes(self._data), w * h))
            except ValueError:
                raise ScreenError("The screenshot arrived damaged, try again")
        finally:
            self._data = None
            self._busy.release()
