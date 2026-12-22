"""
Entry point — connects to the Pico over USB serial, starts the monitoring
agent (pushes server metrics to the Pico) and the FastAPI HTTP server.

Usage:
  python main.py [--port /dev/ttyACM0] [--host 0.0.0.0] [--api-port 8000]
                 [--interval 2] [--default-mode eyes|monitor]
                 [--default-theme minimal|gauge]

Environment (all optional, flags win):
  PICO_SERIAL_PORT   serial device (default: auto-detect Raspberry Pi USB id)
  API_HOST, API_PORT HTTP listen address
  STATS_INTERVAL     seconds between metric pushes (default 2)
  PICO_DEFAULT_MODE  eyes | monitor — mode to apply whenever the Pico (re)connects
  PICO_DEFAULT_THEME minimal | gauge — monitor look to apply whenever the Pico (re)connects
  PICO_TOKEN         shared secret; enables the WiFi listener for a Pico W (see pico_setup.py)
  NET_HOST, NET_PORT WiFi listener address (default 0.0.0.0:8765)
  ALERT_CPU/MEM/DISK (%), ALERT_TEMP (C)  alert limits, default 90/90/90/80, 0 disables
  ALERT_SUSTAIN      consecutive samples over the limit before alerting (default 3)
  ROTATE_SECONDS     auto-advance monitor pages every N seconds (0 = off)
  WATCH_DOCKER       comma list of container names to watch (needs the docker socket)
  WATCH_SYSTEMD      comma list of systemd units to watch (native run only)
  ADMIN_KEY          master API key (X-API-Key); pairing mints per-device tokens
  LAN_HOST           this server's LAN address; prefilled in the app's Pico WiFi form
  PUBLIC_URL         address the app uses to reach this API; goes into the pairing QR
  DATA_DIR           where paired devices and app settings are saved (default ./data)
  PICO_QR=1          show the pairing QR on the Pico screen (needs the QR firmware)
  API_DOCS=1         serve /docs (off by default)
  DISK_PATH          filesystem to report disk usage for (default /)
  HOST_PROC          alternate /proc for psutil (Docker: /host/proc)
"""

import argparse
import os

import uvicorn

import api
import auth as authmod
import watchers
from agent import Agent
from alerts import AlertEngine, Thresholds
from store import DeviceStore, SettingsStore, env_defaults
from collector import Collector
from net_bridge import LinkGroup, NetBridge
from serial_bridge import SerialBridge


def main() -> None:
    parser = argparse.ArgumentParser(description="Pico AI Assistant service")
    parser.add_argument("--port", default=os.getenv("PICO_SERIAL_PORT") or None, help="Serial port")
    parser.add_argument("--host", default=os.getenv("API_HOST", "0.0.0.0"))
    parser.add_argument("--api-port", default=int(os.getenv("API_PORT", "8000")), type=int)
    parser.add_argument("--interval", default=float(os.getenv("STATS_INTERVAL", "2")), type=float,
                        help="Seconds between metric pushes")
    parser.add_argument("--default-mode", choices=["eyes", "monitor"],
                        default=os.getenv("PICO_DEFAULT_MODE") or None,
                        help="Display mode to apply when the Pico connects")
    parser.add_argument("--default-theme", choices=["minimal", "gauge"],
                        default=os.getenv("PICO_DEFAULT_THEME") or None,
                        help="Monitor theme to apply when the Pico connects")
    args = parser.parse_args()

    serial_link = SerialBridge(port=args.port)
    net_link = None
    token = os.getenv("PICO_TOKEN", "")
    if token:
        net_link = NetBridge(token, host=os.getenv("NET_HOST", "0.0.0.0"),
                             port=int(os.getenv("NET_PORT", "8765")))
        net_link.start()
    else:
        print("[net] PICO_TOKEN not set: WiFi listener disabled (USB only)")
    bridge = LinkGroup(serial_link, net_link)
    collector = Collector(
        disk_path=os.getenv("DISK_PATH", "/"),
        proc_path=os.getenv("HOST_PROC") or None,
    )
    data_dir = os.getenv("DATA_DIR", "./data")
    defaults = env_defaults(os.environ)
    # flags beat env for the mode/theme defaults, saved app settings beat both
    defaults.default_mode = args.default_mode or defaults.default_mode
    defaults.default_theme = args.default_theme or defaults.default_theme
    settings_store = SettingsStore(data_dir, defaults)
    st = settings_store.get()
    agent = Agent(bridge, collector, interval=args.interval,
                  default_mode=st.default_mode or None, default_theme=st.default_theme or None,
                  alerts=AlertEngine(Thresholds(), sustain=st.alert_sustain))
    agent.apply_settings(st, os.getenv("DOCKER_SOCKET", "/var/run/docker.sock"))
    bridge.set_message_handler(agent.handle_pico_message)

    api.bridge = bridge
    api.agent = agent
    api.net_token = token
    api.net_port = net_link.port if net_link else None
    devices = DeviceStore(data_dir)
    admin_key = os.getenv("ADMIN_KEY", "")
    api.devices = devices
    api.auth = authmod.Auth(admin_key, devices)
    api.settings_store = settings_store
    api.public_url = os.getenv("PUBLIC_URL", "")
    api.lan_host = os.getenv("LAN_HOST", "")
    api.qr_on_pico = os.getenv("PICO_QR") == "1"
    if not admin_key and not devices.list():
        print("[auth] ADMIN_KEY not set and no paired devices: every API route will answer 401 "
              "(run `python pico_setup.py token`, then restart)")

    agent.start()  # connects (and reconnects) to the Pico by itself
    try:
        uvicorn.run(api.app, host=args.host, port=args.api_port)
    finally:
        agent.stop()
        bridge.disconnect()
        if net_link:
            net_link.stop()


if __name__ == "__main__":
    main()
