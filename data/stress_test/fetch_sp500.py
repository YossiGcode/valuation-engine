import csv
import requests
from bs4 import BeautifulSoup
from pathlib import Path

URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
response = requests.get(URL, headers={"User-Agent": "valuation-engine research@example.com"})
soup = BeautifulSoup(response.text, "html.parser")

# First table on the page is the constituent table; "Symbol" is column 0
table = soup.find("table", {"id": "constituents"})
tickers = []
for row in table.find("tbody").find_all("tr"):
    cells = row.find_all("td")
    if cells:
        symbol = cells[0].text.strip().replace(".", "-")
        tickers.append(symbol)

# Deduplicate, preserve order
seen = set()
unique = [t for t in tickers if not (t in seen or seen.add(t))]

out_path = Path(__file__).parent / "sp500_tickers.csv"
with open(out_path, "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["ticker"])
    for t in unique:
        writer.writerow([t])

print(f"Wrote {len(unique)} tickers to {out_path}")
