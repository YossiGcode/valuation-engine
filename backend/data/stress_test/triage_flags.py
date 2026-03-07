#!/usr/bin/env python3
"""
Triage pipeline_flags.jsonl output.
Partitions by error type, aggregates by (error_code, ucoa_key), outputs CSV report.
"""

import json
import csv
from pathlib import Path
from collections import defaultdict

# Log path resolution
backend_root = Path(__file__).parent.parent.parent  # stress_test/ → data/ → backend/
log_path = backend_root / "logs" / "pipeline_flags.jsonl"

# Read flags
crashes = []
flags = []

if log_path.exists():
    with open(log_path) as f:
        for line in f:
            if line.strip():
                entry = json.loads(line)
                if entry["error_code"] == "ERR_PIPELINE_CRASH":
                    crashes.append(entry)
                else:
                    flags.append(entry)

# Aggregate flags by (error_code, ucoa_key) → count + set of tickers
aggregated = defaultdict(lambda: {"count": 0, "tickers": set()})
for flag in flags:
    key = (flag["error_code"], flag["ucoa_key"])
    aggregated[key]["count"] += 1
    aggregated[key]["tickers"].add(flag["ticker"])

# Load total ticker count from sp500_tickers.csv
sp500_path = Path(__file__).parent / "sp500_tickers.csv"
with open(sp500_path) as f:
    total_tickers = sum(1 for row in f) - 1  # subtract header row

# Print infrastructure failures block
if crashes:
    print("=" * 80)
    print("INFRASTRUCTURE FAILURES (ERR_PIPELINE_CRASH)")
    print("=" * 80)
    by_ticker = defaultdict(list)
    for crash in crashes:
        by_ticker[crash["ticker"]].append(crash["message"])
    for ticker in sorted(by_ticker.keys()):
        print(f"\n{ticker}:")
        for msg in by_ticker[ticker]:
            print(f"  • {msg}")
    print()

# Convert to list and sort by count DESC
sorted_flags = sorted(
    aggregated.items(),
    key=lambda x: (-x[1]["count"], x[0][0], x[0][1])
)

# Compute column widths
error_code_width = max(
    20,
    max((len(code) for code, _ in [k for k, _ in sorted_flags]), default=0)
)
ucoa_key_width = max(
    25,
    max((len(key) for _, key in [k for k, _ in sorted_flags]), default=0)
)
count_width = len(str(total_tickers))
affected_width = max(15, len("Affected Tickers"))

# Table header
print("=" * 80)
print(f"TAXONOMY MAPPING GAPS ({total_tickers} tickers total)")
print("=" * 80)
print(f"Top 20 flags by frequency:\n")

# Draw top border
print("+" + "-" * (error_code_width + 2) + "+" + "-" * (ucoa_key_width + 2) + "+" + "-" * (count_width + 4) + "+" + "-" * (affected_width + 2) + "+")

# Column headers
print(f"| {'Error Code':<{error_code_width}} | {'UCoA Key':<{ucoa_key_width}} | {'Count':>{count_width + 2}} | {'Affected Tickers':<{affected_width}} |")

# Header separator
print("+" + "-" * (error_code_width + 2) + "+" + "-" * (ucoa_key_width + 2) + "+" + "-" * (count_width + 4) + "+" + "-" * (affected_width + 2) + "+")

# Data rows (top 20)
for (error_code, ucoa_key), data in sorted_flags[:20]:
    count = data["count"]
    pct = count / total_tickers * 100
    affected_str = f"{count}/{total_tickers} ({pct:.1f}%)"
    print(f"| {error_code:<{error_code_width}} | {ucoa_key:<{ucoa_key_width}} | {count:>{count_width}} | {affected_str:<{affected_width}} |")

# Bottom border
print("+" + "-" * (error_code_width + 2) + "+" + "-" * (ucoa_key_width + 2) + "+" + "-" * (count_width + 4) + "+" + "-" * (affected_width + 2) + "+")

# Write CSV
csv_path = backend_root / "logs" / "triage_report.csv"
csv_path.parent.mkdir(parents=True, exist_ok=True)
with open(csv_path, "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["error_code", "ucoa_key", "count", "affected_tickers"])
    for (error_code, ucoa_key), data in sorted_flags:
        tickers_str = ";".join(sorted(data["tickers"]))
        writer.writerow([error_code, ucoa_key, data["count"], tickers_str])

print(f"\nCSV written to {csv_path}")

# WARN_CALCULATED_OVERRIDE breakdown
calc_flags = [f for f in flags if f["error_code"] == "WARN_CALCULATED_OVERRIDE"]
if calc_flags:
    by_key = defaultdict(set)
    for f in calc_flags:
        by_key[f["ucoa_key"]].add(f["ticker"])

    print("\n" + "=" * 80)
    print("WARN_CALCULATED_OVERRIDE BREAKDOWN BY UCOA_KEY")
    print("=" * 80)
    for key, affected in sorted(by_key.items(), key=lambda x: -len(x[1])):
        pct = len(affected) / total_tickers * 100
        print(f"  {key:<30} {len(affected):>4} tickers ({pct:.1f}%)")
