import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app import verifier
from app.api import chat, decisions, documents, eval as eval_api, events, health, stream
from app.db import Base, engine
from app.ingest import tables as _ingest_tables  # noqa: F401  # register tables on Base
from app.learner import tables as _learner_tables  # noqa: F401
from app.agent import checks as _check_tables  # noqa: F401
from app.agent import pg_stores as _b_tables  # noqa: F401  # messages, decision_log
from app.ratelimit import RateLimitMiddleware

# Our own loggers (app.*) at INFO; uvicorn only configures its own. Never log uploaded content.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # No migrations for the hackathon: create missing tables on startup.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await verifier.warm_up()
    yield
    await verifier.shutdown()


app = FastAPI(title="Metis", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)

for module in (health, stream, documents, eval_api, chat, events, decisions):
    app.include_router(module.router, prefix="/api")


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    # Error shape from SCOPE-v2.md 4.0
    code = {400: "bad_request", 404: "not_found", 413: "too_large", 422: "invalid", 429: "rate_limited"}.get(
        exc.status_code, "error"
    )
    return JSONResponse({"error": {"code": code, "message": str(exc.detail)}}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", []))
    return JSONResponse(
        {"error": {"code": "invalid", "message": f"{where}: {first.get('msg', 'invalid request')}"}}, status_code=422
    )
