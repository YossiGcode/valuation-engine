from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Literal


class FilingMetadata(BaseModel):
    cik: str
    accession_number: str
    filed_date: str


class FinancialMetric(BaseModel):
    value: float
    type: Literal["reported", "calculated", "assumption"]
    source_tags: Optional[List[str]] = Field(default=None, description="SEC XBRL tags used")
    formula_string: Optional[str] = Field(default=None, description="Math logic if calculated")
    is_editable: bool
    user_override: Optional[float] = None
    original_value: Optional[float] = None
    normalization_confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    def model_post_init(self, __context):
        if self.original_value is None:
            self.original_value = self.value


class FinancialStatement(BaseModel):
    period: str
    period_type: Literal["annual", "ttm", "quarterly"]
    filing_metadata: FilingMetadata
    metrics: Dict[str, FinancialMetric]


class DCFAssumptions(BaseModel):
    # Growth drivers
    revenue_growth_rate: float = Field(
        gt=0.0, lt=1.0,
        description="Year 1 revenue growth rate. Linearly interpolates to revenue_growth_terminal."
    )
    revenue_growth_terminal: float = Field(
        ge=0.0, le=0.03,
        description="Perpetuity growth rate. Hard cap at 3% prevents WACC-g <= 0."
    )
    # Margin drivers — base is seeded from history if None
    ebit_margin_base: Optional[float] = Field(
        default=None, ge=0.0, le=1.0,
        description="EBIT margin for Year 1 baseline. Auto-seeded from historical EBIT/Revenue if None."
    )
    ebit_margin_terminal: float = Field(
        gt=0.0, lt=1.0,
        description="Target EBIT margin by Year 5. Linearly interpolated from base."
    )
    # Cost structure
    tax_rate: float = Field(ge=0.0, le=0.5, description="Effective corporate tax rate.")
    wacc: float = Field(gt=0.0, lt=0.25, description="Weighted Average Cost of Capital.")
    dna_percent_revenue: float = Field(
        default=0.023, ge=0.0, le=0.10,
        description="D&A as % of revenue. Non-cash add-back in UFCF bridge."
    )
    capex_percent_revenue: float = Field(ge=0.0, le=0.15, description="CapEx as % of revenue.")
    nwc_percent_revenue: float = Field(ge=0.0, le=0.30, description="Change in NWC as % of revenue.")
    # Equity bridge
    shares_outstanding: float = Field(gt=0, description="Diluted shares for implied price calc.")
    # Market price for upside/downside calculation
    market_price: Optional[float] = None


class DCFOutput(BaseModel):
    # Explainability layer — full FinancialStatement per projected year
    projected_statements: List[FinancialStatement]
    # Charting convenience fields — flat lists for Chart.js direct consumption
    projected_revenues: List[float]
    projected_ebit: List[float]
    projected_ufcf: List[float]
    discounted_ufcf: List[float]
    # Terminal value
    terminal_value: float
    terminal_value_multiple: float      # TV / Year 5 FCF — useful for TV/EV% display
    discounted_tv: float
    # Valuation output
    enterprise_value: float
    equity_value: float
    implied_share_price: float
    net_debt: float                     # positive = net debt, negative = net cash position
    # Full audit trail
    input_assumptions: DCFAssumptions


class SeedAssumptionsResponse(BaseModel):
    """Response model for GET /seed-assumptions/{ticker}.

    Mirrors DCFAssumptions field names for safe spread merge on frontend.
    shares_outstanding has no gt=0 constraint — 0 means ticker not found.
    """
    revenue_growth_rate: float = 0.06
    revenue_growth_terminal: float = 0.025
    ebit_margin_base: Optional[float] = None
    ebit_margin_terminal: float = 0.28
    tax_rate: float = 0.16
    wacc: float = 0.09
    dna_percent_revenue: float = 0.023
    capex_percent_revenue: float = 0.024
    nwc_percent_revenue: float = 0.010
    shares_outstanding: float = 0.0   # no gt=0 constraint; 0 = not found
    market_price: Optional[float] = None


class SensitivityRequest(BaseModel):
    base_assumptions: DCFAssumptions
    wacc_range: List[float] = Field(default=[0.08, 0.12, 0.01])   # [min, max, step]
    tgr_range: List[float] = Field(default=[0.02, 0.04, 0.005])   # [min, max, step]

    @field_validator('wacc_range', 'tgr_range')
    @classmethod
    def must_be_three(cls, v):
        if len(v) != 3:
            raise ValueError('range must be [min, max, step]')
        return v


class SensitivityCell(BaseModel):
    wacc: float
    tgr: float
    implied_price: float


class SensitivityResponse(BaseModel):
    grid: List[List[SensitivityCell]]   # outer = wacc rows, inner = tgr cols
    current_wacc: float
    current_tgr: float
    market_price: Optional[float]


class CompsResponse(BaseModel):
    ticker: str
    fiscal_year: int
    market_cap: Optional[float] = None
    enterprise_value: Optional[float] = None
    ev_ebitda: Optional[float] = None
    ev_revenue: Optional[float] = None
    pe: Optional[float] = None
    dcf_implied_ev_ebitda: Optional[float] = None
    dcf_implied_ev_revenue: Optional[float] = None
    dcf_implied_pe: Optional[float] = None
