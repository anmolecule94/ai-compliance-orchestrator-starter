import os, uuid, re
from pathlib import Path
from pdfminer.high_level import extract_text
from PIL import Image
import pytesseract
from server.app.vectorstore import ensure_collection, upsert

DATA_DIR = Path("data")
ensure_collection()

def chunk_text(text: str, size=800, overlap=100):
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i:i+size])
        if chunk.strip():
            chunks.append(chunk)
        i += (size - overlap)
    return chunks

def process_pdf(fp: Path, doc_id: str):
    text = extract_text(str(fp)) or ""
    return chunk_text(text)

def process_image(fp: Path, doc_id: str):
    img = Image.open(fp)
    text = pytesseract.image_to_string(img)
    return chunk_text(text)

def index_folder(folder: Path):
    for fp in folder.glob("**/*"):
        if fp.is_dir(): continue
        doc_id = f"{folder.name}/{fp.name}"
        try:
            if fp.suffix.lower() in [".pdf"]:
                chunks = process_pdf(fp, doc_id)
            elif fp.suffix.lower() in [".png", ".jpg", ".jpeg", ".webp"]:
                chunks = process_image(fp, doc_id)
            else:
                # Plain text fallback
                text = fp.read_text(errors="ignore")
                chunks = chunk_text(text)
        except Exception as e:
            print("Skip", fp, e)
            continue
        points = []
        for i, c in enumerate(chunks):
            points.append({
                "id": int(uuid.uuid4().int % 10**12),
                "text": c,
                "payload": {"doc_id": doc_id, "text": c},
            })
        print(f"Upserting {len(points)} chunks from {fp}")
        upsert(points)

if __name__ == "__main__":
    for sub in ["policies", "specs", "images", "code"]:
        index_folder(DATA_DIR / sub)
    print("Done.")
