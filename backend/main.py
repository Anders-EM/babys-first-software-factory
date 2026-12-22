"""App entry point: FastAPI wrapped by the Socket.IO server.

Run with `uvicorn backend.main:app`.
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import socketio
from dotenv import load_dotenv

# Load local secrets before importing modules that read settings at import time.
# Variables already set in the environment take precedence.
load_dotenv(Path(__file__).resolve().parent.parent / ".env" / ".env.example")

from fastapi import FastAPI, Response  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from backend.factory import jobs  # noqa: E402
from backend.factory.routes import router as factory_router  # noqa: E402
from backend.lobby import events, messages  # noqa: E402

# Show job progress from backend modules alongside Uvicorn's logs.
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
CHAT_CLEANUP_INTERVAL_SECONDS = 60 * 60

_MISSING_BUILD_PAGE = """
<!doctype html>
<html lang="en">
  <head><meta charset="UTF-8"><title>Software Factory</title></head>
  <body>
    <main>
      <h1>Frontend build not found</h1>
      <p>Build the frontend with <code>npm --prefix frontend run build</code>,
      or start the Vite development server with
      <code>npm --prefix frontend run dev</code>.</p>
      <p><a href="/api/health">API Health</a></p>
      <p><a href="/docs">API Docs</a></p>
    </main>
  </body>
</html>
"""


async def _delete_expired_messages_forever() -> None:
    while True:
        try:
            deleted = await asyncio.to_thread(messages.delete_expired)
            if deleted:
                logger.info("Deleted %d expired lobby message(s)", deleted)
        except Exception:
            logger.exception("Lobby message cleanup failed")
        await asyncio.sleep(CHAT_CLEANUP_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Jobs run in this process, so any still marked running were cut off by a restart.
    jobs.recover_interrupted()
    cleanup = asyncio.create_task(_delete_expired_messages_forever())
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup


fastapi_app = FastAPI(title="Software Factory API", lifespan=lifespan)


@fastapi_app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@fastapi_app.get("/api/version")
def version() -> dict[str, str]:
    return {"version": "0.1.0"}


@fastapi_app.get("/")
def home() -> Response:
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return HTMLResponse(_MISSING_BUILD_PAGE)


fastapi_app.include_router(factory_router)
frontend_assets = FRONTEND_DIST / "assets"
if frontend_assets.is_dir():
    fastapi_app.mount(
        "/assets", StaticFiles(directory=frontend_assets), name="frontend-assets"
    )

# The default CORS setting only accepts connections from the page's own origin.
socket_server = socketio.AsyncServer(async_mode="asgi", max_http_buffer_size=16 * 1024)
events.register(socket_server)
app = socketio.ASGIApp(socket_server, other_asgi_app=fastapi_app)
