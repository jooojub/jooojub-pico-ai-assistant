"""
HTTP API skeleton — receives requests from a web framework and forwards
commands to the Pico via SerialBridge.

Run with:  uvicorn api:app --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Literal, Optional

from agent import Agent
from serial_bridge import SerialBridge

app = FastAPI(title="Pico AI Assistant Service")

# Shared bridge instance (initialised in main.py)
bridge: Optional[SerialBridge] = None
# Monitoring agent (initialised in main.py)
agent: Optional[Agent] = None


# ------------------------------------------------------------------
# Request schemas
# ------------------------------------------------------------------

class TalkRequest(BaseModel):
    text: str

class HappyRequest(BaseModel):
    text: str

class ModeRequest(BaseModel):
    mode: Literal["eyes", "monitor"]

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
