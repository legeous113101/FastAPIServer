from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app import models  # noqa: F401 — register models before creating tables
from app.database import Base, engine
from app.routes import router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Document API", version="0.1.0", lifespan=lifespan)
app.include_router(router, prefix="/api/v1")


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
