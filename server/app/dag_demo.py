import asyncio, json, os
from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, ValidationError
import httpx, random

from server.app.vectorstore import _client, _model
from server.app.cache import cache_once
from server.app.memory import save_session_event, persist_dag
from server.app.reliability import retry_async, CircuitBreaker
from server.app.hitl_server import emit_progress
from server.app.ocr import ocr_extract_text

HITL_SERVER = os.environ.get("HITL_SERVER", "http://127.0.0.1:9000")

class Citation(BaseModel):
    doc_id: str
    chunk_id: str
    snippet: str

class HumanInteraction(BaseModel):
    timestamp: str
    type: str
    prompt: str
    response: str
    status: str

class FinalOutput(BaseModel):
    decision: str
    confidence: float
    risk_score: float
    rationale: str
    citations: List[Citation]
    open_questions: List[str]
    human_interactions: List[HumanInteraction]

policy_breaker = CircuitBreaker()
evidence_breaker = CircuitBreaker()
vision_breaker = CircuitBreaker()
code_breaker = CircuitBreaker()

async def _policy_impl(query="MFA compliance"):
    qv = _model.encode(query).tolist()
    res = _client.query_points(collection_name="compliance_policies", query=qv, limit=2).points
    return [p.payload.get("text", "") for p in res] or ["No relevant policy found."]

async def policy_retriever(query="MFA compliance"):
    if not policy_breaker.allow():
        raise RuntimeError("policy circuit open")
    try:
        r = await retry_async(lambda: _policy_impl(query))
        policy_breaker.record_success()
        return r
    except Exception as e:
        policy_breaker.record_failure()
        return [f"policy_error: {str(e)}"]

async def _evidence_impl():
    await asyncio.sleep(0.1)
    return ["Evidence data ✅"]

async def evidence_collector():
    if not evidence_breaker.allow():
        raise RuntimeError("evidence circuit open")
    try:
        r = await retry_async(_evidence_impl)
        evidence_breaker.record_success()
        return r
    except Exception:
        evidence_breaker.record_failure()
        return ["evidence_error"]

async def _vision_impl():
    texts = await ocr_extract_text([])
    return texts or ["OCR text ✅"]

async def vision_agent():
    if not vision_breaker.allow():
        raise RuntimeError("vision circuit open")
    try:
        r = await retry_async(_vision_impl)
        vision_breaker.record_success()
        return r
    except Exception:
        vision_breaker.record_failure()
        return ["ocr_error"]

async def _code_impl():
    await asyncio.sleep(0.05)
    return ["Code scan ✅"]

async def code_scanner():
    if not code_breaker.allow():
        raise RuntimeError("code circuit open")
    try:
        r = await retry_async(_code_impl)
        code_breaker.record_success()
        return r
    except Exception:
        code_breaker.record_failure()
        return ["code_error"]

async def risk_scorer(results):
    await asyncio.sleep(0.05)
    score = {"risk_score": round(random.random(),2), "confidence": round(0.7+random.random()*0.3,2), "summary": results}
    return score

async def red_team_critic(score):
    await asyncio.sleep(0.02)
    joined = " ".join([str(x) for x in score["summary"]])
    open_q = []
    if "MFA" not in joined and "multi-factor" not in joined.lower():
        open_q.append("Clarify which MFA method is used in mobile login?")
    return {"open_questions": open_q}

async def request_human(session_id: str, prompt: str, type_: str="clarification", timeout_seconds: int=30):
    url = f"{HITL_SERVER}/hitl/request"
    payload = {"session_id": session_id, "type": type_, "prompt": prompt, "required_artifact": None, "timeout_seconds": timeout_seconds}
    async with httpx.AsyncClient() as client:
        try:
            r = await client.post(url, json=payload, timeout=timeout_seconds+5)
            if r.status_code == 200:
                return r.json().get("response")
            elif r.status_code == 504:
                return None
            else:
                r.raise_for_status()
        except Exception:
            return None

async def final_aggregator(score, critic, citations, human_interactions, session_id: str):
    citation_objs = [Citation(doc_id=f"doc_{i}", chunk_id=f"chunk_{i}", snippet=text) for i, text in enumerate(citations, start=1)]
    hi_objs = [HumanInteraction(**hi) for hi in human_interactions]
    out = FinalOutput(
        decision="compliant" if not critic["open_questions"] else "insufficient_evidence",
        confidence=score["confidence"],
        risk_score=score["risk_score"],
        rationale=("MFA requirements satisfied." if not critic["open_questions"] else "Missing MFA details - human clarifications required."),
        citations=citation_objs,
        open_questions=critic["open_questions"],
        human_interactions=hi_objs
    ).model_dump()
    # include session_id for convenient linkage from /result
    out["session_id"] = session_id
    return out

