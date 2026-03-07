export interface FilingMetadata {
  cik: string;
  accession_number: string;
  filed_date: string;
}

export interface FinancialMetric {
  value: number;
  type: 'reported' | 'calculated' | 'assumption';
  source_tags: string[] | null;
  formula_string: string | null;
  is_editable: boolean;
  user_override: number | null;
  original_value: number | null;
  normalization_confidence: number;
}

export interface FinancialStatement {
  period: string;
  period_type: 'annual' | 'ttm' | 'quarterly';
  filing_metadata: FilingMetadata;
  metrics: Record<string, FinancialMetric>;
}

export interface DCFAssumptions {
  revenue_growth_rate: number;       // gt=0.0, lt=1.0
  revenue_growth_terminal: number;   // ge=0.0, le=0.03
  ebit_margin_base: number | null;   // null = auto-seed from history
  ebit_margin_terminal: number;
  tax_rate: number;
  wacc: number;
  dna_percent_revenue: number;
  capex_percent_revenue: number;
  nwc_percent_revenue: number;
  shares_outstanding: number;        // gt=0
  market_price?: number | null;      // null when Yahoo Finance is unavailable
}

export interface DCFOutput {
  projected_statements: FinancialStatement[];
  projected_revenues: number[];
  projected_ebit: number[];
  projected_ufcf: number[];
  discounted_ufcf: number[];
  terminal_value: number;
  terminal_value_multiple: number;
  discounted_tv: number;
  enterprise_value: number;
  equity_value: number;
  implied_share_price: number;
  net_debt: number;
  input_assumptions: DCFAssumptions;
}

// API error shape from FastAPI HTTPException
export interface APIError {
  detail: string;
}

export interface SensitivityCell {
  wacc: number;
  tgr: number;
  implied_price: number;
}

export interface SensitivityResponse {
  grid: SensitivityCell[][];
  current_wacc: number;
  current_tgr: number;
  market_price: number | null;
}

export interface CompsResponse {
  ticker: string;
  fiscal_year: number;
  market_cap: number | null;
  enterprise_value: number | null;
  ev_ebitda: number | null;
  ev_revenue: number | null;
  pe: number | null;
  dcf_implied_ev_ebitda: number | null;
  dcf_implied_ev_revenue: number | null;
  dcf_implied_pe: number | null;
}
