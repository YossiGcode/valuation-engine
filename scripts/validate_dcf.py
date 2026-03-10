import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (two levels up from scripts/)
env_path = Path(__file__).parent.parent.parent / ".env"
load_dotenv(env_path)

from data.ingestion import fetch_as_reported
from data.normalization import normalize_raw_filing
from schemas.financials import FinancialStatement, DCFAssumptions
from models.engine import calculate_dcf, _get_metric_value

AAPL_SHARES = 15_204_137_000  # Diluted shares FY2024 per AAPL 10-K


async def main():
    print("=" * 60)
    print("VALUATION ENGINE — DCF FULL PIPELINE VALIDATION")
    print("=" * 60)

    # Stage 1: Ingest real EDGAR data
    print("\n[1/3] Fetching AAPL FY2024 from SEC EDGAR...")
    raw = await fetch_as_reported("AAPL")

    # Stage 2: Normalize
    print("[2/3] Normalizing XBRL to UCoA schema...")
    result = normalize_raw_filing(
        raw_xbrl_json=raw,
        period="FY2024",
        period_type="annual",
        filing_metadata={
            "cik": "0000320193",
            "accession_number": "0000320193-24-000123",
            "filed_date": "2024-11-01"
        }
    )
    historical = FinancialStatement(**result)

    # Use correct attribute access pattern — .value, never ["value"]
    revenue    = historical.metrics["Revenue"].value
    ebit       = historical.metrics["OperatingIncome_EBIT"].value
    net_income = historical.metrics["NetIncome"].value
    seeded_margin = ebit / revenue

    print(f"      Buckets: {len(historical.metrics)}/45")
    print(f"      Revenue:        ${revenue:>20,.0f}")
    print(f"      EBIT:           ${ebit:>20,.0f}")
    print(f"      Net Income:     ${net_income:>20,.0f}")
    print(f"      Seeded margin:  {seeded_margin:.2%}  (auto-populated from history)\n")

    # Stage 3: DCF
    print("[3/3] Running 5-year UFCF DCF...")
    assumptions = DCFAssumptions(
        revenue_growth_rate=0.07,        # 7% Year 1 — AAPL consensus FY2025
        revenue_growth_terminal=0.025,   # 2.5% perpetuity
        ebit_margin_base=None,           # Seeded from history (~31.5%)
        ebit_margin_terminal=0.35,       # 35% target by Year 5
        tax_rate=0.241,                  # AAPL effective rate FY2024
        wacc=0.09,                       # Consensus 8.5-9.5%
        dna_percent_revenue=0.023,       # Default (2.3%)
        capex_percent_revenue=0.024,     # AAPL historical CapEx/Rev
        nwc_percent_revenue=0.01,
        shares_outstanding=AAPL_SHARES
    )

    output = calculate_dcf(historical, assumptions)

    # Results
    print("\n" + "=" * 60)
    print("DCF OUTPUT")
    print("=" * 60)
    print(f"Enterprise Value:     ${output.enterprise_value:>20,.0f}")
    print(f"+ Cash & ST Invest:   ${_get_net_cash(historical):>20,.0f}")
    print(f"- Total Debt:         ${_get_total_debt(historical):>20,.0f}")
    print(f"Equity Value:         ${output.equity_value:>20,.0f}")
    print(f"Implied Share Price:  ${output.implied_share_price:>20,.2f}")
    print(f"TV Multiple:          {output.terminal_value_multiple:.1f}x Year 5 UFCF")

    print("\n--- Year-by-Year Projections ---")
    for stmt in output.projected_statements:
        rev  = stmt.metrics["Revenue"].value
        ufcf = stmt.metrics["UFCF"].value
        ufcf_formula = stmt.metrics["UFCF"].formula_string
        print(f"  {stmt.period}: Rev ${rev:>15,.0f} | UFCF ${ufcf:>13,.0f}")
        print(f"          Formula: {ufcf_formula}")

    # Sanity check
    MARKET_PRICE = 227.00
    delta = abs(output.implied_share_price - MARKET_PRICE) / MARKET_PRICE
    print(f"\n--- Sanity Check ---")
    print(f"  Model price:   ${output.implied_share_price:.2f}")
    print(f"  Market price:  ${MARKET_PRICE:.2f}")
    print(f"  Delta:         {delta:.1%}")
    status = "[PASS]" if delta < 0.40 else "[WARN]"
    print(f"  {status} {'Within' if delta < 0.40 else 'Exceeds'} 40% structural threshold.")

    # Explainability verification
    print("\n--- Transparency Verification ---")
    all_formulas = all(
        m.formula_string for stmt in output.projected_statements
        for m in stmt.metrics.values()
    )
    print(f"  All formula_string fields populated: {'YES' if all_formulas else 'NO'}")
    all_calculated = all(
        m.type == "calculated" for stmt in output.projected_statements
        for m in stmt.metrics.values()
    )
    print(f"  All projected metrics type=calculated: {'YES' if all_calculated else 'NO'}")


def _get_net_cash(stmt: FinancialStatement) -> float:
    return (
        _get_metric_value(stmt.metrics, "Cash") +
        _get_metric_value(stmt.metrics, "ShortTermInvestments")
    )


def _get_total_debt(stmt: FinancialStatement) -> float:
    return (
        _get_metric_value(stmt.metrics, "ShortTermDebt") +
        _get_metric_value(stmt.metrics, "LongTermDebt")
    )


if __name__ == "__main__":
    asyncio.run(main())
