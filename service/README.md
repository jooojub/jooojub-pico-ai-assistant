# Pico AI Assistant — Host Service (agent)

Runs on your server. It reads server metrics, pushes them to the Pico over
USB, and exposes a small HTTP API.

```
psutil ─▶ Collector ─▶ Agent ─▶ SerialBridge ══USB══▶ Pico (LCD)
                         ▲            ▲
                         └── FastAPI ─┘  /stats /mode /page /talk ...
```

| File | Role |
|---|---|
| `collector.py` | CPU, memory, disk, temperature, fan, uptime (psutil) |
| `agent.py` | Loop: (re)connect to the Pico, collect, send `STATS` every `STATS_INTERVAL` s |
| `serial_bridge.py` | USB serial link; survives unplug/replug |
| `api.py` | HTTP API (FastAPI) |
| `main.py` | Wires everything together |
| `deploy/` | udev rule and systemd unit |
| `tests/` | `python -m unittest discover -s tests -v` (uses a pty as a fake Pico) |

## Quick start

### Option A — Docker (recommended)

1. **Give the Pico a stable device name** (once, on the server):

   ```bash
   sudo cp deploy/99-pico-assistant.rules /etc/udev/rules.d/
   sudo udevadm control --reload && sudo udevadm trigger
   # re-plug the Pico, then check:
   ls -l /dev/pico-assistant
   ```

2. **Start:**

   ```bash
   docker compose up -d --build
   docker compose logs -f
   ```

   Without the udev rule, pass the raw device instead:
   `PICO_PORT=/dev/ttyACM0 docker compose up -d`.
   Check which one is the Pico with `ls -l /dev/serial/by-id/` — other USB
   devices (phones, for example) also show up as `ttyACM*`.

3. **Verify:** `curl localhost:8000/health` and `curl localhost:8000/stats`.

Why the compose file mounts what it does:

| Mount / env | Reason |
|---|---|
| `devices: /dev/pico-assistant` | the Pico's USB serial port |
| `/proc:/host/proc:ro` + `HOST_PROC` | CPU / memory / uptime of the **host**, not the container |
| `/:/hostfs:ro` + `DISK_PATH=/hostfs` | disk usage of the host root filesystem |
| (nothing) | temperature and fan come from `/sys/class/hwmon`, readable in containers |

The port is published on `127.0.0.1` only because the API has no
authentication yet. Use `API_BIND=0.0.0.0` only on a trusted network.

### Option B — directly on the host (systemd)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py                    # auto-detects the Pico
```

To run it as a service, edit and install `deploy/pico-agent.service`.
The user must be in the `dialout` group (or use the udev rule above).

## Configuration

Flags win over environment variables.

| Env | Flag | Default | Meaning |
|---|---|---|---|
| `PICO_SERIAL_PORT` | `--port` | auto-detect (USB id `2e8a`) | serial device |
| `STATS_INTERVAL` | `--interval` | `2` | seconds between pushes |
| `PICO_DEFAULT_MODE` | `--default-mode` | none | `eyes` or `monitor`, applied whenever the Pico (re)connects |
| `PICO_DEFAULT_THEME` | `--default-theme` | none | `minimal` or `gauge`, applied whenever the Pico (re)connects |
| `DISK_PATH` | — | `/` | filesystem to report |
| `HOST_PROC` | — | — | alternate `/proc` (Docker) |
| `API_HOST` / `API_PORT` | `--host` / `--api-port` | `0.0.0.0` / `8000` | HTTP listen address |

If the server has no fan or temperature sensor, the screen shows `N/A`.
Check what is available with
`python -c "import psutil; print(psutil.sensors_temperatures(), psutil.sensors_fans())"`.

## Pico controls

| Input | Action |
|---|---|
| **A** | toggle eyes ⇄ monitor |
| joystick **left / right** | previous / next monitor page |
| **B / X / Y** (eyes mode) | love / happy / talk demo animations |

Monitor pages: **SERVER** (CPU/MEM/DISK bars, temp, fan), **LOAD** (CPU and
memory history graphs, about 3.7 min at 2 s), **THERMAL** (temperature graph, fan,
disk). If no `STATS` arrives for 10 s the header shows `NO SIGNAL`.

## Serial protocol (Host ↔ Pico)

Text lines ending in `\n`. `-1` means "not available".

| Direction | Message | Meaning |
|---|---|---|
| Pico → Host | `READY` | Pico (re)booted; the agent re-sends mode and stats |
| Host → Pico | `STATS <cpu%> <mem%> <disk%> <tempC> <fanRPM> <uptime_s>` | metrics |
| Host → Pico | `MODE EYES` / `MODE MONITOR` | switch display mode |
| Host → Pico | `PAGE <0-2>` | select monitor page |
| Host → Pico | `THEME MINIMAL` / `THEME GAUGE` | select monitor look |
| Host → Pico | `TALK <text>` / `HAPPY <text>` / `LOVE` / `IDLE` | face animations (eyes mode only) |

## REST API

Base URL `http://localhost:8000` — interactive docs at `/docs`.

```bash
curl localhost:8000/health                      # {"status":"ok","pico_connected":true}
curl localhost:8000/stats                       # latest metrics the agent collected
curl -X POST localhost:8000/mode -H 'Content-Type: application/json' -d '{"mode":"monitor"}'
curl -X POST localhost:8000/page -H 'Content-Type: application/json' -d '{"page":1}'
curl -X POST localhost:8000/theme -H 'Content-Type: application/json' -d '{"theme":"gauge"}'
curl -X POST localhost:8000/talk -H 'Content-Type: application/json' -d '{"text":"Hello"}'
curl -X POST localhost:8000/happy -H 'Content-Type: application/json' -d '{"text":"Build finished"}'
curl -X POST localhost:8000/love
curl -X POST localhost:8000/idle
```

| Endpoint | Body | Notes |
|---|---|---|
| `GET /health` | — | service + Pico connection |
| `GET /stats` | — | `503` until the first sample |
| `POST /mode` | `{"mode": "eyes"\|"monitor"}` | |
| `POST /page` | `{"page": 0..2}` | |
| `POST /theme` | `{"theme": "minimal"\|"gauge"}` | same as pressing **B** on the device |
| `POST /talk`, `/happy` | `{"text": "..."}` | face animation; ignored while the monitor is shown |
| `POST /love`, `/idle` | — | |

Commands return `503` if the Pico is not connected.
