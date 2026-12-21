"""
Authentication and QR pairing.

Every route except /health and /pair/redeem needs an `X-API-Key` header (same
convention as the other home agents) carrying either the server's ADMIN_KEY
or a per-device token minted by pairing. Pairing: an authorised caller starts
it, the agent shows a one-time code as a QR (on the Pico screen and/or the
terminal), the app scans it and redeems the code for its own token.
"""

import hmac
import secrets
import threading
import time
from typing import Optional
from urllib.parse import quote

from fastapi import Header, HTTPException

from store import DeviceStore

_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"     # no 0/O/1/I/L/U look-alikes
CODE_LEN = 10
MAX_ATTEMPTS = 5


class Pairing:
    """At most one pending one-time code; single use, short-lived, attempt-limited."""

    def __init__(self, ttl: float = 120.0):
        self.ttl = ttl
        self._lock = threading.Lock()
        self._code: Optional[str] = None
        self._expires = 0.0
        self._attempts = 0

    def start(self) -> str:
        with self._lock:
            self._code = "".join(secrets.choice(_ALPHABET) for _ in range(CODE_LEN))
            self._expires = time.monotonic() + self.ttl
            self._attempts = 0
            return self._code

    def cancel(self) -> None:
        with self._lock:
            self._code = None

    @property
    def pending(self) -> bool:
        with self._lock:
            return self._code is not None and time.monotonic() < self._expires

    def redeem(self, code: str) -> bool:
        with self._lock:
            if self._code is None or time.monotonic() >= self._expires:
                self._code = None
                return False
            self._attempts += 1
            ok = hmac.compare_digest(code.strip().upper().encode(), self._code.encode())
            if ok:
                self._code = None                       # single use
            elif self._attempts >= MAX_ATTEMPTS:
                self._code = None                       # too many guesses: burn it
            return ok


def pair_uri(public_url: str, code: str) -> str:
    return f"picoassistant://pair?u={quote(public_url.rstrip('/'), safe='')}&c={code}"


def qr_text(data: str) -> Optional[str]:
    """Terminal-printable QR, or None when the optional `segno` package is missing."""
    try:
        import io
        import segno
    except ImportError:
        return None
    buf = io.StringIO()
    segno.make(data, error="m").terminal(out=buf, compact=True)
    return buf.getvalue()


class Auth:
    def __init__(self, admin_key: str, devices: DeviceStore):
        self.admin_key = admin_key
        self.devices = devices

    def check(self, key: Optional[str]) -> bool:
        if not key:
            return False
        if self.admin_key and hmac.compare_digest(key.encode(), self.admin_key.encode()):
            return True
        return self.devices.authenticate(key) is not None


def make_dependency(get_auth):
    """FastAPI dependency factory; `get_auth` returns the live Auth (set at startup)."""
    def require_auth(x_api_key: Optional[str] = Header(default=None)) -> None:
        auth = get_auth()
        if auth is None or not auth.check(x_api_key):
            raise HTTPException(401, "unauthorized")
    return require_auth
