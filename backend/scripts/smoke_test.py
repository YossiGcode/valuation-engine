import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from data.ingestion import fetch_as_reported
from data.normalization import normalize_raw_filing

# Load .env from project root (two levels up from scripts/)
env_path = Path(__file__).parent.parent.parent / ".env"
load_dotenv(env_path)


async def main():
    print("Fetching raw company facts for AAPL from SEC EDGAR...")
    try:
        raw = await fetch_as_reported("AAPL")
    except Exception as e:
        print(f"Ingestion failed. Error: {e}")
        return

    print("Normalizing filing for FY2024...")
    mock_metadata = {"cik": "0000320193", "accession_number": "test", "filed_date": "2024-11-01"}

    result = normalize_raw_filing(
        raw_xbrl_json=raw,
        period="FY2024",
        period_type="annual",
        filing_metadata=mock_metadata
    )

    print("\n--- POPULATED BUCKETS ---")
    for key, metric in result["metrics"].items():
        print(f"{key}: {metric['value']:,.0f} (confidence: {metric['normalization_confidence']} | source: {metric['source_tags']})")

    print(f"\nMatched: {len(result['metrics'])}/45 buckets")

    log_path = "data/normalization/flagged_tags.log"
    if os.path.exists(log_path):
        with open(log_path, "r") as f:
            lines = f.readlines()
            print(f"\nUnmatched tags sent to log: {len(lines)}")


if __name__ == "__main__":
    asyncio.run(main())
