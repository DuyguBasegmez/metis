"""Owner: C. Sandboxed verifier process (SCOPE-v2.md 4.8).

Long-lived: reads one JSON request per stdin line {"lines": [...], "kind": "expr"|"equation"}
and answers with one JSON line per transition {"i", "status", "method"} and finally {"end": true}.
Streaming lets the parent keep the transitions that finished before a timeout.

Hardening: memory cap, no network (socket creation disabled), no file writes needed,
empty environment (set by the parent), and the parser itself only reaches whitelisted names (check.py).
"""

from __future__ import annotations

import json
import sys


def _harden() -> None:
    try:
        import resource

        mem = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
    except (ImportError, ValueError, OSError):
        pass  # macOS ignores RLIMIT_AS; the Docker image is Linux
    import socket

    def _no_network(*_a, **_k):
        raise OSError("network disabled in verifier")

    socket.socket = _no_network  # type: ignore[misc,assignment]
    socket.create_connection = _no_network  # type: ignore[assignment]


def verify(lines: list[str], kind: str, emit) -> None:
    from app.verifier.check import Unparsed, compare, parse_line

    parsed = []
    for line in lines:
        try:
            parsed.append(parse_line(line, kind))
        except Unparsed:
            parsed.append(None)
        except Exception:
            parsed.append(None)

    # Line numbers are 1-based: transition i compares line i with the line before it.
    for i in range(2, len(lines) + 1):
        cur = parsed[i - 1]
        j = i - 1
        while j >= 1 and parsed[j - 1] is None:
            j -= 1
        if cur is None or j < 1:
            emit({"i": i, "status": "unparsed", "method": "symbolic"})
            continue
        try:
            status, method = compare(parsed[j - 1], cur, kind)
        except Exception:
            status, method = "unparsed", "symbolic"
        if status == "not_equivalent" and j != i - 1:
            # We skipped an unreadable line, so the error might be in that line: never blame line i (I1).
            status = "unparsed"
        emit({"i": i, "status": status, "method": method})


def main() -> None:
    _harden()
    import sympy  # noqa: F401  # warm up imports before the first request

    from app.verifier import check  # noqa: F401

    def emit(obj):
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    emit({"ready": True})
    for raw in sys.stdin:
        try:
            req = json.loads(raw)
            lines = [str(x) for x in req["lines"]][:60]
            kind = req["kind"] if req.get("kind") in ("expr", "equation") else "expr"
            verify(lines, kind, emit)
        except Exception:
            pass
        emit({"end": True})


if __name__ == "__main__":
    main()
