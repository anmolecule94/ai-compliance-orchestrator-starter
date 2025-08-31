from typing import Dict, Any, List
from ..vectorstore import search

async def run(question: str) -> Dict[str, Any]:
    hits = search(question, top_k=5)
    citations = [
        {"doc_id": h["doc_id"], "chunk_id": h["chunk_id"], "snippet": h["text"][:300]}
        for h in hits
    ]
    return {"type": "policy_retriever", "citations": citations, "raw": hits}
