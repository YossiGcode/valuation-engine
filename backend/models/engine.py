from typing import List
from schemas.financials import (
    FinancialStatement, FinancialMetric, FilingMetadata,
    DCFAssumptions, DCFOutput
)


def _get_metric_value(metrics: dict, key: str, default: float = 0.0) -> float:
    """
    Safe metric extractor for acceptable gaps.
    Returns metric.value if present, default (0.0) if the company didn't report it.
    Use for: Cash, ShortTermDebt, LongTermDebt, and any non-fatal bucket.
    """
    metric = metrics.get(key)
    return metric.value if metric else default


def calculate_dcf(
    historical_data: FinancialStatement,
    assumptions: DCFAssumptions
) -> DCFOutput:
    """
    Executes a 5-year driver-based Unlevered Free Cash Flow (UFCF) DCF.

    UFCF_t = EBIT_t * (1 - TaxRate) + D&A_t - CapEx_t - ΔNWC_t

    Terminal Value = UFCF_5 * (1 + g) / (WACC - g)
    Enterprise Value = Σ PV(UFCF_t) + PV(Terminal Value)
    Equity Value = EV + Cash - Total Debt

    All projected metrics carry type="calculated" and explicit formula_string
    for hover-over transparency in the React frontend.
    """
    metrics = historical_data.metrics

    # ── Fatal Gap Validation ──────────────────────────────────────────────────
    if "Revenue" not in metrics:
        raise ValueError(
            "Fatal: 'Revenue' missing from normalized data. Cannot project without top-line."
        )
    if "OperatingIncome_EBIT" not in metrics:
        raise ValueError(
            "Fatal: 'OperatingIncome_EBIT' missing. Cannot calibrate margin baseline."
        )

    # ── Base Year Extraction ──────────────────────────────────────────────────
    base_revenue = metrics["Revenue"].value
    base_ebit = metrics["OperatingIncome_EBIT"].value

    # Seed historical margin if analyst did not override
    resolved_ebit_margin_base = (
        assumptions.ebit_margin_base
        if assumptions.ebit_margin_base is not None
        else (base_ebit / base_revenue)
    )

    # ── Acceptable Gap Extraction (Value Bridge) ──────────────────────────────
    cash = (
        _get_metric_value(metrics, "Cash") +
        _get_metric_value(metrics, "ShortTermInvestments")
    )
    total_debt = (
        _get_metric_value(metrics, "ShortTermDebt") +
        _get_metric_value(metrics, "LongTermDebt")
    )

    # ── Projection Initialization ─────────────────────────────────────────────
    revenues: List[float] = []
    ebits: List[float] = []
    ufcfs: List[float] = []
    discounted_ufcfs: List[float] = []
    projected_statements: List[FinancialStatement] = []

    prev_revenue = base_revenue          # Sequential compounding from prior year
    base_year = int(historical_data.period[-4:])

    # ── 5-Year Projection Loop ────────────────────────────────────────────────
    for t in range(1, 6):
        # Growth and margin linear interpolation
        year_growth = (
            assumptions.revenue_growth_rate +
            (assumptions.revenue_growth_terminal - assumptions.revenue_growth_rate)
            * (t / 5)
        )
        year_margin = (
            resolved_ebit_margin_base +
            (assumptions.ebit_margin_terminal - resolved_ebit_margin_base)
            * (t / 5)
        )

        # Revenue — compound from PREVIOUS year, not from base year
        prior_revenue = prev_revenue  # Capture prior-year value before mutation
        projected_revenue = prev_revenue * (1 + year_growth)
        prev_revenue = projected_revenue

        # EBIT
        projected_ebit = projected_revenue * year_margin

        # NOPAT
        projected_nopat = projected_ebit * (1.0 - assumptions.tax_rate)

        # D&A (non-cash add-back — CRITICAL for UFCF)
        projected_dna = projected_revenue * assumptions.dna_percent_revenue

        # CapEx and NWC
        projected_capex = projected_revenue * assumptions.capex_percent_revenue
        projected_nwc = projected_revenue * assumptions.nwc_percent_revenue

        # UFCF = NOPAT + D&A - CapEx - ΔNWC
        projected_ufcf = projected_nopat + projected_dna - projected_capex - projected_nwc

        # Discount to present value
        discount_factor = (1 + assumptions.wacc) ** t
        pv_ufcf = projected_ufcf / discount_factor

        # Append to flat charting lists
        revenues.append(projected_revenue)
        ebits.append(projected_ebit)
        ufcfs.append(projected_ufcf)
        discounted_ufcfs.append(pv_ufcf)

        # Build transparent FinancialStatement for this projected year
        year_metrics = {
            "Revenue": FinancialMetric(
                value=projected_revenue,
                type="calculated",
                formula_string=(
                    f"PY Revenue ({prior_revenue:,.0f}) "
                    f"* (1 + {year_growth:.4f})"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
            "OperatingIncome_EBIT": FinancialMetric(
                value=projected_ebit,
                type="calculated",
                formula_string=f"Revenue ({projected_revenue:,.0f}) * {year_margin:.4f} margin",
                is_editable=False,
                normalization_confidence=1.0
            ),
            "NOPAT": FinancialMetric(
                value=projected_nopat,
                type="calculated",
                formula_string=(
                    f"EBIT ({projected_ebit:,.0f}) * (1 - {assumptions.tax_rate:.4f} tax)"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
            "DnA": FinancialMetric(
                value=projected_dna,
                type="calculated",
                formula_string=(
                    f"Revenue ({projected_revenue:,.0f}) * "
                    f"{assumptions.dna_percent_revenue:.4f} D&A rate"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
            "Capex": FinancialMetric(
                value=projected_capex,
                type="calculated",
                formula_string=(
                    f"Revenue ({projected_revenue:,.0f}) * "
                    f"{assumptions.capex_percent_revenue:.4f} CapEx rate"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
            "ChangesInWorkingCapital": FinancialMetric(
                value=projected_nwc,
                type="calculated",
                formula_string=(
                    f"Revenue ({projected_revenue:,.0f}) * "
                    f"{assumptions.nwc_percent_revenue:.4f} NWC rate"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
            "UFCF": FinancialMetric(
                value=projected_ufcf,
                type="calculated",
                formula_string=(
                    f"NOPAT ({projected_nopat:,.0f}) + D&A ({projected_dna:,.0f}) "
                    f"- CapEx ({projected_capex:,.0f}) - DeltaNWC ({projected_nwc:,.0f})"
                ),
                is_editable=False,
                normalization_confidence=1.0
            ),
        }

        projected_statements.append(FinancialStatement(
            period=f"FY{base_year + t}",
            period_type="annual",
            filing_metadata=historical_data.filing_metadata,
            metrics=year_metrics
        ))

    # ── Terminal Value (Gordon Growth Perpetuity) ─────────────────────────────
    # Use ufcfs[-1] — last item in list. NEVER ufcfs[5] (IndexError on 5-item list).
    final_ufcf = ufcfs[-1]
    tv_denominator = assumptions.wacc - assumptions.revenue_growth_terminal
    if tv_denominator <= 0:
        raise ValueError(
            f"WACC ({assumptions.wacc:.3f}) must exceed terminal growth rate "
            f"({assumptions.revenue_growth_terminal:.3f})."
        )

    terminal_value = (
        final_ufcf * (1 + assumptions.revenue_growth_terminal) / tv_denominator
    )
    terminal_value_multiple = terminal_value / final_ufcf
    discounted_tv = terminal_value / ((1 + assumptions.wacc) ** 5)

    # ── Enterprise and Equity Value ───────────────────────────────────────────
    enterprise_value = sum(discounted_ufcfs) + discounted_tv
    net_debt = total_debt - cash
    equity_value = enterprise_value - net_debt
    implied_share_price = equity_value / assumptions.shares_outstanding

    return DCFOutput(
        projected_statements=projected_statements,
        projected_revenues=revenues,
        projected_ebit=ebits,
        projected_ufcf=ufcfs,
        discounted_ufcf=discounted_ufcfs,
        terminal_value=terminal_value,
        terminal_value_multiple=terminal_value_multiple,
        discounted_tv=discounted_tv,
        enterprise_value=enterprise_value,
        equity_value=equity_value,
        implied_share_price=implied_share_price,
        net_debt=net_debt,
        input_assumptions=assumptions
    )
