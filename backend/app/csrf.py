"""Owner: C. Refuse cross-site state-changing requests (defence in depth next to SameSite=Lax).

Browsers send `Origin` (and `Sec-Fetch-Site`) on cross-origin POST/PUT/DELETE, so a request from
another site is refused before it reaches a route. Requests without these headers (curl, tests)
carry no ambient browser cookie risk and pass. Behind Caddy the Host header is the client's.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE = {"GET", "HEAD", "OPTIONS"}


class OriginCheckMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE and scope["path"].startswith("/api/"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            if not _same_origin(headers):
                resp = JSONResponse({"error": {"code": "forbidden", "message": "Cross-site request refused"}}, 403)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _same_origin(headers: dict[str, str]) -> bool:
    if headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = headers.get("origin")
    if origin is None:
        return True
    if origin == "null":
        return False
    return urlsplit(origin).netloc.lower() == headers.get("host", "").lower()
