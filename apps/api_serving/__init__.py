"""FastAPI Serving Application Package for Banking Lakehouse."""
from src.serving.api import app
from src.serving.duckdb_client import DuckDBServingClient

__all__ = ["app", "DuckDBServingClient"]
