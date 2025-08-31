from pydantic import BaseModel, Field
from typing import List, Literal
from datetime import datetime

Decision = Literal["compliant", "non_compliant", "insufficient_evidence"]

class Citation(BaseModel):
    doc_id: str
    chunk_id: str
    snippet: str

class HumanInteraction(BaseModel):
    timestamp: datetime
    type: Literal["clarification", "approval", "upload_request"]
    prompt: str
    response: str
    status: Literal["approved", "denied", "provided", "timeout"]

class FinalDecision(BaseModel):
    decision: Decision
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: float = Field(ge=0.0, le=1.0)
    rationale: str
    citations: List[Citation]
    open_questions: List[str] = []
    human_interactions: List[HumanInteraction] = []
