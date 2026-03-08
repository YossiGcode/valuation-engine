import os
from pathlib import Path
from datetime import datetime, UTC
from typing import Optional, Dict
from data.normalization.ucoa_map import UCOA_BASELINE
from data.normalization.llm_classifier import classify_unknown_tag
from data.normalization.pipeline_flags import (
    log_flag,
    WARN_CALCULATED_OVERRIDE,
    ERR_RESIDUAL_IMBALANCE
)
from schemas.financials import FinancialMetric, FinancialStatement, FilingMetadata


LOG_PATH = Path(__file__).parent / "flagged_tags.log"

# Balance Sheet keys — used to determine frame selection logic
# Note: SharesOutstanding uses the balance sheet (Q4I) frame because the XBRL data
# for CommonStockSharesOutstanding is only available with quarterly frames (e.g., CY2024Q4I),
# not annual income statement frames (e.g., CY2024).
BALANCE_SHEET_KEYS = {
    "Cash", "ShortTermInvestments", "AccountsReceivable", "Inventory",
    "OtherCurrentAssets", "TotalCurrentAssets", "PPE_Net", "Goodwill",
    "IntangibleAssets", "OtherNonCurrentAssets", "TotalAssets",
    "AccountsPayable", "ShortTermDebt", "OtherCurrentLiabilities",
    "TotalCurrentLiabilities", "LongTermDebt", "DeferredRevenue",
    "OtherNonCurrentLiabilities", "TotalLiabilities", "TotalEquity",
    "TemporaryEquity",
    "SharesOutstanding"  # Uses CY{year}Q4I frame (balance sheet point-in-time)
}


def log_unknown_tag(tag: str, context: str) -> None:
    """
    Log an unknown or unrecognized XBRL tag to the flagged_tags.log file.

    Opens LOG_PATH in append mode ("a"). Writes one line per call in format:
    [ISO timestamp] | TAG: {tag} | CONTEXT: {context}

    Never overwrites. Never truncates.

    Args:
        tag: The unrecognized XBRL tag string
        context: Context string describing where the tag was encountered
    """
    iso_timestamp = datetime.now(UTC).isoformat()
    log_line = f"[{iso_timestamp}] | TAG: {tag} | CONTEXT: {context}\n"

    with open(LOG_PATH, "a") as f:
        f.write(log_line)


def _extract_value_for_period(fact_data: dict, target_frame: str) -> Optional[float]:
    """
    Extracts the most recent value for a specific SEC EDGAR frame.
    Unit-agnostic: iterates all unit types (USD, shares, USD/shares).
    Amendment-safe: sorts by filed date descending, most recent wins.

    The target_frame parameter (e.g., "CY2024", "CY2024Q4I") already encodes the fiscal year,
    so no additional fiscal year filtering is needed. The SEC EDGAR fy field is unreliable
    as it represents the filing year, not the data year.

    Args:
        fact_data: SEC XBRL fact data with "units" dict
        target_frame: Target frame string (e.g., "CY2024", "CY2024Q4I")

    Returns:
        Float value or None if not found for this frame
    """
    if not fact_data or "units" not in fact_data:
        return None

    valid_entries = []

    # SEC data nests values under unit types (e.g., 'USD', 'shares', 'USD/shares')
    # Iterate all unit types — unit-agnostic
    for unit_entries in fact_data.get("units", {}).values():
        for entry in unit_entries:
            # Strictly match the requested frame to avoid cross-period pollution
            if entry.get("frame") == target_frame:
                valid_entries.append(entry)

    if not valid_entries:
        return None

    # Sort by 'filed' date descending to capture most recent amendment/restatement
    valid_entries.sort(key=lambda x: x.get("filed", ""), reverse=True)

    return float(valid_entries[0].get("val", 0.0))


