#!/usr/bin/env python3
"""
Fix 5 — META AccountsPayable investigation
Grep META XBRL filing for accounts payable tags.

Run this in Docker with: python fix_5_meta_grep.py
"""

import asyncio
import sys
sys.path.insert(0, '/app')

from backend.data.ingestion import fetch_as_reported


async def investigate_meta_payables():
    """Find accounts payable tags in META XBRL facts."""
    try:
        print("Fetching META XBRL data...")
        raw_xbrl = await fetch_as_reported('META')
        facts = raw_xbrl.get('facts', {}).get('us-gaap', {})

        # Find payable-related tags
        payable_tags = []
        for key in facts.keys():
            key_lower = key.lower()
            if 'payable' in key_lower or 'accounts' in key_lower:
                payable_tags.append(key)

        payable_tags.sort()

        print(f"\nMETA AccountsPayable-related tags ({len(payable_tags)}):")
        for tag in payable_tags:
            print(f"  - {tag}")

        # Also check for any accrued liabilities that might be used instead
        accrued_tags = [k for k in facts.keys() if 'accru' in k.lower() and 'liabil' in k.lower()]
        if accrued_tags:
            print(f"\nMETA AccruedLiabilities-related tags ({len(accrued_tags)}):")
            for tag in sorted(accrued_tags):
                print(f"  - {tag}")

        return payable_tags
    except Exception as e:
        print(f"ERROR: {str(e)}")
        return []


if __name__ == "__main__":
    asyncio.run(investigate_meta_payables())
