import asyncio, os, json, uuid, orjson
from datetime import datetime
from typing import Dict, Any
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from .schemas import FinalDecision
from .db import db, redis
from .agents import policy_retriever, evidence_collector, vision_ocr, code_scanner, risk_scorer, red_team_critic, aggregator
from .vectorstore import ensure_collection
from dotenv import load_dotenv

load_dotenv()
app = FastAPI(title="AI Compliance & Risk Orchestrator")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# In-memory WS connections by session
connections: Dict[str, WebSocket] = {}

class AskPayload(BaseModel):
    session_id: str
    question: str

def dumps(obj: Any) -> str:
    return orjson.dumps(obj).decode()

async def send_progress(session_id: str, event: str, meta: Dict[str, Any] | None = None):
    ws = connections.get(session_id)
    if ws:
        await ws.send_text(dumps({"type": "progress_update", "stage": event, "meta": meta or {}}))

@app.on_event("startup")
async def on_start():
    ensure_collection()

@app.websocket("/connect")
async def connect(ws: WebSocket, session_id: str):
    await ws.accept()
    connections[session_id] = ws
    await ws.send_text(dumps({"type": "connected", "session_id": session_id}))
    try:
        while True:
            _ = await ws.receive_text()  # client may send keepalives/acks
    except WebSocketDisconnect:
        connections.pop(session_id, None)

@app.post("/ask")
async def ask(payload: AskPayload, bg: BackgroundTasks):
    job_id = str(uuid.uuid4())
    await db.jobs.insert_one({"_id": job_id, "session_id": payload.session_id, "question": payload.question, "status": "queued", "created_at": datetime.utcnow()})
    bg.add_task(run_workflow, job_id, payload.session_id, payload.question)
    return {"job_id": job_id}

@app.get("/result")
async def result(job_id: str):
    job = await db.jobs.find_one({"_id": job_id})
    if not job:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return {"status": job.get("status"), "result": job.get("result")}

@app.post("/hitl")
async def hitl(payload: Dict[str, Any]):
    # For REST fallback to handle human replies
    await db.hitl.insert_one({**payload, "received_at": datetime.utcnow()})
    return {"ok": True}

@app.get("/history")
async def history(session_id: str):
    logs = db.logs.find({"session_id": session_id}).sort("ts", 1)
    return [ {k: v for k, v in doc.items() if k != "_id"} async for doc in logs ]

async def run_workflow(job_id: str, session_id: str, question: str):
    await db.jobs.update_one({"_id": job_id}, {"$set": {"status": "running"}})
    await send_progress(session_id, "planner_started", {"job_id": job_id})

    try:
        # Parallel collectors
        await send_progress(session_id, "collectors_started")
        pr_task = asyncio.create_task(policy_retriever.run(question))
        ev_task = asyncio.create_task(evidence_collector.run(question))
        ocr_task = asyncio.create_task(vision_ocr.run(question))
        cs_task = asyncio.create_task(code_scanner.run(question))

        pr, ev, ocr, cs = await asyncio.gather(pr_task, ev_task, ocr_task, cs_task, return_exceptions=False)
        collectors = {"policy_retriever": pr, "evidence_collector": ev, "vision_ocr": ocr, "code_scanner": cs}
        await send_progress(session_id, "parallel_merge", {"collectors": list(collectors.keys())})

        # Risk scorer
        risk = await risk_scorer.run(collectors)
        await send_progress(session_id, "risk_scored", {"risk": risk})

        # Red-team critic
        critic = await red_team_critic.run(collectors, risk)
        await send_progress(session_id, "critic_flags", {"flags": critic.get("flags", [])})

        # (Optional) HITL example if gaps exist
        if critic.get("flags"):
            req = {
                "type": "hitl_request", "session_id": session_id, "request_id": str(uuid.uuid4()),
                "prompt": "Please provide: " + "; ".join(critic["flags"]), "required_artifact": "text"
            }
            ws = connections.get(session_id)
            if ws:
                await ws.send_text(dumps(req))
                # In a real app, waits for hitl_response via WS handler; here we continue.
                await send_progress(session_id, "awaiting_human")

        # Final aggregator
        final: FinalDecision = await aggregator.run(collectors, risk, critic)
        result = final.model_dump()
        await db.jobs.update_one({"_id": job_id}, {"$set": {"status": "done", "result": result}})
        await send_progress(session_id, "finalized", {"decision": result.get("decision")})
    except Exception as e:
        await db.jobs.update_one({"_id": job_id}, {"$set": {"status": "error", "error": str(e)}})
        await send_progress(session_id, "error", {"message": str(e)})
