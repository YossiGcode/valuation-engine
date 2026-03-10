import pytest
from unittest.mock import patch, MagicMock
from data.normalization import normalize_raw_filing, _extract_value_for_period
from schemas.financials import FinancialStatement


class TestNormalizationHappyPath:
    """Test suite for normalize_raw_filing function"""

    def test_known_tag_maps_to_revenue(self):
        """
        Happy path: A known XBRL tag (SalesRevenueNet) correctly maps to Revenue UCoA key.

        Verifies:
        - Known tag is matched and extracted
        - FinancialMetric created with type="reported" and confidence=1.0
        - Source tag is correctly recorded
        - Value is preserved
        """
        mock_xbrl = {
            "facts": {
                "us-gaap": {
                    "SalesRevenueNet": {
                        "units": {
                            "USD": [
                                {
                                    "val": 394328000000,
                                    "frame": "CY2024",
                                    "form": "10-K",
                                    "filed": "2024-11-01"
                                }
                            ]
                        }
                    }
                }
            }
        }

        result = normalize_raw_filing(
            raw_xbrl_json=mock_xbrl,
            period="FY2024",
            period_type="annual",
            filing_metadata={
                "cik": "0000320193",
                "accession_number": "0000320193-24-000123",
                "filed_date": "2024-11-01"
            }
        )

        # Assertions
        assert "Revenue" in result["metrics"]
        assert result["metrics"]["Revenue"]["value"] == 394328000000
        assert result["metrics"]["Revenue"]["type"] == "reported"
        assert result["metrics"]["Revenue"]["normalization_confidence"] == 1.0
        assert "SalesRevenueNet" in result["metrics"]["Revenue"]["source_tags"]
        assert result["period"] == "FY2024"
        assert result["period_type"] == "annual"

    def test_missing_ucoa_keys_skipped_silently(self):
        """
        Missing UCOA keys are skipped silently — no LLM classification fallback.

        Verifies:
        - Empty XBRL (no matching tags) results in empty metrics
        - Classifier is NOT called for missing UCOA keys
        - Logging function is called to record the no-match condition
        - Schema remains valid with empty metrics dict
        """
        mock_xbrl = {"facts": {"us-gaap": {}}}

        with patch("data.normalization.classify_unknown_tag", return_value="Revenue") as mock_clf, \
             patch("data.normalization.log_unknown_tag") as mock_log:

            result = normalize_raw_filing(
                raw_xbrl_json=mock_xbrl,
                period="FY2024",
                period_type="annual",
                filing_metadata={
                    "cik": "0000320193",
                    "accession_number": "0000320193-24-000123",
                    "filed_date": "2024-11-01"
                }
            )

        # Verify classifier was NOT called (missing UCOA keys don't trigger classification)
        assert not mock_clf.called

        # Verify logging was called for no-match conditions
        assert mock_log.called

        # Metrics should be empty or sparse (no XBRL data to normalize)
        assert isinstance(result["metrics"], dict)
        assert result["period"] == "FY2024"
        assert result["period_type"] == "annual"

    def test_unclassified_tag_does_not_break_schema(self):
        """
        Unclassified tags are safely skipped without breaking schema validity.

        Verifies:
        - Empty XBRL generates some result
        - "UNCLASSIFIED" tags are NOT added to metrics
        - Result still conforms to FinancialStatement schema
        - Pydantic validation succeeds despite missing data
        """
        mock_xbrl = {"facts": {"us-gaap": {}}}

        with patch("data.normalization.classify_unknown_tag", return_value="UNCLASSIFIED"), \
             patch("data.normalization.log_unknown_tag"):

            result = normalize_raw_filing(
                raw_xbrl_json=mock_xbrl,
                period="FY2024",
                period_type="annual",
                filing_metadata={
                    "cik": "0000320193",
                    "accession_number": "0000320193-24-000123",
                    "filed_date": "2024-11-01"
                }
            )

        # Verify UNCLASSIFIED is not in metrics
        assert "UNCLASSIFIED" not in result["metrics"]

        # Verify schema validation succeeds
        statement = FinancialStatement(**result)
        assert statement is not None
        assert statement.period == "FY2024"
        assert statement.period_type == "annual"
        assert isinstance(statement.metrics, dict)

    def test_frame_based_fiscal_year_filtering(self):
        """
        Frame-based filtering: the frame parameter (e.g., 'CY2024') already encodes
        the fiscal year, so the extraction correctly returns data for the requested
        frame while ignoring data from other frames.

        The SEC EDGAR fy field is unreliable (it represents filing year, not data year),
        so we rely on frame-based filtering.

        Verifies:
        - Only entries matching the target frame are returned
        - Entries with different frames are excluded, regardless of filed date
        """
        mock_fact_data = {
            "units": {
                "shares": [
                    {
                        "val": 4339143313,  # FY2024 value
                        "frame": "CY2024Q4I",
                        "form": "10-K",
                        "filed": "2026-02-18",  # Recently filed
                        "fy": 2025,  # fy is filing year, not data year
                        "end": "2024-12-31"
                    },
                    {
                        "val": 4298765432,  # FY2025 value
                        "frame": "CY2025Q4I",  # Different frame
                        "form": "10-K",
                        "filed": "2026-02-18",
                        "fy": 2025,
                        "end": "2025-12-31"
                    }
                ]
            }
        }

        # Request CY2024Q4I frame: should return only the FY2024 value
        result = _extract_value_for_period(mock_fact_data, "CY2024Q4I")
        assert result == 4339143313.0, f"Expected 4339143313.0 for CY2024Q4I, got {result}"

        # Request CY2025Q4I frame: should return only the FY2025 value
        result = _extract_value_for_period(mock_fact_data, "CY2025Q4I")
        assert result == 4298765432.0, f"Expected 4298765432.0 for CY2025Q4I, got {result}"

    def test_most_recent_amendment_within_frame(self):
        """
        Amendment handling: when multiple entries exist for the same frame,
        return the most recently filed one (captures restatements/amendments).

        Verifies:
        - Most recent filing date wins within a frame
        - Earlier versions are ignored
        """
        mock_fact_data = {
            "units": {
                "USD": [
                    {
                        "val": 349585000000,  # Original
                        "frame": "CY2024",
                        "form": "10-K",
                        "filed": "2025-02-15"
                    },
                    {
                        "val": 349592000000,  # Restated/amended
                        "frame": "CY2024",
                        "form": "10-K",
                        "filed": "2025-03-20"  # More recent filing
                    }
                ]
            }
        }

        # Should return the most recently filed value
        result = _extract_value_for_period(mock_fact_data, "CY2024")
        assert result == 349592000000.0, f"Expected 349592000000.0 (most recent), got {result}"
