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
  DISK_PATH          filesystem to report disk usage for (default /)
  HOST_PROC          alternate /proc for psutil (Docker: /host/proc)
"""

import argparse
import os

import uvicorn

import api
from agent import Agent
from collector import Collector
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

    bridge = SerialBridge(port=args.port)
    collector = Collector(
        disk_path=os.getenv("DISK_PATH", "/"),
        proc_path=os.getenv("HOST_PROC") or None,
    )
    agent = Agent(bridge, collector, interval=args.interval, default_mode=args.default_mode,
                  default_theme=args.default_theme)
    bridge.set_message_handler(agent.handle_pico_message)

    api.bridge = bridge
    api.agent = agent

    agent.start()  # connects (and reconnects) to the Pico by itself
    try:
        uvicorn.run(api.app, host=args.host, port=args.api_port)
    finally:
        agent.stop()
        bridge.disconnect()


if __name__ == "__main__":
    main()
