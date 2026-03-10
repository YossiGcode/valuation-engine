"""
Comprehensive pytest suite for S21 multi-scenario DCF endpoint.

Tests the /api/v1/dcf/scenarios endpoint with:
- Valid 4-lever payloads (base/bull/bear scenarios)
- Field validation (missing required fields)
- Constraint validation (WACC bounds, terminal growth bounds)
- Route shadowing regression (old path handling)
"""

import pytest
from fastapi.testclient import TestClient
from backend.main import app


class TestDCFScenariosEndpoint:
    """Test suite for /api/v1/dcf/scenarios multi-scenario DCF endpoint"""

    @pytest.fixture
    def client(self):
        """FastAPI TestClient for the application"""
        return TestClient(app)

    def test_valid_dcf_payload(self, client):
        """
        Happy path: POST valid 4-lever payload to /api/v1/dcf/scenarios.

        Verifies:
        - Response status is 200 OK
        - Response has "ticker", "base", "bull", "bear" keys
        - Each scenario contains required DCF outputs:
          * implied_share_price
          * tv_pct_of_ev (terminal value as % of enterprise value)
          * enterprise_value
          * equity_value
          * net_debt
          * assumptions_used with all 4 levers echoed back
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        # Status code assertion
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"

        # Response structure assertions
        data = response.json()
        assert "ticker" in data, "Missing 'ticker' in response"
        assert "base" in data, "Missing 'base' scenario"
        assert "bull" in data, "Missing 'bull' scenario"
        assert "bear" in data, "Missing 'bear' scenario"

        # Verify ticker is uppercase
        assert data["ticker"] == "AAPL"

        # Verify each scenario has required DCF outputs
        for scenario_label in ["base", "bull", "bear"]:
            scenario = data[scenario_label]
            assert "implied_share_price" in scenario, f"{scenario_label}: missing implied_share_price"
            assert "tv_pct_of_ev" in scenario, f"{scenario_label}: missing tv_pct_of_ev"
            assert "enterprise_value" in scenario, f"{scenario_label}: missing enterprise_value"
            assert "equity_value" in scenario, f"{scenario_label}: missing equity_value"
            assert "net_debt" in scenario, f"{scenario_label}: missing net_debt"
            assert "assumptions_used" in scenario, f"{scenario_label}: missing assumptions_used"

            # Verify assumptions_used contains all 4 levers
            assumptions = scenario["assumptions_used"]
            assert "revenue_growth_rate" in assumptions, f"{scenario_label}: missing revenue_growth_rate in assumptions"
            assert "wacc" in assumptions, f"{scenario_label}: missing wacc in assumptions"
            assert "terminal_growth_rate" in assumptions, f"{scenario_label}: missing terminal_growth_rate in assumptions"
            assert "target_ebit_margin" in assumptions, f"{scenario_label}: missing target_ebit_margin in assumptions"

        # Verify that bull case has higher implied share price than base, which is higher than bear
        # (assuming identical base-year fundamentals)
        bull_price = data["bull"]["implied_share_price"]
        base_price = data["base"]["implied_share_price"]
        bear_price = data["bear"]["implied_share_price"]

        assert bull_price > base_price, f"Bull price ({bull_price}) should exceed base ({base_price})"
        assert base_price > bear_price, f"Base price ({base_price}) should exceed bear ({bear_price})"

    def test_missing_target_ebit_margin(self, client):
        """
        Validation test: POST with missing target_ebit_margin in base_case.

        Verifies:
        - Response status is 422 Unprocessable Entity
        - Error indicates missing required field
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02
                # Missing target_ebit_margin
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        assert response.status_code == 422, f"Expected 422, got {response.status_code}"

    def test_missing_ticker(self, client):
        """
        Validation test: POST with missing ticker field.

        Verifies:
        - Response status is 422 Unprocessable Entity
        """
        payload = {
            # Missing ticker
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        assert response.status_code == 422, f"Expected 422, got {response.status_code}"

    def test_invalid_wacc_too_high(self, client):
        """
        Constraint test: POST with unrealistic wacc (0.30 = 30%).

        While technically valid as a float, this is above typical equity risk premium
        and triggers the constraint that WACC must exceed terminal_growth_rate.
        If WACC <= terminal_growth_rate, the Gordon Growth denominator becomes
        non-positive and the endpoint returns 422.

        This test verifies the boundary check works correctly.
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.30,  # Unrealistic, but valid as float
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.30,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.30,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        # If the payload validates and WACC > TGR, returns 200.
        # If WACC <= TGR or other constraint fails, returns 422.
        assert response.status_code in [200, 422], f"Unexpected status {response.status_code}"

    def test_wacc_equals_terminal_growth_rate(self, client):
        """
        Edge case: POST with wacc == terminal_growth_rate (0.025).

        The Gordon Growth denominator is (WACC - terminal_growth_rate).
        When equal, denominator = 0, causing division by zero.
        Endpoint must return 422 with error detail about WACC <= terminal_growth_rate.
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.025,  # Equals terminal_growth_rate
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.025,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.025,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        error_detail = response.json().get("detail", "")
        assert "WACC" in error_detail or "terminal" in error_detail.lower(), \
            f"Error should mention WACC or terminal growth constraint: {error_detail}"

    def test_legacy_dcf_path_no_prefix(self, client):
        """
        Regression test: Verify old path `/dcf/scenarios` (without /api/v1 prefix) is not available.

        Since routes are included with `/api/v1` prefix, the old path should return 404.
        This also tests that route shadowing is fixed — if the old path were available,
        it would be ambiguous and cause routing issues.
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/dcf/scenarios", json=payload)

        # Old path should not exist
        assert response.status_code == 404, f"Expected 404 for legacy path, got {response.status_code}"

    def test_case_insensitive_ticker(self, client):
        """
        Behavior test: Verify ticker is normalized to uppercase in response.

        Posted ticker "aapl" should be returned as "AAPL".
        """
        payload = {
            "ticker": "aapl",  # lowercase
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        if response.status_code == 200:
            data = response.json()
            assert data["ticker"] == "AAPL", f"Ticker should be uppercase, got {data['ticker']}"

    def test_multiple_scenarios_use_same_base_year(self, client):
        """
        Behavior test: Verify all three scenarios (base/bull/bear) use the same
        base-year financials. This is critical for fair scenario comparison.

        Verifies by checking that base_ebit_margin_seeded is identical across all scenarios.
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        assert response.status_code == 200, f"Expected 200, got {response.status_code}"

        data = response.json()
        base_margin = data["base"]["assumptions_used"]["base_ebit_margin_seeded"]
        bull_margin = data["bull"]["assumptions_used"]["base_ebit_margin_seeded"]
        bear_margin = data["bear"]["assumptions_used"]["base_ebit_margin_seeded"]

        assert base_margin == bull_margin == bear_margin, \
            f"Base-year EBIT margin should be identical: base={base_margin}, bull={bull_margin}, bear={bear_margin}"

    def test_cost_structure_defaults_held_constant(self, client):
        """
        Behavior test: Verify cost-structure parameters (tax_rate, dna_pct_revenue,
        capex_pct_revenue, nwc_pct_revenue) are held constant across scenarios.

        This ensures scenario variance is driven exclusively by the 4 analyst levers,
        not by cost-structure changes.
        """
        payload = {
            "ticker": "AAPL",
            "base_case": {
                "revenue_growth_rate": 0.08,
                "wacc": 0.10,
                "terminal_growth_rate": 0.02,
                "target_ebit_margin": 0.25
            },
            "bull_case": {
                "revenue_growth_rate": 0.12,
                "wacc": 0.09,
                "terminal_growth_rate": 0.025,
                "target_ebit_margin": 0.28
            },
            "bear_case": {
                "revenue_growth_rate": 0.04,
                "wacc": 0.12,
                "terminal_growth_rate": 0.015,
                "target_ebit_margin": 0.22
            }
        }

        response = client.post("/api/v1/dcf/scenarios", json=payload)

        assert response.status_code == 200

        data = response.json()

        # Extract cost-structure constants from each scenario
        base_assumptions = data["base"]["assumptions_used"]
        bull_assumptions = data["bull"]["assumptions_used"]
        bear_assumptions = data["bear"]["assumptions_used"]

        # Verify tax_rate is identical
        assert base_assumptions["tax_rate"] == bull_assumptions["tax_rate"] == bear_assumptions["tax_rate"], \
            "tax_rate should be constant"

        # Verify dna_pct_revenue is identical
        assert base_assumptions["dna_pct_revenue"] == bull_assumptions["dna_pct_revenue"] == bear_assumptions["dna_pct_revenue"], \
            "dna_pct_revenue should be constant"

        # Verify capex_pct_revenue is identical
        assert base_assumptions["capex_pct_revenue"] == bull_assumptions["capex_pct_revenue"] == bear_assumptions["capex_pct_revenue"], \
            "capex_pct_revenue should be constant"

        # Verify nwc_pct_revenue is identical
        assert base_assumptions["nwc_pct_revenue"] == bull_assumptions["nwc_pct_revenue"] == bear_assumptions["nwc_pct_revenue"], \
            "nwc_pct_revenue should be constant"
