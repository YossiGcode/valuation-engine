import os
import json
import httpx
from typing import Dict
from data.normalization.ucoa_map import UCOA_BASELINE
from core.config import settings


ALLOWED_KEYS = list(UCOA_BASELINE.keys()) + ["UNCLASSIFIED"]

UCOA_SCHEMA = {
    "type": "object",
    "properties": {
        "ucoa_key": {
            "type": "string",
            "enum": ALLOWED_KEYS
        }
    },
    "required": ["ucoa_key"],
    "additionalProperties": False
}


def _validate_output(raw: str) -> str:
    """Defense-in-depth: enforce output is a valid UCoA key regardless of API response."""
    cleaned = raw.strip()
    if cleaned in UCOA_BASELINE or cleaned == "UNCLASSIFIED":
        return cleaned
    return "UNCLASSIFIED"


def classify_unknown_tag(tag: str, context: Dict) -> str:
    """
    Uses Claude Haiku with constrained decoding to map an unknown SEC XBRL tag
    to a UCOA_BASELINE key. Direct httpx call — no vendor SDK dependency.
    Strictly for classification. Never for calculation.
    Returns a valid UCOA key or "UNCLASSIFIED".
    """
    # Try os.environ first (explicit export), then fall back to pydantic-settings
    # (loads from .env file). Degrades gracefully to UNCLASSIFIED if neither is set.
    api_key = os.environ.get("ANTHROPIC_API_KEY") or settings.ANTHROPIC_API_KEY
    if not api_key:
        print(f"[llm_classifier] ANTHROPIC_API_KEY not configured — returning UNCLASSIFIED for tag '{tag}'")
        return "UNCLASSIFIED"

    prompt = (
        f"You are a financial data classifier. Map this SEC XBRL tag to exactly "
        f"one key from the Universal Chart of Accounts.\n\n"
        f"Tag: {tag}\n"
        f"Context: {json.dumps(context)}\n\n"
        f"Return only the matching UCoA key, or UNCLASSIFIED if no confident match exists."
    )

    payload = {
        "model": "claude-haiku-4-5",
        "max_tokens": 50,
        "temperature": 0.0,
        "messages": [{"role": "user", "content": prompt}],
        "output_config": {
            "format": {
                "type": "json_schema",
                "schema": UCOA_SCHEMA
            }
        }
    }

    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json"
    }

    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                "https://api.anthropic.com/v1/messages",
                json=payload,
                headers=headers
            )
            response.raise_for_status()

            content = response.json()["content"][0]["text"]
            parsed = json.loads(content)

            return _validate_output(parsed.get("ucoa_key", "UNCLASSIFIED"))

    except Exception as e:
        print(f"[llm_classifier] Classification failed for tag '{tag}': {e}")
        return "UNCLASSIFIED"
