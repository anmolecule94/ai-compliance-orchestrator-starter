from datetime import datetime
from typing import Dict, Any, List
from motor.motor_asyncio import AsyncIOMotorClient
import os

# --------------------
# MongoDB connection
# --------------------
MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
DB_NAME = os.environ.get("MONGODB_DB", "compliance")

_client = AsyncIOMotorClient(MONGODB_URI)
_db = _client[DB_NAME]

# --------------------
# Save a session event
# --------------------
async def save_session_event(session_id: str, event_type: str, data: Dict[str, Any]):
    doc = {
        "session_id": session_id,
        "event_type": event_type,
        "data": data,
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    await _db.session_events.insert_one(doc)

# --------------------
# Retrieve session history
# --------------------
async def get_session_history(session_id: str) -> List[Dict[str, Any]]:
    cursor = _db.session_events.find({"session_id": session_id}).sort("timestamp", 1)
    return [doc async for doc in cursor]

# --------------------
# Persist DAG definition
# --------------------
async def persist_dag(session_id: str, dag: Dict[str, Any]):
    await _db.session_dags.update_one(
        {"session_id": session_id},
        {"$set": {"dag": dag, "updated_at": datetime.utcnow().isoformat() + "Z"}},
        upsert=True
    )
