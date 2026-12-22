"""
HTTP API skeleton — receives requests from a web framework and forwards
commands to the Pico via SerialBridge.

Run with:  uvicorn api:app --host 0.0.0.0 --port 8000
"""

import os

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from typing import List, Literal, Optional

import auth as authmod
from agent import Agent
from net_bridge import LinkGroup
from screen import ScreenBusy, ScreenError
from store import DeviceStore, SettingsStore
from wifi_state import ScanBusy, ScanError

# The interactive docs are off unless API_DOCS=1 (they list every route to anyone who can reach us)
_docs = os.getenv("API_DOCS") == "1"
app = FastAPI(title="Pico AI Assistant Service",
              docs_url="/docs" if _docs else None, redoc_url=None,
              openapi_url="/openapi.json" if _docs else None)

# Shared bridge instance (initialised in main.py)
bridge: Optional[LinkGroup] = None
# Monitoring agent (initialised in main.py)
agent: Optional[Agent] = None
# WiFi listener settings (initialised in main.py); the token is never returned by any route
net_token: str = ""
net_port: Optional[int] = None
lan_host: str = ""                   # our LAN address, offered to the app as the default for POST /wifi
# Auth + persistent state (initialised in main.py)
auth: Optional[authmod.Auth] = None
pairing = authmod.Pairing()
devices: Optional[DeviceStore] = None
settings_store: Optional[SettingsStore] = None
public_url: str = ""                 # what the app should use to reach us (goes into the QR)
qr_on_pico: bool = False             # show the pairing QR on the Pico screen (needs QR firmware)

# Everything except /health and /pair/redeem sits behind X-API-Key
protected = APIRouter(dependencies=[Depends(authmod.make_dependency(lambda: auth))])


# ------------------------------------------------------------------
# Request schemas
# ------------------------------------------------------------------

class TalkRequest(BaseModel):
    text: str

class HappyRequest(BaseModel):
    text: str

class ModeRequest(BaseModel):
    mode: Literal["eyes", "monitor"]

class WifiRequest(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field(default="", max_length=63)
    host: str = Field(min_length=1, max_length=63,
                      description="Address of THIS server as the Pico sees it on the LAN")
    port: Optional[int] = Field(default=None, ge=1, le=65535)

class ThemeRequest(BaseModel):
    theme: Literal["minimal", "gauge"]

class PageRequest(BaseModel):
    page: int = Field(ge=0, le=2)


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------

@app.get("/health")
def health():
    connected = bridge is not None and bridge.is_connected
    return {"status": "ok", "pico_connected": connected}


@protected.get("/stats")
def stats():
    """Latest server metrics collected by the agent."""
    latest = agent.latest if agent else None
    if latest is None:
        raise HTTPException(503, "No stats collected yet")
    return latest.as_dict()


@protected.get("/alerts")
def alerts():
    """Active alerts, thresholds and watcher status."""
    if not agent:
        raise HTTPException(503, "Agent not initialised")
    return agent.alert_state()


@protected.post("/mode")
def mode(req: ModeRequest):
    """Switch the Pico display between the eyes face and the monitor."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_mode(req.mode):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"MODE {req.mode.upper()}"}


@protected.post("/page")
def page(req: PageRequest):
    """Select the monitor page (0 overview, 1 load graphs, 2 thermal)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_page(req.page):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"PAGE {req.page}"}


@protected.get("/screen")
def screen():
    """What the Pico display shows right now, as a PNG."""
    if not bridge or not agent:
        raise HTTPException(503, "Bridge not initialised")
    try:
        png = agent.screen.grab(bridge.cmd_screen)
    except ScreenBusy as e:
        raise HTTPException(409, str(e))
    except ScreenError as e:
        raise HTTPException(503, str(e))
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@protected.get("/net")
def net():
    """WiFi link state. Never returns the token or WiFi password."""
    link_net = getattr(bridge, "net", None)
    usb = bool(bridge and getattr(bridge, "serial", bridge).is_connected)
    wifi_up = bool(link_net and link_net.is_connected)
    state = agent.wifi.state if agent else None
    if wifi_up and not usb:
        state = "online"                    # state lines only arrive over USB
    return {
        "wifi_enabled": net_port is not None,
        "port": net_port,
        "usb_connected": usb,
        "wifi_connected": wifi_up,
        "active_link": "usb" if usb else "wifi" if wifi_up else None,
        "wifi_state": state,
        "wifi_error": agent.wifi.error if agent and state != "online" else None,
        "server_host": lan_host or None,
        "pico_status": agent.pico_net if agent else None,
    }


@protected.post("/wifi/scan")
def wifi_scan():
    """Networks the Pico itself can see (2.4 GHz), strongest first. Takes a few seconds."""
    if not bridge or not agent:
        raise HTTPException(503, "Bridge not initialised")
    try:
        return {"networks": agent.wifi.scan(bridge.cmd_wifi_scan)}
    except ScanBusy as e:
        raise HTTPException(409, str(e))
    except ScanError as e:
        raise HTTPException(503, str(e))


