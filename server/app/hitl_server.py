import asyncio
import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List
from importlib import import_module

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import uvicorn

from server.app.memory import save_session_event, get_session_history

try:
    from bson import ObjectId
except ImportError:
    ObjectId = str  # fallback if bson not available

app = FastAPI()

# --------------------
# In-memory state
# --------------------
connections: Dict[str, WebSocket] = {}               # session_id -> WebSocket
pending_responses: Dict[str, asyncio.Future] = {}    # request_id -> Future
jobs: Dict[str, asyncio.Task] = {}                   # job_id -> asyncio.Task
results: Dict[str, Dict[str, Any]] = {}              # job_id -> final JSON

# --------------------
# Pydantic models
# --------------------
class HitlRequest(BaseModel):
    session_id: str
    type: str  # clarification | approval | upload_request
    prompt: str
    required_artifact: Optional[str] = None
    timeout_seconds: int = 30

class AskRequest(BaseModel):
    session_id: str
    question: str
    attachments: Optional[List[str]] = None  # filenames or URLs

# --------------------
# WebSocket endpoint
# --------------------
@app.websocket("/connect")
async def ws_connect(ws: WebSocket):
    await ws.accept()
    try:
        hello_text = await asyncio.wait_for(ws.receive_text(), timeout=5)
        hello = json.loads(hello_text)
        session_id = hello.get("session_id")
        if not session_id:
            await ws.close(code=1008)
            return
    except Exception:
        await ws.close(code=1008)
        return

    connections[session_id] = ws
    print(f"[HITL] Client connected: session_id={session_id}")

    try:
        while True:
            text = await ws.receive_text()
            msg = json.loads(text)
            if msg.get("type") == "hitl_response":
                request_id = msg.get("request_id")
                future = pending_responses.pop(request_id, None)
                if future and not future.done():
                    future.set_result(msg.get("response"))
            else:
                print("[HITL] Received non-response:", msg)
    except WebSocketDisconnect:
        print(f"[HITL] Client disconnected: {session_id}")
    finally:
        connections.pop(session_id, None)

# --------------------
# HITL Request endpoint (server -> client)
# --------------------
@app.post("/hitl/request")
async def create_hitl_request(req: HitlRequest):
    session_ws = connections.get(req.session_id)
    if not session_ws:
        raise HTTPException(status_code=404, detail="No client connected for this session_id")

    request_id = str(uuid.uuid4())
    payload = {
        "type": "hitl_request",
        "request_id": request_id,
        "payload": {
            "session_id": req.session_id,
            "type": req.type,
            "prompt": req.prompt,
            "required_artifact": req.required_artifact,
        }
    }

    loop = asyncio.get_event_loop()
    fut = loop.create_future()
    pending_responses[request_id] = fut

    await session_ws.send_text(json.dumps(payload))
    await save_session_event(
        req.session_id,
        "hitl_request_sent",
        {"payload": payload, "ts": datetime.utcnow().isoformat() + "Z"}
    )

    try:
        response = await asyncio.wait_for(fut, timeout=req.timeout_seconds)
        await save_session_event(
            req.session_id,
            "hitl_response_received",
            {"request_id": request_id, "response": response, "ts": datetime.utcnow().isoformat() + "Z"}
        )
        return JSONResponse({"request_id": request_id, "response": response})
    except asyncio.TimeoutError:
        pending_responses.pop(request_id, None)
        await save_session_event(
            req.session_id,
            "hitl_response_timeout",
            {"request_id": request_id, "ts": datetime.utcnow().isoformat() + "Z"}
        )
        return JSONResponse({"request_id": request_id, "response": None, "status": "timeout"}, status_code=504)

# --------------------
# Job submission: /ask  (launch the DAG workflow)
# --------------------
@app.post("/ask")
async def ask_question(req: AskRequest):
    # Lazy import to AVOID circular import with dag_demo (which imports emit_progress)
    run_dag = getattr(import_module("server.app.dag_demo"), "run_dag")

    job_id = str(uuid.uuid4())
    task = asyncio.create_task(run_dag(job_id, req.session_id, req.question, req.attachments, results))
    jobs[job_id] = task

    # record submission
    await save_session_event(
        req.session_id,
        "job_submitted",
        {"job_id": job_id, "question": req.question, "attachments": req.attachments or [], "ts": datetime.utcnow().isoformat() + "Z"}
    )
    return {"job_id": job_id, "status": "submitted"}

# --------------------
# Result retrieval: /result
# --------------------
@app.get("/result")
async def get_result(job_id: str, include_history: bool = False):
    if job_id in results:
        final = results[job_id]
        if include_history:
            session_id = final.get("session_id", "")
            events = await get_session_history(session_id) if session_id else []
            # convert to JSON-safe
            safe_events = []
            for ev in events:
                safe = {}
                for k, v in ev.items():
                    if isinstance(v, ObjectId):
                        safe[k] = str(v)
                    elif isinstance(v, datetime):
                        safe[k] = v.isoformat() + "Z"
                    else:
                        safe[k] = v
                safe_events.append(safe)
            return {"status": "completed", "final_result": final, "history": safe_events}
        return {"status": "completed", "result": final}
    elif job_id in jobs:
        return {"status": "pending"}
    else:
        raise HTTPException(status_code=404, detail="Unknown job_id")

# --------------------
# REST endpoint: /history (unchanged)
# --------------------
@app.get("/history")
async def history(session_id: str):
    events = await get_session_history(session_id)
    safe_events = []
    for ev in events:
        safe = {}
        for k, v in ev.items():
            if isinstance(v, ObjectId):
                safe[k] = str(v)
            elif isinstance(v, datetime):
                safe[k] = v.isoformat() + "Z"
            else:
                safe[k] = v
        safe_events.append(safe)

    return JSONResponse({"session_id": session_id, "events": safe_events})

# --------------------
# Progress updates (used by dag_demo)
# --------------------
async def emit_progress(session_id: str, stage: str, status: str, meta: Optional[Dict[str, Any]] = None):
    ws = connections.get(session_id)
    event = {
        "stage": stage,
        "status": status,
        "meta": meta or {},
        "ts": datetime.utcnow().isoformat() + "Z"
    }

    if ws:
        try:
            await ws.send_text(json.dumps({"type": "progress_update", "payload": event}))
        except Exception as e:
            print(f"[HITL] Failed to send progress to {session_id}: {e}")
            connections.pop(session_id, None)

    await save_session_event(session_id, "progress", event)

# --------------------
# Root and health endpoints
# --------------------
@app.get("/")
async def root():
    return {"message": "HITL Server Running ✅", "docs": "/docs"}

@app.get("/health")
async def health():
    return {"status": "ok", "ts": datetime.utcnow().isoformat() + "Z"}

# --------------------
# Run server
# --------------------
if __name__ == "__main__":
    uvicorn.run("server.app.hitl_server:app", host="127.0.0.1", port=9000, reload=False)
