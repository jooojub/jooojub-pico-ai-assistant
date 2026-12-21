#!/usr/bin/env python3
"""
Helper for the WiFi link of a Pico W.

  python pico_setup.py token              # create PICO_TOKEN and ADMIN_KEY in service/.env (once)
  python pico_setup.py pair               # show a one-time QR for the Android app
  python pico_setup.py devices            # list paired apps  (revoke <id> removes one)
  python pico_setup.py wifi --ssid HOME   # store WiFi + server address on the Pico
  python pico_setup.py status             # link state as seen by the agent
  python pico_setup.py clear              # erase the settings stored on the Pico

`wifi` talks to the running agent (http://127.0.0.1:8000), which relays the
settings to the Pico over USB or an existing WiFi link. The WiFi password is
read from $PICO_WIFI_PASSWORD or prompted for; it is never printed or stored
on the server — only on the Pico's flash.
"""

import argparse
import getpass
import json
import os
import secrets
import socket
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(HERE, ".env")


def lan_ip() -> str:
    """The address of this machine on the interface that reaches the LAN."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))        # no packet is sent
        return s.getsockname()[0]
    finally:
        s.close()


def env_value(name: str) -> str:
    """$NAME, else NAME from service/.env."""
    if os.getenv(name):
        return os.environ[name]
    try:
        with open(ENV_FILE) as f:
            for line in f:
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip()
    except FileNotFoundError:
        pass
    return ""


def call(api: str, method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "X-API-Key": env_value("ADMIN_KEY")}
    req = urllib.request.Request(api + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        sys.exit(f"HTTP {e.code}: {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"Cannot reach the agent at {api}: {e.reason}")


def cmd_token(_args) -> None:
    lines = []
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            lines = f.read().splitlines()
    wrote = []
    for name, nbytes in (("PICO_TOKEN", 24), ("ADMIN_KEY", 32)):
        if not any(l.startswith(name + "=") and l.split("=", 1)[1] for l in lines):
            lines = [l for l in lines if not l.startswith(name + "=")]
            lines.append(f"{name}=" + secrets.token_urlsafe(nbytes))
            wrote.append(name)
    if not wrote:
        print(f"PICO_TOKEN and ADMIN_KEY already set in {ENV_FILE} (left unchanged).")
        return
    fd = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote new {', '.join(wrote)} to {ENV_FILE}.")
    print("Restart the agent to pick them up:  docker compose up -d")


def cmd_pair(args) -> None:
    res = call(args.api, "POST", "/pair/start", {"url": args.url} if args.url else {})
    if res.get("qr"):
        print(res["qr"])
    print(f"Scan with the app within {res['expires_in']} s."
          + ("  (Also shown on the Pico screen.)" if res.get("shown_on_pico") else ""))
    if not res.get("qr"):
        print("Install `segno` for a terminal QR (pip install segno); the app link is:")
    print(res["uri"])


def cmd_devices(args) -> None:
    for d in call(args.api, "GET", "/devices")["devices"]:
        print(f"{d['id']}  {d['name']}")


def cmd_revoke(args) -> None:
    call(args.api, "DELETE", f"/devices/{args.id}")
    print(f"Revoked {args.id}.")


def cmd_wifi(args) -> None:
    password = os.getenv("PICO_WIFI_PASSWORD")
    if password is None:
        password = getpass.getpass(f"WiFi password for '{args.ssid}' (empty = open network): ")
    host = args.host or lan_ip()
    body = {"ssid": args.ssid, "password": password, "host": host}
    if args.port:
        body["port"] = args.port
    res = call(args.api, "POST", "/wifi", body)
    print(f"Sent to the Pico: ssid={res['ssid']} server={res['host']}:{res['port']}")
    print("Watch it connect with:  python pico_setup.py status")


def cmd_status(args) -> None:
    print(json.dumps(call(args.api, "GET", "/net"), indent=2))


def cmd_clear(args) -> None:
    call(args.api, "POST", "/wifi/clear")
    print("Pico WiFi settings erased.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--api", default=os.getenv("PICO_API", "http://127.0.0.1:8000"))
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("token").set_defaults(fn=cmd_token)
    pr = sub.add_parser("pair")
    pr.add_argument("--url", help="app-facing address (default: PUBLIC_URL of the agent)")
    pr.set_defaults(fn=cmd_pair)
    sub.add_parser("devices").set_defaults(fn=cmd_devices)
    rv = sub.add_parser("revoke")
    rv.add_argument("id")
    rv.set_defaults(fn=cmd_revoke)
    w = sub.add_parser("wifi")
    w.add_argument("--ssid", required=True)
    w.add_argument("--host", help="this server's LAN address (default: auto-detect)")
    w.add_argument("--port", type=int)
    w.set_defaults(fn=cmd_wifi)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("clear").set_defaults(fn=cmd_clear)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
