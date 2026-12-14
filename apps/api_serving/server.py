"""FastAPI Application Server Entrypoint for Production Serving Engine (Port 8000)."""

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.serving.api import app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.serving.api:app", host="127.0.0.1", port=8000, reload=True)
