"""Routers subpackage for Ops Control."""
from src.serving.ops_control.routers.ops_auth_router import auth_router, users_router
from src.serving.ops_control.routers.ops_audit_router import audit_router
from src.serving.ops_control.routers.ops_governance_router import governance_router
from src.serving.ops_control.routers.ops_monitoring_router import monitoring_router
from src.serving.ops_control.routers.ops_execution_router import execution_router

__all__ = [
    "auth_router",
    "users_router",
    "audit_router",
    "governance_router",
    "monitoring_router",
    "execution_router",
]

