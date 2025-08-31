# server/app/ingest.py

import os
from server.app.vectorstore import _client, _model

# Example compliance documents — replace with your real data
documents = [
    {"id": 1, "text": "All users must enable multi-factor authentication (MFA)."},
    {"id": 2, "text": "Passwords must be at least 12 characters long and include symbols."},
    {"id": 3, "text": "Data must be encrypted at rest and in transit."}
]

COLLECTION_NAME = "compliance_policies"

def create_collection():
    # Create collection if not exists
    if COLLECTION_NAME not in [c.name for c in _client.get_collections().collections]:
        _client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config={"size": _model.get_sentence_embedding_dimension(), "distance": "Cosine"}
        )
        print(f"✅ Collection '{COLLECTION_NAME}' created.")
    else:
        print(f"ℹ️ Collection '{COLLECTION_NAME}' already exists.")

def ingest_documents():
    points = []
    for doc in documents:
        embedding = _model.encode(doc["text"]).tolist()
        points.append(
            {
                "id": doc["id"],
                "vector": embedding,
                "payload": {"text": doc["text"]}
            }
        )
    _client.upsert(
        collection_name=COLLECTION_NAME,
        points=points
    )
    print(f"✅ Inserted {len(points)} documents into '{COLLECTION_NAME}'.")

if __name__ == "__main__":
    create_collection()
    ingest_documents()
