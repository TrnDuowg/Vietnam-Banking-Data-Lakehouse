"""News Sources Module exporting Base and Specific Adapters."""

from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter
from src.layer1_bronze_ingestion.news_adapters.cafef_adapter import CafeFAdapter
from src.layer1_bronze_ingestion.news_adapters.vietstock_adapter import VietstockAdapter
from src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter import VnEconomyAdapter
from src.layer1_bronze_ingestion.news_adapters.vietnambiz_adapter import VietnamBizAdapter

__all__ = [
    "BaseNewsSourceAdapter",
    "CafeFAdapter",
    "VietstockAdapter",
    "VnEconomyAdapter",
    "VietnamBizAdapter"
]