def normalize_raw_filing(
    raw_xbrl_json: dict,
    period: str,
    period_type: str,
    filing_metadata: dict,
    ticker: str = "UNKNOWN"
) -> dict:
    """
    Converts raw SEC EDGAR companyfacts JSON into a FinancialStatement dict.

    Frame logic:
    - Extract the calendar year from period string (e.g., "FY2024" → 2024).
    - Balance Sheet keys (in BALANCE_SHEET_KEYS): use frame "CY{year}Q4I"
    - Income Statement + CFS keys: use frame "CY{year}"

    Priority matching:
    - Iterate UCOA_BASELINE keys. For each key, iterate its tag list IN ORDER.
    - Call _extract_value_for_period() for each tag.
    - FIRST non-None result wins. Break immediately. Do NOT aggregate.

    On match → FinancialMetric(type="reported", normalization_confidence=1.0,
        source_tags=[matched_tag], is_editable=False, value=extracted_value)

    On no match → log_unknown_tag(f"No match for {ucoa_key}", period),
        then call classify_unknown_tag(ucoa_key, {}).
        If valid UCoA key returned → FinancialMetric(normalization_confidence=0.75)
        If "UNCLASSIFIED" returned → skip, do not add to metrics dict.

    NetIncome_CFS enforcement (after main loop):
        if "NetIncome" in metrics:
            metrics["NetIncome_CFS"] = metrics["NetIncome"]

    Args:
        raw_xbrl_json: Raw XBRL JSON from SEC EDGAR API
        period: Period string (e.g., "FY2024", "CY2024")
        period_type: Period type (annual, ttm, quarterly)
        filing_metadata: Dict with cik, accession_number, filed_date
        ticker: Stock ticker symbol (e.g., "AAPL") for structured logging

    Returns:
        Dict conforming to FinancialStatement Pydantic schema
    """
    # Extract year from period string
    year = int(period.replace("FY", "").replace("CY", "")[:4])

    # Get us-gaap facts from XBRL
    us_gaap = raw_xbrl_json.get("facts", {}).get("us-gaap", {})

    metrics = {}

    # Main loop: iterate UCOA keys
    for ucoa_key, tag_list in UCOA_BASELINE.items():
        # Skip NetIncome_CFS — will be aliased after main loop
        if ucoa_key == "NetIncome_CFS":
            continue

        # Determine frame based on statement type
        frame = f"CY{year}Q4I" if ucoa_key in BALANCE_SHEET_KEYS else f"CY{year}"

        # Priority matching: first non-None tag wins
        matched_value = None
        matched_tag = None

        for tag in tag_list:
            if tag in us_gaap:
                val = _extract_value_for_period(us_gaap[tag], frame)
                if val is not None:
                    matched_value = val
                    matched_tag = tag
                    break  # First match wins

        # Process match or no-match
        if matched_value is not None:
            # Match found — create FinancialMetric
            metrics[ucoa_key] = FinancialMetric(
                value=matched_value,
                type="reported",
                source_tags=[matched_tag],
                formula_string=None,
                is_editable=False,
                normalization_confidence=1.0
            ).model_dump()
        else:
            # No match — this UCOA key is not reported by this filer. Skip silently.
            log_unknown_tag(f"No match for {ucoa_key}", period)
            # Do NOT call classify_unknown_tag here. The classifier is for unknown
            # raw XBRL tags, not for missing UCOA keys. A missing UCOA key means
            # the company does not report that metric — this is expected.

    # NetIncome_CFS read-through enforcement
    if "NetIncome" in metrics:
        metrics["NetIncome_CFS"] = metrics["NetIncome"]

    # Derived fallback: GrossProfit = Revenue - CostOfRevenue
    # Sector-aware: only calculate if both Revenue and CostOfRevenue are present/non-zero
    _gp = metrics.get("GrossProfit")
    _rev = metrics.get("Revenue", {}).get("value", 0.0)
    _cogs = metrics.get("CostOfRevenue", {})
    _cogs_val = _cogs.get("value", 0.0)

    if (_gp is None or _gp.get("value", 0.0) == 0.0):
        if _rev > 0 and _cogs_val > 0:
            # Valid: both inputs present, calculation is meaningful
            calculated_gp = _rev - _cogs_val
            if calculated_gp > 0:
                if _gp is None:
                    metrics["GrossProfit"] = {}
                    _gp = metrics["GrossProfit"]
                _gp["value"] = calculated_gp
                _gp["type"] = "calculated"
                _gp["formula_string"] = "Revenue - CostOfRevenue"
                _gp["source_tags"] = ["Revenue", "CostOfRevenue"]
                _gp["is_editable"] = False
                _gp["normalization_confidence"] = 0.85
                log_flag(
                    ticker,
                    WARN_CALCULATED_OVERRIDE,
                    "GrossProfit",
                    ["Revenue", "CostOfRevenue"],
                    "Direct tag missing. Calculated as Revenue - CostOfRevenue."
                )
        else:
            # CostOfRevenue missing — sector likely has no COGS concept
            # Leave GrossProfit as 0.0, do not calculate
            log_flag(
                ticker,
                WARN_CALCULATED_OVERRIDE,
                "GrossProfit",
                ["CostOfRevenue"],
                "GrossProfit not calculated: CostOfRevenue missing or zero. "
                "Likely financial/utility/REIT sector with no COGS concept."
            )

    # Derived fallback: TotalLiabilities = TotalAssets - TotalEquity
    _tl = metrics.get("TotalLiabilities")
    _ta = metrics.get("TotalAssets", {}).get("value", 0.0)
    _te = metrics.get("TotalEquity", {}).get("value", 0.0)

    if (_tl is None or _tl.get("value", 0.0) == 0.0) and _ta > 0 and _te > 0:
        calculated_value = _ta - _te
        if calculated_value > 0:
            if _tl is None:
                metrics["TotalLiabilities"] = {}
                _tl = metrics["TotalLiabilities"]
            _tl["value"] = calculated_value
            _tl["type"] = "calculated"
            _tl["formula_string"] = "TotalAssets - TotalEquity"
            _tl["source_tags"] = ["TotalAssets", "TotalEquity"]
            _tl["is_editable"] = False
            _tl["normalization_confidence"] = 0.85
            log_flag(
                ticker,
                WARN_CALCULATED_OVERRIDE,
                "TotalLiabilities",
                ["TotalAssets", "TotalEquity"],
                "Direct tag missing. Calculated as TotalAssets - TotalEquity."
            )

    # Derived fallback: DebtIssuanceRepayment = Proceeds - Repayments (net debt activity)
    # Fire only if direct tag match returned zero (no reported value found)
    _dir = metrics.get("DebtIssuanceRepayment")
    if _dir and (_dir.get("value") or 0) == 0:
        # Try to construct from component tags
        proceeds_long = us_gaap.get("ProceedsFromDebtMaturingInMoreThanThreeMonths", {})
        proceeds_short = us_gaap.get("ProceedsFromRepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess", {})
        repays_long = us_gaap.get("RepaymentsOfDebtMaturingInMoreThanThreeMonths", {})
        repays_short = us_gaap.get("RepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess", {})

        frame = f"CY{year}"
        proceeds_long_val = _extract_value_for_period(proceeds_long, frame) or 0.0
        proceeds_short_val = _extract_value_for_period(proceeds_short, frame) or 0.0
        repays_long_val = _extract_value_for_period(repays_long, frame) or 0.0
        repays_short_val = _extract_value_for_period(repays_short, frame) or 0.0

        total_proceeds = proceeds_long_val + proceeds_short_val
        total_repays = repays_long_val + repays_short_val

        # Positive = net issuance, negative = net repayment
        calculated_value = total_proceeds - total_repays

        # Only populate if we found at least one non-zero component
        if calculated_value != 0.0:
            _dir["value"] = calculated_value
            _dir["type"] = "calculated"
            _dir["formula_string"] = "(ProceedsFromDebtMaturingInMoreThanThreeMonths + ProceedsFromRepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess) - (RepaymentsOfDebtMaturingInMoreThanThreeMonths + RepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess)"
            log_flag(
                ticker,
                WARN_CALCULATED_OVERRIDE,
                "DebtIssuanceRepayment",
                ["ProceedsFromDebtMaturingInMoreThanThreeMonths",
                 "ProceedsFromRepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess",
                 "RepaymentsOfDebtMaturingInMoreThanThreeMonths",
                 "RepaymentsOfShortTermDebtMaturingInThreeMonthsOrLess"],
                "Direct tag missing. Calculated from proceeds minus repayments."
            )

    # Derived fallback: OtherOperatingExpense = OperatingExpenses - SGAExpense - RnDExpense - DnA
    # Fire only if direct tag match returned zero (no reported value found)
    _ooe = metrics.get("OtherOperatingExpense")
    if _ooe and (_ooe.get("value") or 0) == 0:
        # Try to extract OperatingExpenses from raw XBRL
        operating_expenses_raw = us_gaap.get("OperatingExpenses", {})
        frame = f"CY{year}"
        oe_val = _extract_value_for_period(operating_expenses_raw, frame)

        # Only proceed if OperatingExpenses exists and is non-zero
        if oe_val is not None and oe_val > 0:
            sga_val = (_sga := metrics.get("SGAExpense")) and (_sga.get("value") or 0) or 0
            rnd_val = (_rnd := metrics.get("RnDExpense")) and (_rnd.get("value") or 0) or 0
            dna_val = (_dna := metrics.get("DnA")) and (_dna.get("value") or 0) or 0

            calculated_value = oe_val - sga_val - rnd_val - dna_val

            # Only apply if result is positive (non-zero)
            if calculated_value > 0:
                _ooe["value"] = calculated_value
                _ooe["type"] = "calculated"
                _ooe["formula_string"] = "OperatingExpenses - SGAExpense - RnDExpense - DnA"
                # Log the calculated override
                log_flag(
                    ticker=ticker,
                    error_code=WARN_CALCULATED_OVERRIDE,
                    ucoa_key="OtherOperatingExpense",
                    raw_tags_involved=["OperatingExpenses", "SGAExpense", "RnDExpense", "DnA"],
                    message="Direct tag missing. Calculated as OperatingExpenses minus sub-components."
                )

    # Balance sheet reconciliation check: ERR_RESIDUAL_IMBALANCE
    total_assets = (metrics.get("TotalAssets") or {}).get("value", 0)
    total_liabilities = (metrics.get("TotalLiabilities") or {}).get("value", 0)
    total_equity = (metrics.get("TotalEquity") or {}).get("value", 0)
    temporary_equity = (metrics.get("TemporaryEquity") or {}).get("value", 0)

    if total_assets > 0:
        # Include TemporaryEquity in the reconciliation (mezzanine equity)
        total_equity_all_classes = total_equity + temporary_equity
        imbalance = abs(total_assets - (total_liabilities + total_equity_all_classes))
        tolerance = total_assets * 0.05  # 5% hard gate threshold
        if imbalance > tolerance:
            error_msg = (
                f"Balance sheet imbalance: Assets={total_assets}, "
                f"Liabilities+Equity={total_liabilities + total_equity_all_classes}, "
                f"Delta={imbalance} (>{tolerance:.0f} threshold)"
            )
            log_flag(
                ticker=ticker,
                error_code=ERR_RESIDUAL_IMBALANCE,
                ucoa_key="BalanceSheet",
                raw_tags_involved=["TotalAssets", "TotalLiabilities", "TotalEquity", "TemporaryEquity"],
                message=error_msg
            )
            raise ValueError(f"ERR_MODEL_INVALID: Balance sheet imbalance exceeds 5% threshold. {error_msg}")

    return {
        "period": period,
        "period_type": period_type,
        "filing_metadata": filing_metadata,
        "metrics": metrics
    }
