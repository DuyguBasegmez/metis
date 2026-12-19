import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy import text
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import verifier
from app.api import auth, chat, decisions, devtools, documents, eval as eval_api, events, health, learner, quizzes, stream
from app.db import Base, engine
from app.ingest import tables as _ingest_tables  # noqa: F401  # register tables on Base
from app.learner import tables as _learner_tables  # noqa: F401
from app.agent import checks as _check_tables  # noqa: F401
from app.agent import pg_stores as _b_tables  # noqa: F401  # messages, decision_log
from app.agent import quizzes as _quiz_tables  # noqa: F401  # quizzes, quiz_attempts
from app.agent import reflection as _notes_table  # noqa: F401  # teaching_notes
from app.csrf import OriginCheckMiddleware
from app.ratelimit import RateLimitMiddleware

# Our own loggers (app.*) at INFO; uvicorn only configures its own. Never log uploaded content.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # No migrations for the hackathon: create missing tables on startup.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # create_all does not add columns to tables that already exist (documents predates accounts).
        await conn.execute(text(
            "ALTER TABLE documents ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES users(id) ON DELETE CASCADE"
        ))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_documents_owner_id ON documents (owner_id)"))
        await conn.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS guard jsonb"))
    await verifier.warm_up()
    yield
    await verifier.shutdown()


app = FastAPI(title="Metis", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(OriginCheckMiddleware)  # added last = runs first

for module in (health, auth, stream, documents, eval_api, chat, events, decisions, quizzes, learner, devtools):
    app.include_router(module.router, prefix="/api")


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    # Error shape from SCOPE-v2.md 4.0
    code = {
        400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "conflict",
        413: "too_large", 422: "invalid", 429: "rate_limited",
    }.get(exc.status_code, "error")
    return JSONResponse(
        {"error": {"code": code, "message": str(exc.detail)}},
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),  # e.g. Retry-After on 429
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", []))
    return JSONResponse(
        {"error": {"code": "invalid", "message": f"{where}: {first.get('msg', 'invalid request')}"}}, status_code=422
    )
