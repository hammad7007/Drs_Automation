from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app import auth, billing, notify, onboarding, posts, publishing, routes, social, storage, topics
from app.config import settings
from app.db import engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.env == "development":
        storage.ensure_bucket()  # production buckets are provisioned by the operator
    yield


app = FastAPI(title="DocContent AI API", version="1.0.0", lifespan=lifespan)
for module in (auth, onboarding, topics, posts, publishing, social, notify, billing, routes):
    app.include_router(module.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}
