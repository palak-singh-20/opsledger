from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Any

from .db import init_db, fetch_all_orders, fetch_recent_refunds
from .agent import run_agent_turn, execute_approved_refund

app = FastAPI(title="OpsLedger")
init_db()


class ChatRequest(BaseModel):
    message: str
    session_state: dict[str, Any] = {}
    chaos_mode: bool = False


class ApproveRequest(BaseModel):
    action: dict[str, Any]
    chaos_mode: bool = False


@app.get("/api/state")
def get_state():
    return {
        "orders": fetch_all_orders(),
        "refunds": fetch_recent_refunds(),
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    return run_agent_turn(req.message, req.session_state, req.chaos_mode)


@app.post("/api/approve")
def approve(req: ApproveRequest):
    result = execute_approved_refund(req.action, req.chaos_mode)
    return {
        "result": result,
        "orders": fetch_all_orders(),
        "refunds": fetch_recent_refunds(),
    }


@app.post("/api/reset")
def reset():
    init_db(reset=True)
    return {"status": "reset", "orders": fetch_all_orders(), "refunds": []}


@app.get("/")
def index():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")
