"""Tests for strict Pydantic v2 Data Contract schema and 5 canonical YAML contracts."""
from __future__ import annotations

from pathlib import Path

import pytest

from config.paths import DATA_CONTRACTS_DIR

EXPECTED_PILLARS = {
    "market_bars",
    "news_articles",
    "ir_filings",
    "financial_statements",
    "macro_indicators",
}


def test_load_all_five_canonical_yaml_contracts_passes_strict_pydantic():
    from src.layer2_silver_curation.contracts.contract_schema import load_all_contracts

    contracts = load_all_contracts(DATA_CONTRACTS_DIR)
    assert set(contracts.keys()) == EXPECTED_PILLARS
    for pillar, contract in contracts.items():
        assert contract.pillar == pillar
        assert contract.contract_version == "1.0"
        assert len(contract.primary_key) >= 1
        assert contract.circuit_breaker.min_batch_size_for_ratio >= 1
        assert 0.0 < contract.circuit_breaker.max_quarantine_ratio <= 1.0
        assert len(contract.columns) >= 4

    mkt = contracts["market_bars"]
    assert mkt.circuit_breaker.max_quarantine_ratio == 0.10
    assert any(r.rule_type == "ohlcv_geometry" for r in mkt.cross_column_rules)
    tf_col = next(c for c in mkt.columns if c.name == "timeframe")
    assert tf_col.allowed_values is not None and "1D" in tf_col.allowed_values

    news = contracts["news_articles"]
    url_col = next(c for c in news.columns if c.name == "url")
    assert url_col.violation_reason == "MISSING_SOURCE_URL"
    assert url_col.regex == "^https?://"
    assert any(g.name == "single_date_fallback_guard" for g in news.distribution_guards)

    ir = contracts["ir_filings"]
    assert any(g.group_by == "fiscal_year" and g.max_single_value_share == 0.15 for g in ir.distribution_guards)

    fin = contracts["financial_statements"]
    item_col = next(c for c in fin.columns if c.name == "item_code")
    assert item_col.forbidden_regex is not None

    macro = contracts["macro_indicators"]
    vn10y_col = next(c for c in macro.columns if c.name == "vn10y")
    assert vn10y_col.min_value is not None and vn10y_col.min_value <= 0.12


def test_contract_schema_negative_validation_cases(tmp_path: Path):
    from src.layer2_silver_curation.contracts.contract_schema import (
        load_all_contracts,
        load_contract,
    )

    # Unknown field rejected
    bad_extra = tmp_path / "extra.yaml"
    bad_extra.write_text(
        """
contract_version: "1.0"
pillar: "news_articles"
owner: "test"
target_silver_table: "silver.news_articles_enriched"
target_gold_table: "gold.fact_news_signals"
primary_key: ["article_id"]
unknown_typo_key: true
columns:
  - name: "article_id"
    dtype: "string"
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown_typo_key"):
        load_contract(bad_extra)

    # Invalid regex and forbidden_regex rejected
    for field in ("regex", "forbidden_regex"):
        bad_re = tmp_path / f"bad_{field}.yaml"
        bad_re.write_text(
            f"""
contract_version: "1.0"
pillar: "news_articles"
owner: "test"
target_silver_table: "silver.news_articles_enriched"
target_gold_table: "gold.fact_news_signals"
primary_key: ["article_id"]
columns:
  - name: "url"
    dtype: "string"
    {field}: "[unclosed"
""",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="regex"):
            load_contract(bad_re)

    # min_value > max_value rejected
    bad_bounds = tmp_path / "bounds.yaml"
    bad_bounds.write_text(
        """
contract_version: "1.0"
pillar: "macro_indicators"
owner: "test"
target_silver_table: "silver.macro_daily_aligned"
target_gold_table: "gold.fact_macro_daily"
primary_key: ["date"]
columns:
  - name: "vn10y"
    dtype: "float"
    min_value: 20.0
    max_value: 5.0
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="min_value"):
        load_contract(bad_bounds)

    # Invalid max_quarantine_ratio rejected
    for bad_ratio in (0.0, 1.5):
        p_ratio = tmp_path / f"ratio_{str(bad_ratio).replace('.', '_')}.yaml"
        p_ratio.write_text(
            f"""
contract_version: "1.0"
pillar: "news_articles"
owner: "test"
target_silver_table: "silver.news_articles_enriched"
target_gold_table: "gold.fact_news_signals"
primary_key: ["article_id"]
circuit_breaker:
  max_quarantine_ratio: {bad_ratio}
columns:
  - name: "article_id"
    dtype: "string"
""",
            encoding="utf-8",
        )
        with pytest.raises(ValueError):
            load_contract(p_ratio)

    # Duplicate columns rejected
    dup_yaml = tmp_path / "dup.yaml"
    dup_yaml.write_text(
        """
contract_version: "1.0"
pillar: "news_articles"
owner: "test"
target_silver_table: "silver.news_articles_enriched"
target_gold_table: "gold.fact_news_signals"
primary_key: ["article_id"]
columns:
  - name: "article_id"
    dtype: "string"
  - name: "article_id"
    dtype: "string"
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_contract(dup_yaml)

    # Missing file and empty/non-mapping YAML rejected
    with pytest.raises(FileNotFoundError):
        load_contract(tmp_path / "missing.yaml")
    empty_yaml = tmp_path / "empty.yaml"
    empty_yaml.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_contract(empty_yaml)

    # Duplicate pillar across two files rejected
    dup_dir = tmp_path / "dup_dir"
    dup_dir.mkdir()
    minimal = """
contract_version: "1.0"
pillar: "news_articles"
owner: "test"
target_silver_table: "silver.news_articles_enriched"
target_gold_table: "gold.fact_news_signals"
primary_key: ["article_id"]
columns:
  - name: "article_id"
    dtype: "string"
"""
    (dup_dir / "a.yaml").write_text(minimal, encoding="utf-8")
    (dup_dir / "b.yaml").write_text(minimal, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate pillar"):
        load_all_contracts(dup_dir)