def build_dag():
    return {"version": "v1", "nodes": ["policy","evidence","vision","code","risk","critic","final"], "config": {"top_k": 2}}

# --------------------
# Orchestrator entrypoint used by /ask
# --------------------
async def run_dag(job_id: str, session_id: str, question: str, attachments: Optional[List[str]], results: Dict[str, Dict[str, Any]]):
    dag = build_dag()
    await persist_dag(session_id, dag)
    await emit_progress(session_id, "planner_started", "running", {"dag_version": dag["version"], "job_id": job_id})

    # Parallel collectors
    await emit_progress(session_id, "parallel_collectors", "running", {"question": question, "attachments": attachments or []})
    async def cached_call(key, fn, timeout=6.0):
        return await asyncio.wait_for(cache_once(key, fn), timeout=timeout)

    tasks = await asyncio.gather(
        cached_call(f"{session_id}_policy", lambda: policy_retriever(question)),
        cached_call(f"{session_id}_evidence", evidence_collector),
        cached_call(f"{session_id}_vision", vision_agent),
        cached_call(f"{session_id}_code", code_scanner),
        return_exceptions=True
    )
    labels = ["policy_hits","evidence","vision","code"]
    res_map = dict(zip(labels, tasks))
    errors = []
    for k, v in res_map.items():
        if isinstance(v, Exception):
            errors.append({k: str(v)})
            res_map[k] = []
    await save_session_event(session_id, "collectors_done", {"outputs": res_map, "errors": errors, "ts": datetime.utcnow().isoformat()+"Z"})
    await emit_progress(session_id, "parallel_merge", "completed", {"errors": errors})

    score = await risk_scorer([res_map["policy_hits"], res_map["evidence"], res_map["vision"], res_map["code"]])
    score["ts"] = datetime.utcnow().isoformat() + "Z"
    await save_session_event(session_id, "risk_scored", score)
    await emit_progress(session_id, "risk_scored", "completed", score)

    critic = await red_team_critic(score)
    critic["ts"] = datetime.utcnow().isoformat() + "Z"
    await save_session_event(session_id, "critic_flags", critic)
    await emit_progress(session_id, "critic_flags", "completed", critic)

    human_interactions = []
    for q in critic.get("open_questions", []):
        await emit_progress(session_id, "awaiting_human", "pending", {"question": q})
        response = await request_human(session_id, q, "clarification", 30)
        if response is None:
            status, resp_text = "timeout", ""
        elif response.strip().lower() in ["yes","approved","ok","y"]:
            status, resp_text = "approved", response
        elif response.strip().lower() in ["no","denied","n"]:
            status, resp_text = "denied", response
        else:
            status, resp_text = "provided", response
        hi = {"timestamp": datetime.utcnow().isoformat()+"Z", "type": "clarification", "prompt": q, "response": resp_text, "status": status}
        human_interactions.append(hi)
        await save_session_event(session_id, "human_interaction", hi)
        await emit_progress(session_id, "awaiting_human", status, hi)
        if status in ["approved","provided"] and "mfa" in resp_text.lower():
            critic["open_questions"] = []

    try:
        final = await final_aggregator(score, critic, res_map["policy_hits"], human_interactions, session_id)
        final["ts"] = datetime.utcnow().isoformat()+"Z"
        await save_session_event(session_id, "finalized", final)
        await emit_progress(session_id, "finalized", "completed", final)
        results[job_id] = final   # expose final to /result
        # (optional) also print for local debug
        print("\n🎉 FINAL OUTPUT:")
        print(json.dumps(final, indent=2))
    except ValidationError as e:
        await emit_progress(session_id, "finalized", "error", {"error": e.json()})
        results[job_id] = {"error": e.json(), "session_id": session_id}

# Local debug entrypoint (kept, but not used by the API)
if __name__ == "__main__":
    async def _debug():
        # minimal in-memory results sink
        r: Dict[str, Dict[str, Any]] = {}
        await run_dag("debug_job", "session_123", "Does mobile login use MFA?", None, r)
        print("DEBUG RESULT:", json.dumps(r.get("debug_job"), indent=2))
    asyncio.run(_debug())
