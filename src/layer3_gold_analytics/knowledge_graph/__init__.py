"""Hybrid Governance Knowledge Graph Builder & Neo4j GDS Sync Package (SPEC_25).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

from src.layer3_gold_analytics.knowledge_graph.entity_resolver import (
    EntityResolutionResult,
    is_state_or_regulator,
    normalize_enterprise_name,
    normalize_person_name,
    resolve_entities,
)
from src.layer3_gold_analytics.knowledge_graph.graph_builder import (
    GovernanceGraphBuilder,
    compute_fallback_networkx_metrics,
    compute_tctd_2024_compliance,
)

__all__ = [
    "EntityResolutionResult",
    "GovernanceGraphBuilder",
    "compute_fallback_networkx_metrics",
    "compute_tctd_2024_compliance",
    "is_state_or_regulator",
    "normalize_enterprise_name",
    "normalize_person_name",
    "resolve_entities",
]
