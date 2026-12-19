from fastapi import FastAPI, Request
from starlette.exceptions import HTTPException
from fastapi.responses import JSONResponse

from app.api import chat, health, stream

app = FastAPI(title="Metis")

for module in (health, stream, chat):
    app.include_router(module.router, prefix="/api")


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    # Error shape from SCOPE-v2.md 4.0
    code = {400: "bad_request", 404: "not_found", 413: "too_large", 422: "invalid", 429: "rate_limited"}.get(
        exc.status_code, "error"
    )
    return JSONResponse({"error": {"code": code, "message": str(exc.detail)}}, status_code=exc.status_code)
