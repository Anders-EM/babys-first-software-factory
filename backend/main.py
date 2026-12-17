from fastapi import FastAPI

from backend.routes import router

app = FastAPI(title="Software Factory API")
app.include_router(router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
