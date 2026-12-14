# -*- coding: utf-8 -*-
"""
src/domain_banking_mdm/macro_metadata.py
----------------------------------------
Domain Master Data (MDM) loader and registry for Vietnam Macroeconomic & Monetary Policy Indicators.
Aligns with SPEC_10, SPEC_07, and data/01_reference_mdm/macro/mdm_macro_indicators.json.
Enforces Pydantic v2 boundary validation, Day Count Conventions (ACT/365 vs ACT/360), and Point-in-Time rules.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class MacroIndicatorSpec(BaseModel):
    """Pydantic model representing a master data specification for a macroeconomic indicator."""
    model_config = ConfigDict(frozen=True)

    indicator_code: str = Field(description="Unique indicator code (e.g., VN10Y, VNIBOR_3M)")
    indicator_name: str = Field(description="Descriptive Vietnamese name")
    category: str = Field(description="Indicator category: SOVEREIGN_DEBT, MONETARY_POLICY, POLICY_RATE, etc.")
    primary_source: str = Field(description="Primary official source")
    secondary_source: Optional[str] = Field(None, description="Secondary cross-check source")
    tenor_years: Optional[float] = Field(None, description="Tenor expressed in years")
    unit: str = Field(description="Measurement unit: PERCENT_PA, VND_PER_USD, etc.")
    day_count_convention: str = Field(description="Day count standard: ACT_365, ACT_360, MONTHLY_POINT_IN_TIME")
    tolerance_delta_bps: float = Field(default=0.0, description="Cross-source reconciliation tolerance in basis points")
    point_in_time_rule: str = Field(description="Point-in-Time lock and publication rule to prevent lookahead bias")


class MacroMetadataRegistry:
    """Master Data Registry for loading and querying macroeconomic indicators."""

    def __init__(self, json_path: Optional[str | Path] = None):
        if json_path is None:
            # Default to canonical Lakehouse MDM location
            from config.paths import ZONE_01_REFERENCE_MDM
            self.json_path = ZONE_01_REFERENCE_MDM / "macro" / "mdm_macro_indicators.json"
        else:
            self.json_path = Path(json_path)

        self._indicators: Dict[str, MacroIndicatorSpec] = {}
        self._load_registry()

    def _load_registry(self) -> None:
        """Parse and validate JSON against Pydantic schema."""
        if not self.json_path.exists():
            raise FileNotFoundError(f"Macro MDM definition file not found: {self.json_path}")

        with open(self.json_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)

        for item in raw_data:
            spec = MacroIndicatorSpec(**item)
            self._indicators[spec.indicator_code.upper()] = spec

    def get_indicator(self, indicator_code: str) -> Optional[MacroIndicatorSpec]:
        """Lookup an indicator specification by its code."""
        return self._indicators.get(indicator_code.strip().upper())

    def get_all_indicators(self) -> List[MacroIndicatorSpec]:
        """Return all registered macroeconomic indicators."""
        return list(self._indicators.values())

    def get_indicators_by_category(self, category: str) -> List[MacroIndicatorSpec]:
        """Filter indicators by category (case-insensitive)."""
        target = category.strip().upper()
        return [ind for ind in self._indicators.values() if ind.category.upper() == target]

    def get_day_count_convention(self, indicator_code: str) -> str:
        """Retrieve day count convention for an indicator (raises KeyError if not found)."""
        ind = self.get_indicator(indicator_code)
        if not ind:
            raise KeyError(f"Unknown indicator code: '{indicator_code}'")
        return ind.day_count_convention

    def get_tolerance_delta_bps(self, indicator_code: str) -> float:
        """Retrieve tolerance in basis points for cross-source reconciliation."""
        ind = self.get_indicator(indicator_code)
        if not ind:
            raise KeyError(f"Unknown indicator code: '{indicator_code}'")
        return ind.tolerance_delta_bps

    def get_point_in_time_rule(self, indicator_code: str) -> str:
        """Retrieve point in time publication rule."""
        ind = self.get_indicator(indicator_code)
        if not ind:
            raise KeyError(f"Unknown indicator code: '{indicator_code}'")
        return ind.point_in_time_rule

    def is_interbank_act360(self, indicator_code: str) -> bool:
        """Check if the indicator uses money market ACT/360 day count convention."""
        ind = self.get_indicator(indicator_code)
        if not ind:
            return False
        return ind.day_count_convention.upper() == "ACT_360"

    def convert_day_count_to_act365(self, value: float, indicator_code: str) -> float:
        """Standardize rate to ACT/365 if it originates from an ACT/360 money market rate.

        Formula: Rate_ACT365 = Rate_ACT360 * (365 / 360)
        """
        if self.is_interbank_act360(indicator_code):
            return value * (365.0 / 360.0)
        return value
