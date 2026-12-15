"""
Server metrics collector (CPU, memory, disk, temperature, fan, uptime).

Runs the same on bare metal and in Docker. In a container, point it at the
host with:
  HOST_PROC=/host/proc   (psutil reads CPU/memory/uptime from there)
  DISK_PATH=/hostfs      (a read-only bind mount of the host root)
Temperatures and fans come from /sys/class/hwmon, which containers can read.
"""

import time
from dataclasses import dataclass
from typing import Optional

import psutil

# Sensor chips that report the CPU die temperature, in order of preference.
_CPU_TEMP_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "acpitz")

NA = -1  # value sent to the Pico when a metric is not available


@dataclass
class Stats:
    cpu: int      # percent
    mem: int      # percent
    disk: int     # percent
    temp: int     # deg C, NA if unavailable
    fan: int      # RPM,   NA if unavailable
    uptime: int   # seconds

    def as_dict(self) -> dict:
        return {
            "cpu": self.cpu, "mem": self.mem, "disk": self.disk,
            "temp": None if self.temp == NA else self.temp,
            "fan": None if self.fan == NA else self.fan,
            "uptime": self.uptime,
        }


def read_temperature() -> Optional[float]:
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    for chip in _CPU_TEMP_CHIPS:
        readings = [e.current for e in sensors.get(chip, []) if e.current]
        if readings:
            return max(readings)
    readings = [e.current for entries in sensors.values() for e in entries if e.current]
    return max(readings) if readings else None


def read_fan() -> Optional[int]:
    try:
        fans = psutil.sensors_fans()
    except (AttributeError, OSError):
        return None
    rpms = [e.current for entries in fans.values() for e in entries if e.current > 0]
    return int(max(rpms)) if rpms else None


class Collector:
    def __init__(self, disk_path: str = "/", proc_path: Optional[str] = None):
        if proc_path:
            psutil.PROCFS_PATH = proc_path
        self._disk_path = disk_path
        psutil.cpu_percent(interval=None)  # prime: first call always returns 0.0

    def collect(self) -> Stats:
        temp = read_temperature()
        fan = read_fan()
        try:
            disk = psutil.disk_usage(self._disk_path).percent
        except OSError:
            disk = 0
        return Stats(
            cpu=round(psutil.cpu_percent(interval=None)),
            mem=round(psutil.virtual_memory().percent),
            disk=round(disk),
            temp=NA if temp is None else round(temp),
            fan=NA if fan is None else fan,
            uptime=max(0, int(time.time() - psutil.boot_time())),
        )
