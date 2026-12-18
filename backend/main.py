import logging
from pathlib import Path

from dotenv import load_dotenv

# Load local secrets before importing modules that read settings at import time.
# Variables already set in the environment take precedence.
load_dotenv(Path(__file__).resolve().parent.parent / ".env" / ".env.example")

from fastapi import FastAPI  # noqa: E402

from backend.routes import router  # noqa: E402

# Show job progress from backend modules alongside Uvicorn's logs.
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Software Factory API")
app.include_router(router)
