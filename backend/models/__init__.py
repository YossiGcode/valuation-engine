from pydantic import BaseModel, Field


class ScenarioAssumptions(BaseModel):
    """
    Lightweight assumption set for a single DCF scenario.

    Intentionally minimal — only the three knobs that differ meaningfully
    between bull, base, and bear cases in a Gordon Growth model:
      - revenue_growth_rate  : near-term annual top-line growth
      - wacc                 : discount rate (risk-adjusted cost of capital)
      - terminal_growth_rate : perpetuity growth rate (Gordon Growth 'g')
    """
    revenue_growth_rate: float = Field(
        ...,
        gt=0.0, lt=1.0,
        description="Near-term annual revenue growth rate applied uniformly across the 5-year projection."
    )
    wacc: float = Field(
        ...,
        gt=0.0, lt=0.25,
        description="Weighted Average Cost of Capital used as the discount rate."
    )
    terminal_growth_rate: float = Field(
        ...,
        ge=0.0, le=0.03,
        description="Gordon Growth perpetuity rate. Hard cap at 3% to prevent WACC - g <= 0."
    )
    target_ebit_margin: float = Field(
        ...,
        gt=0.0, lt=1.0,
        description=(
            "Target EBIT margin at the end of Year 5. "
            "Linearly interpolated from the historical base-year margin, "
            "allowing each scenario to reflect a distinct margin expansion/compression path."
        )
    )


class DCFPayload(BaseModel):
    """
    Request body for the multi-scenario DCF endpoint.

    Bundles all three scenario assumption objects with the target ticker.
    The ticker drives the SEC EDGAR fetch for live historical financials.
    """
    ticker: str = Field(..., description="Stock ticker symbol, e.g. 'AAPL'.")
    base_case: ScenarioAssumptions
    bull_case: ScenarioAssumptions
    bear_case: ScenarioAssumptions
