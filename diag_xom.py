import asyncio
from data.ingestion import fetch_as_reported

async def main():
    raw = await fetch_as_reported('XOM')
    facts = raw.get('facts', {})
    for ns in ['us-gaap', 'dei']:
        data = facts.get(ns, {})
        keys = [k for k in data if any(x in k.lower() for x in ['share', 'common', 'stock', 'outstanding'])]
        for k in keys:
            units = data[k].get('units', {})
            entries = units.get('shares', units.get('USD', []))
            filed = [e for e in entries if e.get('form') == '10-K']
            if filed:
                best = sorted(filed, key=lambda x: x.get('end', ''))[-1]
                print(f"{ns}.{k}  val={best.get('val')}  end={best.get('end')}  accn={best.get('accn')}")

asyncio.run(main())
