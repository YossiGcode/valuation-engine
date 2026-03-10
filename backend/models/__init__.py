from pydantic import BaseModel


class ScenarioAssumptions(BaseModel):
    revenue_growth_rate: float
    wacc: float
    terminal_growth_rate: float
    target_ebit_margin: float


class DCFPayload(BaseModel):
    ticker: str
    base_case: ScenarioAssumptions
    bull_case: ScenarioAssumptions
    bear_case: ScenarioAssumptions
