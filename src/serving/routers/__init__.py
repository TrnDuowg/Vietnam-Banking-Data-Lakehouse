"""Domain APIRouters for Banking Lakehouse Serving Engine."""

from .market import router as market_router
from .financials import router as financials_router
from .macro import router as macro_router
from .news import router as news_router
from .ta_lab import router as ta_lab_router
from .graph import router as graph_router
from .alerts import router as alerts_router

__all__ = [
    "market_router",
    "financials_router",
    "macro_router",
    "news_router",
    "ta_lab_router",
    "graph_router",
    "alerts_router",
]
