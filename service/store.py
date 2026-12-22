"""
Persistent state under DATA_DIR (a Docker volume): paired devices and the
runtime settings the app can change. Both are small JSON files, written
atomically with mode 0600. Device tokens are stored only as SHA-256 hashes, so
a leaked file does not reveal usable tokens.
"""

import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional


def _write_json(path: str, data) -> None:
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_json(path: str, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class DeviceStore:
    """Paired app instances. Each gets its own revocable token."""

    def __init__(self, data_dir: str):
        self._path = os.path.join(data_dir, "devices.json")
        self._lock = threading.Lock()
        self._devices: Dict[str, dict] = _read_json(self._path, {})   # id -> record
        self._by_hash = {d["hash"]: i for i, d in self._devices.items()}
        self._last_saved = 0.0

    def add(self, name: str) -> tuple:
        """Returns (device_id, token). The token is shown exactly once."""
        token = secrets.token_urlsafe(32)
        dev_id = secrets.token_hex(4)
        now = int(time.time())
        with self._lock:
            self._devices[dev_id] = {"name": name[:40] or "device", "hash": _hash(token),
                                     "created": now, "last_seen": now}
            self._by_hash[_hash(token)] = dev_id
            _write_json(self._path, self._devices)
        return dev_id, token

    def authenticate(self, token: str) -> Optional[str]:
        with self._lock:
            dev_id = self._by_hash.get(_hash(token))
            if dev_id is None:
                return None
            now = time.time()
            self._devices[dev_id]["last_seen"] = int(now)
            if now - self._last_saved > 60:        # don't hit the disk on every request
                self._last_saved = now
                _write_json(self._path, self._devices)
            return dev_id

    def revoke(self, dev_id: str) -> bool:
        with self._lock:
            rec = self._devices.pop(dev_id, None)
            if rec is None:
                return False
            self._by_hash.pop(rec["hash"], None)
            _write_json(self._path, self._devices)
            return True

    def list(self) -> List[dict]:
        with self._lock:
            return [{"id": i, "name": d["name"], "created": d["created"], "last_seen": d["last_seen"]}
                    for i, d in self._devices.items()]


@dataclass
class Settings:
    """Everything the app may change at runtime. Env vars give the defaults;
    values saved here win."""
    alert_cpu: int = 90
    alert_mem: int = 90
    alert_disk: int = 90
    alert_temp: int = 80
    alert_sustain: int = 3
    rotate_seconds: int = 0
    default_mode: str = ""            # "" | "eyes" | "monitor"
    default_theme: str = ""           # "" | "minimal" | "gauge"
    eyes_style: str = ""              # "" | "original" | "round" | "oval" | "cat" | "buddy"
    alert_action: str = "monitor"     # on an alert: "monitor" = jump to the dashboard, "face" = worried face
    watch_docker: List[str] = field(default_factory=list)
    watch_systemd: List[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def env_defaults(env) -> Settings:
    def num(name, default):
        try:
            return int(float(env.get(name, default)))
        except ValueError:
            return default

    def names(var):
        return [n.strip() for n in env.get(var, "").split(",") if n.strip()]

    return Settings(
        alert_cpu=num("ALERT_CPU", 90), alert_mem=num("ALERT_MEM", 90),
        alert_disk=num("ALERT_DISK", 90), alert_temp=num("ALERT_TEMP", 80),
        alert_sustain=num("ALERT_SUSTAIN", 3), rotate_seconds=num("ROTATE_SECONDS", 0),
        default_mode=env.get("PICO_DEFAULT_MODE", "") or "",
        default_theme=env.get("PICO_DEFAULT_THEME", "") or "",
        eyes_style=env.get("PICO_EYES_STYLE", "") or "",
        alert_action="face" if env.get("ALERT_ACTION") == "face" else "monitor",
        watch_docker=names("WATCH_DOCKER"), watch_systemd=names("WATCH_SYSTEMD"),
    )


class SettingsStore:
    def __init__(self, data_dir: str, defaults: Settings):
        self._path = os.path.join(data_dir, "settings.json")
        self._lock = threading.Lock()
        self._defaults = defaults
        self._overrides: dict = {k: v for k, v in _read_json(self._path, {}).items()
                                 if k in defaults.__dict__}

    def get(self) -> Settings:
        with self._lock:
            s = Settings(**self._defaults.as_dict())
            for k, v in self._overrides.items():
                setattr(s, k, v)
            return s

    def update(self, changes: dict) -> Settings:
        with self._lock:
            self._overrides.update({k: v for k, v in changes.items() if k in self._defaults.__dict__})
            _write_json(self._path, self._overrides)
        return self.get()
