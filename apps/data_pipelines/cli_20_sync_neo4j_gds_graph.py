"""CLI Stage 20: Sync Knowledge Graph to Neo4j 5 + Execute 4 GDS Algorithms & Write Back.

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync import (
    Neo4jSyncConfig,
    sync_neo4j_gds_and_write_back,
)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    t0 = time.perf_counter()
    cfg = Neo4jSyncConfig.from_env()
    summary = sync_neo4j_gds_and_write_back(config=cfg)
    elapsed = time.perf_counter() - t0
    print("=" * 72)
    print(f"STAGE 20: NEO4J 5 + GDS SYNC COMPLETE ({elapsed:.2f}s)")
    print(f"  Metrics Engine: {summary['metrics_engine']}")
    print(f"  Nodes Synced: {summary['nodes_synced']:,} | Edges Synced: {summary['edges_synced']:,}")
    print(f"  Cycles Detected: {summary['cycles_detected']}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
