"""
Optional service watchers: Docker containers and systemd units.

Each watcher's check() returns the current problems as Alerts. If a watcher
cannot do its job (no socket, no systemctl) it reports that in `status` and
raises no alert, so a missing capability is never mistaken for an outage.
"""

import http.client
import json
import shutil
import socket
import subprocess
from typing import List

from alerts import Alert


class _UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float = 3.0):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        try:
            self.sock.connect(self._path)
        except OSError:
            self.sock.close()
            raise


class DockerWatcher:
    """Alerts when a named container is missing, not running, or unhealthy.
    Only GET /containers/json is ever issued."""

    name = "docker"

    def __init__(self, containers: List[str], socket_path: str = "/var/run/docker.sock"):
        self.containers = containers
        self._socket = socket_path
        self.status = "pending"

    def check(self) -> List[Alert]:
        try:
            conn = _UnixHTTP(self._socket)
            conn.request("GET", "/containers/json?all=1")
            resp = conn.getresponse()
            data = json.loads(resp.read())
            conn.close()
            if resp.status != 200:
                raise OSError(f"HTTP {resp.status}")
        except (OSError, ValueError, http.client.HTTPException) as e:
            self.status = f"unavailable ({e.__class__.__name__})"
            return []
        self.status = "ok"
        found = {}
        for c in data:
            for n in c.get("Names", []):
                found[n.lstrip("/")] = c
        problems = []
        for name in self.containers:
            c = found.get(name)
            if c is None:
                problems.append(Alert(f"docker:{name}", f"{name} missing"))
            elif c.get("State") != "running":
                problems.append(Alert(f"docker:{name}", f"{name} {c.get('State')}"))
            elif "(unhealthy)" in c.get("Status", ""):
                problems.append(Alert(f"docker:{name}", f"{name} unhealthy"))
        return problems


class SystemdWatcher:
    """Alerts when a systemd unit is not 'active'. Needs systemctl on the host
    (so it works when the agent runs natively, not from the slim container)."""

    name = "systemd"

    def __init__(self, units: List[str]):
        self.units = units
        self.status = "pending"

    def check(self) -> List[Alert]:
        if not shutil.which("systemctl"):
            self.status = "unavailable (no systemctl)"
            return []
        problems = []
        for unit in self.units:
            try:
                out = subprocess.run(["systemctl", "is-active", "--", unit], capture_output=True,
                                     text=True, timeout=3).stdout.strip()
            except (OSError, subprocess.TimeoutExpired) as e:
                self.status = f"unavailable ({e.__class__.__name__})"
                return []
            if out != "active":
                problems.append(Alert(f"systemd:{unit}", f"{unit} {out or 'unknown'}"))
        self.status = "ok"
        return problems


def build(docker: List[str], systemd: List[str], socket_path: str = "/var/run/docker.sock") -> list:
    out = []
    if docker:
        out.append(DockerWatcher(list(docker), socket_path))
    if systemd:
        out.append(SystemdWatcher(list(systemd)))
    return out


def from_env(env) -> list:
    def names(var):
        return [n.strip() for n in env.get(var, "").split(",") if n.strip()]
    return build(names("WATCH_DOCKER"), names("WATCH_SYSTEMD"),
                 env.get("DOCKER_SOCKET", "/var/run/docker.sock"))
