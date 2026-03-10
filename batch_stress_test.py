#!/usr/bin/env python3
"""
Batch stress test runner for ~500 S&P 500 constituents.
Fetches 2024 annual XBRL data, runs normalization pipeline, logs errors/warnings.
"""

import sys
import csv
import asyncio
from pathlib import Path

# Add backend/ to path so we can import from it
sys.path.insert(0, str(Path(__file__).parent))

import httpx
from data.ingestion import fetch_as_reported
from data.normalization import normalize_raw_filing
from data.normalization.pipeline_flags import log_flag, ERR_PIPELINE_CRASH


async def run_batch_test():
    """Fetch and normalize ~500 S&P 500 tickers."""

    # Load ticker list
    ticker_path = Path(__file__).parent / "data" / "stress_test" / "sp500_tickers.csv"
    tickers = []
    with open(ticker_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            tickers.append(row["ticker"])

    total = len(tickers)
    error_count = 0
    width = len(str(total))

    # Clear previous log
    log_file = Path("logs/pipeline_flags.jsonl")
    log_file.parent.mkdir(exist_ok=True)
    log_file.write_text("")

    print(f"Starting batch stress test: {total} tickers\n")

    for i, ticker in enumerate(tickers):
        already_logged = False
        try:
            # 429 retry loop
            raw = None
            for attempt in range(2):  # 0 = first try, 1 = retry after sleep
                try:
                    raw = await fetch_as_reported(ticker)
                    break  # success — exit retry loop
                except httpx.HTTPStatusError as e:
                    if e.response.status_code == 429:
                        if attempt == 0:
                            await asyncio.sleep(60)
                            continue  # retry
                        else:
                            log_flag(ticker, ERR_PIPELINE_CRASH, "SYSTEM_FAILURE",
                                     [ticker], "429 Rate Limit Persistent")
                            already_logged = True
                            raise  # re-raise to outer except (no second log)
                    raise  # non-429 HTTP errors propagate immediately

            # Normalize the filing
            normalize_raw_filing(raw, "FY2024", "annual", {}, ticker=ticker)
            print(f"[{i+1:>{width}}/{total}] {ticker} — OK")

        except Exception as e:
            error_count += 1
            if not already_logged:
                log_flag(ticker, ERR_PIPELINE_CRASH, "SYSTEM_FAILURE", [ticker], f"Hard crash: {str(e)}")
            print(f"[{i+1:>{width}}/{total}] {ticker} — ERROR: {str(e)[:80]}")

        finally:
            await asyncio.sleep(0.4)  # mandatory, fires even on exception

    print(f"\nStress test complete. {total} tickers processed, {error_count} errors.")


if __name__ == "__main__":
    asyncio.run(run_batch_test())
