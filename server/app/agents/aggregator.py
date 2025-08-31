from typing import Dict, Any, List
from ..schemas import FinalDecision, Citation

async def run(collector_outputs: Dict[str, Any], risk: Dict[str, Any], critic: Dict[str, Any]) -> FinalDecision:
    citations: List[Citation] = []
    for c in collector_outputs.get("policy_retriever", {}).get("citations", []):
        citations.append(Citation(doc_id=c["doc_id"], chunk_id=c["chunk_id"], snippet=c["snippet"]))  # type: ignore

    decision = "insufficient_evidence"
    if citations:
        decision = "compliant"

    rationale = "Initial aggregation based on retrieved policies. Placeholder logic."
    open_qs = critic.get("flags", [])

    return FinalDecision(
        decision=decision, confidence=0.55, risk_score=risk.get("risk_score", 0.5),
        rationale=rationale, citations=citations, open_questions=open_qs, human_interactions=[]
    )
