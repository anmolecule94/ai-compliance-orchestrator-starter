from typing import Dict, Any
# Challenge evidence, flag gaps, create follow-up questions.
async def run(collector_outputs: Dict[str, Any], risk: Dict[str, Any]) -> Dict[str, Any]:
    gaps = []
    if not collector_outputs.get("evidence_collector", {}).get("evidence"):
        gaps.append("No concrete product evidence found. Request specs.")
    if not collector_outputs.get("vision_ocr", {}).get("texts"):
        gaps.append("OCR found nothing. Ask for auth settings screenshot.")
    if not collector_outputs.get("code_scanner", {}).get("findings"):
        gaps.append("No code/config checks. Request code snippet for login module.")
    return {"type": "red_team_critic", "flags": gaps}
