from typing import Dict, Any
# Combine signals into a risk score in [0,1]
async def run(collector_outputs: Dict[str, Any]) -> Dict[str, Any]:
    # Naive placeholder: lower risk if we have any citations
    citations = collector_outputs.get("policy_retriever", {}).get("citations", [])
    score = 0.7
    if citations:
        score = 0.3
    return {"type": "risk_scorer", "risk_score": score}
