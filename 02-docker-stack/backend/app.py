"""Media library API."""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, StringConstraints

STARTED_AT = datetime.now(timezone.utc)


def connection_settings():
    return {
        "host": os.environ["DB_HOST"],
        "dbname": os.environ["DB_NAME"],
        "user": os.environ["DB_USER"],
        "password": Path(os.environ["DB_PASSWORD_FILE"]).read_text().strip(),
        "connect_timeout": 2,
        "options": "-c statement_timeout=5000",
        "row_factory": dict_row,
    }


pool = ConnectionPool(
    kwargs=connection_settings,
    min_size=1,
    max_size=10,
    timeout=2,
    # Stop retrying in the background after a few seconds. The next request
    # then connects at once instead of waiting for a long retry delay.
    reconnect_timeout=5,
    # Replace connections that broke while the database was restarting.
    check=ConnectionPool.check_connection,
    open=False,
)


@asynccontextmanager
async def lifespan(_app):
    pool.open()  # Does not wait, so the API starts even when the database is down.
    yield
    pool.close()


app = FastAPI(title="Media library", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(OperationalError)
async def database_unavailable(_request, _error):
    return JSONResponse({"detail": "The database is not available"}, status_code=503)


class NewAsset(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    kind: Literal["video", "audio", "image"]


@app.get("/api/health/live")
async def live():
    """The API process is answering. Does not depend on the database."""
    return {"status": "ok"}


@app.get("/api/health/ready")
def ready():
    """The API can use the database."""
    with pool.connection() as db:
        row = db.execute("SELECT pg_postmaster_start_time() AS started").fetchone()
    return {"status": "ok", "api_started_at": STARTED_AT, "db_started_at": row["started"]}


@app.get("/api/assets")
def list_assets():
    with pool.connection() as db:
        total = db.execute("SELECT count(*) AS n FROM assets").fetchone()["n"]
        items = db.execute("SELECT id, title, kind, created_at FROM assets ORDER BY id DESC LIMIT 50").fetchall()
    return {"total": total, "items": items}


@app.post("/api/assets", status_code=201)
def add_asset(asset: NewAsset):
    with pool.connection() as db:
        return db.execute(
            "INSERT INTO assets (title, kind) VALUES (%s, %s) RETURNING id, title, kind, created_at",
            (asset.title, asset.kind),
        ).fetchone()


@app.delete("/api/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: int):
    with pool.connection() as db:
        if db.execute("DELETE FROM assets WHERE id = %s", (asset_id,)).rowcount == 0:
            raise HTTPException(404, "Asset not found")
