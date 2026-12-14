"""Kiểm thử tích hợp truy vấn Time Travel trên Lakehouse Iceberg Warehouse theo Snapshot ID và TIMESTAMP AS OF."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pytest


def test_iceberg_time_travel_version_and_timestamp_as_of(tmp_path: Path):
    """Verify ACID snapshot commits, VERSION AS OF, TIMESTAMP AS OF, snapshot diffing, and rollback."""
    from src.layer3_gold_analytics.iceberg_time_travel import LakehouseTimeTravelManager

    warehouse_dir = tmp_path / "warehouse"
    manager = LakehouseTimeTravelManager(warehouse_dir=warehouse_dir)

    # Snapshot v1: Initial EOD batch (2 banks)
    df_v1 = pd.DataFrame(
        [
            {"symbol": "VCB", "date_id": "2026-10-01", "close_vnd": 91500.0, "volume": 1250000},
            {"symbol": "ACB", "date_id": "2026-10-01", "close_vnd": 25800.0, "volume": 4300000},
        ]
    )
    src_pq = tmp_path / "gold_fact_market_bars.parquet"
    df_v1.to_parquet(src_pq, index=False, compression="zstd")

    snap_v1 = manager.commit_snapshot(
        table_name="gold.fact_market_bars",
        source_parquet=src_pq,
        operation="OVERWRITE",
        committed_at="2026-10-01T15:00:00Z",
    )
    assert snap_v1["version"] == 1
    assert snap_v1["row_count"] == 2
    assert snap_v1["parent_snapshot_id"] is None

    # Snapshot v2: Revised EOD batch + new bank TCB (3 banks, VCB price adjusted)
    df_v2 = pd.DataFrame(
        [
            {"symbol": "VCB", "date_id": "2026-10-01", "close_vnd": 92000.0, "volume": 1300000},
            {"symbol": "ACB", "date_id": "2026-10-01", "close_vnd": 25800.0, "volume": 4300000},
            {"symbol": "TCB", "date_id": "2026-10-01", "close_vnd": 24100.0, "volume": 6100000},
        ]
    )
    df_v2.to_parquet(src_pq, index=False, compression="zstd")

    snap_v2 = manager.commit_snapshot(
        table_name="gold.fact_market_bars",
        source_parquet=src_pq,
        operation="APPEND",
        committed_at="2026-10-02T15:00:00Z",
    )
    assert snap_v2["version"] == 2
    assert snap_v2["row_count"] == 3
    assert snap_v2["parent_snapshot_id"] == snap_v1["snapshot_id"]

    # Verify list_snapshots returns ordered versions
    history = manager.list_snapshots("gold.fact_market_bars")
    assert len(history) == 2
    assert [h["version"] for h in history] == [1, 2]

    # Query AS OF VERSION 1 vs VERSION 2
    con = duckdb.connect(":memory:")
    try:
        res_v1 = manager.query_as_of_version(con, "gold.fact_market_bars", version=1)
        assert len(res_v1) == 2
        vcb_v1 = res_v1.loc[res_v1["symbol"] == "VCB", "close_vnd"].iloc[0]
        assert vcb_v1 == 91500.0

        res_v2 = manager.query_as_of_version(con, "gold.fact_market_bars", version=2)
        assert len(res_v2) == 3
        vcb_v2 = res_v2.loc[res_v2["symbol"] == "VCB", "close_vnd"].iloc[0]
        assert vcb_v2 == 92000.0

        # Query AS OF TIMESTAMP between v1 and v2 -> must return v1 state
        res_ts = manager.query_as_of_timestamp(
            con,
            "gold.fact_market_bars",
            as_of_timestamp="2026-10-01T20:00:00Z",
        )
        assert len(res_ts) == 2
        assert set(res_ts["symbol"]) == {"VCB", "ACB"}

        # Query AS OF TIMESTAMP before v1 -> must raise ValueError
        with pytest.raises(ValueError, match="No snapshot found"):
            manager.query_as_of_timestamp(
                con,
                "gold.fact_market_bars",
                as_of_timestamp="2026-09-30T00:00:00Z",
            )

        # Diff between v1 and v2
        diff = manager.diff_snapshots("gold.fact_market_bars", from_version=1, to_version=2)
        assert diff["row_delta"] == 1
        assert diff["from_row_count"] == 2
        assert diff["to_row_count"] == 3
        assert diff["checksum_changed"] is True

        # Rollback live Parquet to version 1
        rolled = manager.rollback_to_version("gold.fact_market_bars", target_parquet=src_pq, version=1)
        assert rolled["restored_version"] == 1
        restored_df = pd.read_parquet(src_pq)
        assert len(restored_df) == 2
        assert restored_df.loc[restored_df["symbol"] == "VCB", "close_vnd"].iloc[0] == 91500.0
    finally:
        con.close()

