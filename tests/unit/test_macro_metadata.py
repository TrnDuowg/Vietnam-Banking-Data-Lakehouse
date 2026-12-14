# -*- coding: utf-8 -*-
"""
tests/unit/test_macro_metadata.py
---------------------------------
Unit tests for MacroMetadataRegistry and MacroIndicatorSpec.
"""
import pytest
from pydantic import ValidationError

from src.domain_banking_mdm.macro_metadata import MacroIndicatorSpec, MacroMetadataRegistry


def test_macro_metadata_registry_load_all():
    """Verify registry loads all 15 macroeconomic indicators from MDM JSON."""
    registry = MacroMetadataRegistry()
    indicators = registry.get_all_indicators()
    assert len(indicators) == 15

    codes = {ind.indicator_code for ind in indicators}
    assert "VN10Y" in codes
    assert "VN05Y" in codes
    assert "VN02Y" in codes
    assert "VN01Y" in codes
    assert "VNIBOR_ON" in codes
    assert "VNIBOR_3M" in codes
    assert "SBV_REFINANCING" in codes
    assert "USD_VND_CENTRAL" in codes
    assert "CPI_YOY" in codes


def test_macro_indicator_spec_immutability():
    """Verify MacroIndicatorSpec is frozen and immutable."""
    registry = MacroMetadataRegistry()
    vn10y = registry.get_indicator("VN10Y")
    assert vn10y is not None
    assert vn10y.indicator_code == "VN10Y"
    assert vn10y.category == "SOVEREIGN_DEBT"
    assert vn10y.day_count_convention == "ACT_365"

    with pytest.raises(ValidationError):
        # Trying to mutate a frozen model field raises ValidationError
        vn10y.tolerance_delta_bps = 99.0  # type: ignore


def test_macro_indicator_categories_filtering():
    """Verify filtering indicators by category."""
    registry = MacroMetadataRegistry()
    sovereign = registry.get_indicators_by_category("SOVEREIGN_DEBT")
    assert len(sovereign) == 4
    sov_codes = {ind.indicator_code for ind in sovereign}
    assert sov_codes == {"VN10Y", "VN05Y", "VN02Y", "VN01Y"}

    monetary = registry.get_indicators_by_category("MONETARY_POLICY")
    assert len(monetary) == 4
    mon_codes = {ind.indicator_code for ind in monetary}
    assert mon_codes == {"VNIBOR_ON", "VNIBOR_1W", "VNIBOR_1M", "VNIBOR_3M"}


def test_day_count_convention_and_standardization():
    """Verify ACT/360 day count check and conversion to ACT/365."""
    registry = MacroMetadataRegistry()

    # Interbank uses ACT_360
    assert registry.is_interbank_act360("VNIBOR_3M") is True
    assert registry.get_day_count_convention("VNIBOR_3M") == "ACT_360"

    # Standardize 4.5% ACT/360 -> ACT/365
    converted = registry.convert_day_count_to_act365(4.5, "VNIBOR_3M")
    expected = 4.5 * (365.0 / 360.0)
    assert abs(converted - expected) < 1e-9

    # Sovereign bond uses ACT_365
    assert registry.is_interbank_act360("VN10Y") is False
    assert registry.get_day_count_convention("VN10Y") == "ACT_365"
    assert registry.convert_day_count_to_act365(2.5, "VN10Y") == 2.5


def test_error_handling_unknown_indicator():
    """Verify appropriate error handling for non-existent indicator codes."""
    registry = MacroMetadataRegistry()
    assert registry.get_indicator("UNKNOWN_XYZ") is None

    with pytest.raises(KeyError):
        registry.get_day_count_convention("UNKNOWN_XYZ")

    with pytest.raises(KeyError):
        registry.get_tolerance_delta_bps("UNKNOWN_XYZ")

    with pytest.raises(KeyError):
        registry.get_point_in_time_rule("UNKNOWN_XYZ")
