from typing import List, Optional
import json
import asyncio
from google import genai
from google.genai import types

from hl_verifier import config
from hl_verifier.checklist import ChecklistItem, EvalMode
from hl_verifier.extraction import _call_gemini_sync

_PROMPT = """You are an expert Indian mortgage risk analyst.
I am providing you with a credit policy or standard operating procedure (SOP) document.
Your task is to extract the verification checkpoints into a structured checklist for our automated AI verifier.

Guidelines:
1. Each checkpoint should be atomic (testing one specific condition).
2. The `mode` can be "deterministic" (if it relies on simple structured fields like loan amount, applicant name) or "ai_check" (if it requires reading the documents for nuance, like checking boundaries or specific conditions). Default to "ai_check" if unsure.
3. The `rule` field is only used if `mode` is "deterministic" (e.g., "_rule_value_present"). If `mode` is "ai_check", leave `rule` empty.
4. The `criteria` field is a strict instruction to the AI on how to evaluate the checkpoint (e.g., "The applicant's name on the KYC document must exactly match the application form.").

Respond ONLY with a JSON array of objects, with no markdown fences, matching this format:
[
  {
    "id": "A unique short alphanumeric ID (e.g., POL-01)",
    "section": "The logical grouping (e.g., KYC, Financials, Property, Legal)",
    "rank": 10,  # A sorting integer
    "text": "The short title/description of the check",
    "mode": "ai_check",
    "rule": "",
    "criteria": "Detailed instruction for how to evaluate this."
  }
]
"""

async def generate_checklist_from_policy(pdf_bytes: bytes, api_key: Optional[str] = None) -> List[dict]:
    prompt = _PROMPT
    raw = await asyncio.wait_for(
        asyncio.to_thread(_call_gemini_sync, pdf_bytes, prompt, api_key),
        timeout=120.0
    )
    # The output should be JSON.
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and "checklist" in data:
            return data["checklist"]
        return []
    except Exception as e:
        # Try finding json block
        start = raw.find('[')
        end = raw.rfind(']')
        if start != -1 and end != -1:
            try:
                return json.loads(raw[start:end+1])
            except:
                pass
        raise ValueError("Could not parse AI response as JSON")
