import os
from typing import List, Dict, Any
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from sentence_transformers import SentenceTransformer

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
#EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
EMBED_MODEL = "all-MiniLM-L6-v2"
COLLECTION = "policies"

_client = QdrantClient(url=QDRANT_URL)
#_model = SentenceTransformer(EMBED_MODEL)
_model = SentenceTransformer(EMBED_MODEL, trust_remote_code=True)

def ensure_collection():
    dim = _model.get_sentence_embedding_dimension()
    _client.recreate_collection(
        collection_name=COLLECTION,
        vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
    )

def embed(texts: List[str]):
    return _model.encode(texts, normalize_embeddings=True).tolist()

def upsert(chunks: List[Dict[str, Any]]):
    # chunks: [{id, text, payload}]
    vectors = embed([c["text"] for c in chunks])
    points = [
        qm.PointStruct(id=c["id"], vector=vectors[i], payload=c["payload"])
        for i, c in enumerate(chunks)
    ]
    _client.upsert(collection_name=COLLECTION, points=points)

def search(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    v = embed([query])[0]
    res = _client.search(collection_name=COLLECTION, query_vector=v, limit=top_k)
    return [
        {
            "doc_id": r.payload.get("doc_id", ""),
            "chunk_id": str(r.id),
            "text": r.payload.get("text", ""),
            "score": r.score,
        }
        for r in res
    ]
