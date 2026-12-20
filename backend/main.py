import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Load local secrets before importing modules that read settings at import time.
# Variables already set in the environment take precedence.
load_dotenv(Path(__file__).resolve().parent.parent / ".env" / ".env.example")

from fastapi import FastAPI  # noqa: E402

from backend import jobs  # noqa: E402
from backend.routes import router  # noqa: E402

# Show job progress from backend modules alongside Uvicorn's logs.
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Jobs run in this process, so any still marked running were cut off by a restart.
    jobs.recover_interrupted()
    yield


app = FastAPI(title="Software Factory API", lifespan=lifespan)
app.include_router(router)
