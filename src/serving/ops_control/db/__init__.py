"""Database subpackage for Ops Control."""
from src.serving.ops_control.db.connection import get_sqlite_connection

__all__ = ["get_sqlite_connection"]
