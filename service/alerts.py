"""
Threshold alerts with debounce. A metric must stay over its limit for
`sustain` consecutive samples to raise an alert, and fall `hysteresis` points
below it to clear, so a brief spike or a value hovering at the limit does not
make the display flap.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from collector import NA, Stats

# Monitor page that explains each kind of alert: 0 overview, 1 load graphs, 2 thermal
PAGE_FOR = {"cpu": 1, "mem": 1, "disk": 0, "temp": 2}


@dataclass
class Thresholds:
    cpu: int = 90
    mem: int = 90
    disk: int = 90
    temp: int = 80        # deg C
    # 0 disables a check

    @classmethod
    def from_env(cls, env=os.environ) -> "Thresholds":
        def num(name: str, default: int) -> int:
            try:
                return int(env.get(name, default))
            except ValueError:
                return default
        return cls(cpu=num("ALERT_CPU", 90), mem=num("ALERT_MEM", 90),
                   disk=num("ALERT_DISK", 90), temp=num("ALERT_TEMP", 80))

    def as_dict(self) -> dict:
        return {"cpu": self.cpu, "mem": self.mem, "disk": self.disk, "temp": self.temp}


@dataclass
class Alert:
    key: str          # "cpu", "temp", "docker:plex" ...
    message: str
    page: int = 0


@dataclass
class _Track:
    over: int = 0
    active: bool = False
    alert: Optional[Alert] = None


class AlertEngine:
    def __init__(self, thresholds: Optional[Thresholds] = None, sustain: int = 3,
                 hysteresis: int = 5):
        self.thresholds = thresholds or Thresholds()
        self.sustain = max(1, sustain)
        self.hysteresis = hysteresis
        self._tracks: Dict[str, _Track] = {}

    def update(self, stats: Stats, problems: Optional[List[Alert]] = None) -> List[Alert]:
        """Feed one sample (+ current watcher problems). Returns the active alerts."""
        t = self.thresholds
        for key, value, limit, unit in (
            ("cpu", stats.cpu, t.cpu, "%"), ("mem", stats.mem, t.mem, "%"),
            ("disk", stats.disk, t.disk, "%"), ("temp", stats.temp, t.temp, "C"),
        ):
            if limit <= 0 or value == NA:
                self._step(key, False, True, None)
                continue
            label = {"cpu": "CPU", "mem": "MEM", "disk": "DISK", "temp": "TEMP"}[key]
            self._step(key, value >= limit, value < limit - self.hysteresis,
                       Alert(key, f"{label} {value}{unit}", PAGE_FOR[key]))
        seen = set()
        for p in problems or []:
            seen.add(p.key)
            self._step(p.key, True, False, p)
        for key in list(self._tracks):
            if key not in PAGE_FOR and key not in seen:
                self._step(key, False, True, None)
        return self.active

    def _step(self, key: str, breached: bool, clear: bool, alert: Optional[Alert]) -> None:
        tr = self._tracks.setdefault(key, _Track())
        if breached:
            tr.over += 1
            if alert:
                tr.alert = alert
            if not tr.active and tr.over >= self.sustain:
                tr.active = True
        else:
            tr.over = 0
            if tr.active and clear:
                tr.active = False
                tr.alert = None
        if not tr.active and not breached and key not in PAGE_FOR:
            del self._tracks[key]

    @property
    def active(self) -> List[Alert]:
        return [tr.alert for tr in self._tracks.values() if tr.active and tr.alert]
