"""
Structured pipeline flagging system for normalization errors and warnings.

This module handles all structured pipeline logging via JSONL format.
It does NOT replace or modify the existing flagged_tags.log or llm_classifier.py behavior.
"""

import json
import os
from datetime import datetime, UTC
from pathlib import Path
from typing import Optional, List

# Flag code constants
ERR_MISSING_CORE_TAG = "ERR_MISSING_CORE_TAG"
ERR_CUSTOM_EXTENSION_BLOCK = "ERR_CUSTOM_EXTENSION_BLOCK"
ERR_RESIDUAL_IMBALANCE = "ERR_RESIDUAL_IMBALANCE"
ERR_PERIOD_ALIGNMENT_FAILURE = "ERR_PERIOD_ALIGNMENT_FAILURE"
WARN_NEGATIVE_ASSUMPTION = "WARN_NEGATIVE_ASSUMPTION"
WARN_CALCULATED_OVERRIDE = "WARN_CALCULATED_OVERRIDE"
ERR_PIPELINE_CRASH = "ERR_PIPELINE_CRASH"

# Map error codes to their severity levels
_FLAG_LEVELS = {
    ERR_MISSING_CORE_TAG: "ERROR",
    ERR_CUSTOM_EXTENSION_BLOCK: "ERROR",
    ERR_RESIDUAL_IMBALANCE: "ERROR",
    ERR_PERIOD_ALIGNMENT_FAILURE: "ERROR",
    WARN_NEGATIVE_ASSUMPTION: "WARN",
    WARN_CALCULATED_OVERRIDE: "WARN",
    ERR_PIPELINE_CRASH: "ERROR",
}


def log_flag(
    ticker: str,
    error_code: str,
    ucoa_key: str,
    raw_tags_involved: List[str],
    message: str,
    log_path: str = "logs/pipeline_flags.jsonl"
) -> None:
    """
    Log a structured pipeline flag to a JSONL file.

    Appends one JSON object per call to log_path (newline-delimited JSON).
    Creates logs/ directory if it does not exist.
    Never raises — silently swallows all IO errors.
    Never blocks the normalization pipeline.

    Args:
        ticker: Stock ticker symbol (e.g., "TSLA")
        error_code: Flag code constant (ERR_* or WARN_*)
        ucoa_key: The UCoA key being processed (e.g., "OtherOperatingExpense")
        raw_tags_involved: List of XBRL tags involved in the condition
        message: Human-readable message describing the flag
        log_path: Path to the JSONL log file (default: logs/pipeline_flags.jsonl)
    """
    try:
        # Create logs directory if needed
        log_dir = Path(log_path).parent
        log_dir.mkdir(parents=True, exist_ok=True)

        # Determine flag level
        flag_level = _FLAG_LEVELS.get(error_code, "WARN")

        # Build JSON payload
        payload = {
            "ticker": ticker,
            "timestamp": datetime.now(UTC).isoformat(),
            "flag_level": flag_level,
            "error_code": error_code,
            "ucoa_key": ucoa_key,
            "raw_tags_involved": raw_tags_involved,
            "message": message,
        }

        # Append to JSONL file
        with open(log_path, "a") as f:
            f.write(json.dumps(payload) + "\n")
    except Exception:
        # Silently swallow all IO errors — never block the pipeline
        pass
