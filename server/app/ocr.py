# server/app/ocr.py
import asyncio
from typing import List
import os

async def ocr_extract_text(image_paths: List[str]) -> List[str]:
    """
    Try to use pytesseract if available. If not, return simple stubs.
    image_paths: list of filepaths
    """
    try:
        from PIL import Image
        import pytesseract
    except Exception:
        # fallback stub
        await asyncio.sleep(0.05)
        return [f"[OCR STUB] {os.path.basename(p)}" for p in image_paths] if image_paths else ["OCR text ✅"]

    results = []
    for p in image_paths:
        try:
            text = pytesseract.image_to_string(Image.open(p))
        except Exception:
            text = "[OCR ERROR]"
        results.append(text.strip())
    return results