@protected.post("/wifi")
def wifi(req: WifiRequest):
    """Store WiFi + server address on the Pico (the server adds its own token)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not net_token or net_port is None:
        raise HTTPException(409, "WiFi is disabled: start the service with PICO_TOKEN set")
    port = req.port or net_port
    if agent:
        agent.wifi.expect_connect()
    if not bridge.cmd_wifi_config(req.ssid, req.password, req.host, port, net_token):
        if agent:
            agent.wifi.state = None
        raise HTTPException(503, "Failed to send config to Pico (not connected, or bad characters)")
    return {"sent": "WIFICFG", "ssid": req.ssid, "host": req.host, "port": port}


@protected.post("/wifi/clear")
def wifi_clear():
    """Erase the WiFi settings stored on the Pico."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_wifi_clear():
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "WIFICLEAR"}


@protected.post("/theme")
def theme(req: ThemeRequest):
    """Select the monitor look: minimal (big thin numbers) or gauge (ring dashboard)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_theme(req.theme):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"THEME {req.theme.upper()}"}


@protected.post("/talk")
def talk(req: TalkRequest):
    """Trigger the talking animation with custom text."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_talk(req.text)
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"TALK {req.text}"}


@protected.post("/love")
def love():
    """Trigger the shy/love animation."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_love()
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "LOVE"}


@protected.post("/happy")
def happy(req: HappyRequest):
    """Trigger the happy animation with scrolling text."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_happy(req.text)
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"HAPPY {req.text}"}


@protected.post("/idle")
def idle():
    """Return the face to idle state."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_idle()
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "IDLE"}


# ------------------------------------------------------------------
# Pairing, devices, settings
# ------------------------------------------------------------------

class PairStartRequest(BaseModel):
    url: Optional[str] = Field(default=None, max_length=200,
                               description="Override the address put into the QR (default PUBLIC_URL)")

class PairRedeemRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(default="device", max_length=40)

class SettingsPatch(BaseModel):
    alert_cpu: Optional[int] = Field(default=None, ge=0, le=100)
    alert_mem: Optional[int] = Field(default=None, ge=0, le=100)
    alert_disk: Optional[int] = Field(default=None, ge=0, le=100)
    alert_temp: Optional[int] = Field(default=None, ge=0, le=150)
    alert_sustain: Optional[int] = Field(default=None, ge=1, le=60)
    rotate_seconds: Optional[int] = Field(default=None, ge=0, le=3600)
    default_mode: Optional[Literal["", "eyes", "monitor"]] = None
    default_theme: Optional[Literal["", "minimal", "gauge"]] = None
    eyes_style: Optional[Literal["", "original", "round", "oval", "cat", "buddy"]] = None
    alert_action: Optional[Literal["monitor", "face"]] = None
    watch_docker: Optional[List[str]] = Field(default=None, max_length=32)
    watch_systemd: Optional[List[str]] = Field(default=None, max_length=32)


_NAME_OK = __import__("re").compile(r"^[A-Za-z0-9_.@:-]{1,64}$")


@protected.post("/pair/start")
def pair_start(req: PairStartRequest):
    """Begin pairing: mint a one-time code and show it as a QR."""
    url = req.url or public_url
    if not url.startswith(("http://", "https://")):
        raise HTTPException(409, "Set PUBLIC_URL (e.g. https://pico.example.com) or pass url")
    code = pairing.start()
    uri = authmod.pair_uri(url, code)
    on_pico = bool(qr_on_pico and bridge and bridge.cmd_qr(uri, int(pairing.ttl)))
    return {"uri": uri, "expires_in": int(pairing.ttl), "shown_on_pico": on_pico,
            "qr": authmod.qr_text(uri)}


@protected.post("/pair/cancel")
def pair_cancel():
    pairing.cancel()
    if qr_on_pico and bridge:
        bridge.cmd_qr_off()
    return {"cancelled": True}


@app.post("/pair/redeem")
def pair_redeem(req: PairRedeemRequest):
    """Trade the scanned one-time code for this app's own token. No auth: the code is the credential."""
    if devices is None or not pairing.redeem(req.code):
        raise HTTPException(403, "invalid or expired pairing code")
    dev_id, token = devices.add(req.name)
    if qr_on_pico and bridge:
        bridge.cmd_qr_off()
    return {"device_id": dev_id, "token": token}


@protected.get("/devices")
def list_devices():
    return {"devices": devices.list() if devices else []}


@protected.delete("/devices/{dev_id}")
def revoke_device(dev_id: str):
    if not devices or not devices.revoke(dev_id):
        raise HTTPException(404, "no such device")
    return {"revoked": dev_id}


@protected.get("/settings")
def get_settings():
    if not settings_store:
        raise HTTPException(503, "Settings not initialised")
    return settings_store.get().as_dict()


@protected.patch("/settings")
def patch_settings(req: SettingsPatch):
    """Change settings at runtime; saved across restarts and applied immediately."""
    if not settings_store or not agent:
        raise HTTPException(503, "Settings not initialised")
    changes = req.model_dump(exclude_none=True)
    for key in ("watch_docker", "watch_systemd"):
        names = changes.get(key)
        if names is not None and not all(_NAME_OK.match(n) for n in names):
            raise HTTPException(422, f"{key}: names may only contain letters, digits and _ . @ : -")
    new = settings_store.update(changes)
    agent.apply_settings(new)
    return new.as_dict()


app.include_router(protected)
