🧪 Testing Guide – AI Compliance & Risk Orchestrator

This document explains how to run and test the HITL + DAG orchestrator.

1. Start Services
a. Start MongoDB

If running locally:

docker run -d --name mongo -p 27017:27017 mongo:6

b. (Optional) Start Qdrant for policy vector search
docker run -d --name qdrant -p 6333:6333 qdrant/qdrant


⚠️ If you don’t preload the compliance_policies collection, policy retriever will return the “collection doesn’t exist” error but the pipeline will still complete.

2. Run the HITL Server
cd ai-compliance-orchestrator-starter
.venv\Scripts\activate  # Windows
python -m server.app.hitl_server


✅ You should see:

INFO:     Started server process [...]
INFO:     Application startup complete.

3. (Optional) Connect a HITL Client

To manually answer clarifications via WebSocket, run:

python server/app/memory.py --session-id session_123


When a clarification request appears, you can type a response (yes, no, MFA via OTP, etc.) or just let it timeout.

4. Submit a Compliance Question

In PowerShell, run:

Invoke-RestMethod -Uri "http://127.0.0.1:9000/ask" `
  -Method POST `
  -Headers @{ "Content-Type" = "application/json" } `
  -Body '{"session_id":"session_123","question":"Does mobile login meet MFA requirements?"}'


✅ Expected output:

job_id                               status
------                               ------
69ea2070-xxxx-xxxx-xxxx-f1af9022bdcb submitted

5. Fetch Final Result

Poll the /result endpoint with the returned job_id:

Invoke-RestMethod -Uri "http://127.0.0.1:9000/result?job_id=69ea2070-xxxx"


✅ Expected output (JSON):

{
  "status": "completed",
  "result": {
    "decision": "insufficient_evidence",
    "confidence": 0.75,
    "risk_score": 0.53,
    "rationale": "Missing MFA details - human clarifications required.",
    "citations": [
      {
        "doc_id": "doc_1",
        "chunk_id": "chunk_1",
        "snippet": "policy_error: Collection `compliance_policies` doesn't exist!"
      }
    ],
    "open_questions": [
      "Clarify which MFA method is used in mobile login?"
    ],
    "human_interactions": [
      {
        "timestamp": "2025-08-31T12:54:04.149245Z",
        "type": "clarification",
        "prompt": "Clarify which MFA method is used in mobile login?",
        "response": "",
        "status": "timeout"
      }
    ],
    "session_id": "session_123",
    "ts": "2025-08-31T12:54:04.151763Z"
  }
}

6. Check History

All progress + events are logged in MongoDB.
To retrieve via API:

Invoke-RestMethod "http://127.0.0.1:9000/history?session_id=session_123"


✅ You’ll see a chronological list of all progress, HITL interactions, and the final decision.

7. (Optional) Run DAG Demo Directly

Instead of /ask, you can run the DAG orchestrator standalone:

python server/app/dag_demo.py


✅ Expected output includes parallel collector logs and a 🎉 FINAL OUTPUT JSON printout.

✅ Submission Checklist

 HITL server running at 127.0.0.1:9000

 /ask → returns job_id

 /result → returns final decision JSON

 MongoDB stores events (session_events, session_dags)

 (Optional) WebSocket client can respond to HITL requests