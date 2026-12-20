"""
HTTP API skeleton — receives requests from a web framework and forwards
commands to the Pico via SerialBridge.

Run with:  uvicorn api:app --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Literal, Optional

from agent import Agent
from net_bridge import LinkGroup

app = FastAPI(title="Pico AI Assistant Service")

# Shared bridge instance (initialised in main.py)
bridge: Optional[LinkGroup] = None
# Monitoring agent (initialised in main.py)
agent: Optional[Agent] = None
# WiFi listener settings (initialised in main.py); the token is never returned by any route
net_token: str = ""
net_port: Optional[int] = None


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


@app.get("/stats")
def stats():
    """Latest server metrics collected by the agent."""
    latest = agent.latest if agent else None
    if latest is None:
        raise HTTPException(503, "No stats collected yet")
    return latest.as_dict()


@app.get("/alerts")
def alerts():
    """Active alerts, thresholds and watcher status."""
    if not agent:
        raise HTTPException(503, "Agent not initialised")
    return agent.alert_state()


@app.post("/mode")
def mode(req: ModeRequest):
    """Switch the Pico display between the eyes face and the monitor."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_mode(req.mode):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"MODE {req.mode.upper()}"}


@app.post("/page")
def page(req: PageRequest):
    """Select the monitor page (0 overview, 1 load graphs, 2 thermal)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_page(req.page):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"PAGE {req.page}"}


@app.get("/net")
def net():
    """WiFi link state. Never returns the token or WiFi password."""
    link_net = getattr(bridge, "net", None)
    return {
        "wifi_enabled": net_port is not None,
        "port": net_port,
        "usb_connected": bool(bridge and getattr(bridge, "serial", bridge).is_connected),
        "wifi_connected": bool(link_net and link_net.is_connected),
        "pico_status": agent.pico_net if agent else None,
    }


@app.post("/wifi")
def wifi(req: WifiRequest):
    """Store WiFi + server address on the Pico (the server adds its own token)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not net_token or net_port is None:
        raise HTTPException(409, "WiFi is disabled: start the service with PICO_TOKEN set")
    port = req.port or net_port
    if not bridge.cmd_wifi_config(req.ssid, req.password, req.host, port, net_token):
        raise HTTPException(503, "Failed to send config to Pico (not connected, or bad characters)")
    return {"sent": "WIFICFG", "ssid": req.ssid, "host": req.host, "port": port}


@app.post("/wifi/clear")
def wifi_clear():
    """Erase the WiFi settings stored on the Pico."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_wifi_clear():
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "WIFICLEAR"}


@app.post("/theme")
def theme(req: ThemeRequest):
    """Select the monitor look: minimal (big thin numbers) or gauge (ring dashboard)."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    if not bridge.cmd_theme(req.theme):
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"THEME {req.theme.upper()}"}


@app.post("/talk")
def talk(req: TalkRequest):
    """Trigger the talking animation with custom text."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_talk(req.text)
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"TALK {req.text}"}


@app.post("/love")
def love():
    """Trigger the shy/love animation."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_love()
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "LOVE"}


@app.post("/happy")
def happy(req: HappyRequest):
    """Trigger the happy animation with scrolling text."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_happy(req.text)
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": f"HAPPY {req.text}"}


@app.post("/idle")
def idle():
    """Return the face to idle state."""
    if not bridge:
        raise HTTPException(503, "Bridge not initialised")
    ok = bridge.cmd_idle()
    if not ok:
        raise HTTPException(503, "Failed to send command to Pico")
    return {"sent": "IDLE"}
