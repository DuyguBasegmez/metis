"""Owner: C. Per-IP rate limit for the expensive endpoints (SCOPE-v2.md 8).

In-memory sliding window; fine because uvicorn runs with --workers 1 (SCOPE-v2.md 4.0).
Behind Caddy the client IP is the LAST X-Forwarded-For entry: Caddy replaces untrusted incoming
X-Forwarded-For headers, so a client cannot spoof it.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

# (method, path prefix) -> (max requests, window seconds)
LIMITS: list[tuple[str, str, int, float]] = [
    ("POST", "/api/chat", 20, 60.0),
    ("POST", "/api/events", 120, 60.0),
    ("POST", "/api/documents", 10, 600.0),
    ("POST", "/api/quizzes", 60, 60.0),
    ("POST", "/api/auth/login", 10, 60.0),
    ("POST", "/api/auth/signup", 5, 600.0),
]


def client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def _rule(self, method: str, path: str):
        for m, prefix, limit, window in LIMITS:
            # exact prefix match: /api/documents but not /api/documents/{id}/scene
            if method == m and (path == prefix or (prefix == "/api/quizzes" and path.startswith(prefix + "/"))):
                return prefix, limit, window
        return None

    async def dispatch(self, request: Request, call_next):
        rule = self._rule(request.method, request.url.path)
        if rule is None:
            return await call_next(request)
        prefix, limit, window = rule
        now = time.monotonic()
        q = self.hits[(client_ip(request), prefix)]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            retry = int(q[0] + window - now) + 1
            return JSONResponse(
                {"error": {"code": "rate_limited", "message": f"Too many requests, retry in {retry} s"}},
                status_code=429, headers={"Retry-After": str(retry)},
            )
        q.append(now)
        if len(self.hits) > 10_000:  # drop idle keys so memory stays bounded
            for key in [k for k, v in self.hits.items() if not v or v[-1] <= now - 600]:
                del self.hits[key]
        return await call_next(request)
