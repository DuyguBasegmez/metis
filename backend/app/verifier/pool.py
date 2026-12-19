"""Owner: C. Async pool of sandboxed verifier processes (SCOPE-v2.md 4.8, 6)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Literal

from app.contracts import Transition, VerifyResult

TIMEOUT_S = 3.0
POOL_SIZE = 2
MAX_LINES = 60
_BACKEND_ROOT = str(Path(__file__).resolve().parents[2])


class _Worker:
    def __init__(self, proc: asyncio.subprocess.Process):
        self.proc = proc

    @classmethod
    async def start(cls) -> "_Worker":
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONPATH": _BACKEND_ROOT,
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"}
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-s", "-m", "app.verifier.worker",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            cwd=_BACKEND_ROOT, env=env,
        )
        w = cls(proc)
        line = await asyncio.wait_for(proc.stdout.readline(), 30)  # wait for sympy import
        if not line or not json.loads(line).get("ready"):
            w.kill()
            raise RuntimeError("verifier worker failed to start")
        return w

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None

    def kill(self) -> None:
        if self.alive:
            self.proc.kill()

    async def run(self, lines: list[str], kind: str, deadline: float) -> tuple[list[dict], bool]:
        """Returns (transitions received, finished?)."""
        loop = asyncio.get_running_loop()
        self.proc.stdin.write((json.dumps({"lines": lines, "kind": kind}) + "\n").encode())
        await self.proc.stdin.drain()
        got: list[dict] = []
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return got, False
            try:
                raw = await asyncio.wait_for(self.proc.stdout.readline(), remaining)
            except asyncio.TimeoutError:
                return got, False
            if not raw:
                return got, False
            msg = json.loads(raw)
            if msg.get("end"):
                return got, True
            got.append(msg)


class VerifierPool:
    def __init__(self, size: int = POOL_SIZE):
        self.size = size
        self._idle: asyncio.Queue[_Worker] | None = None
        self._started = 0
        self._lock = asyncio.Lock()
        self._all: set[_Worker] = set()
        self._tasks: set[asyncio.Task] = set()
        self._closed = False

    async def _start_worker(self) -> _Worker:
        if self._closed:
            raise RuntimeError("verifier pool is closed")
        w = await _Worker.start()
        self._all.add(w)
        if self._closed:  # shut down while it was starting
            w.kill()
            raise RuntimeError("verifier pool is closed")
        return w

    async def _acquire(self) -> _Worker:
        async with self._lock:
            if self._idle is None:
                self._idle = asyncio.Queue()
            if self._idle.empty() and self._started < self.size:
                self._started += 1
                try:
                    return await self._start_worker()
                except BaseException:
                    self._started -= 1
                    raise
        return await self._idle.get()

    def _release(self, w: _Worker) -> None:
        if not w.alive:
            self._all.discard(w)
        if w.alive and not self._closed:
            self._idle.put_nowait(w)
        else:
            self._started -= 1

    async def _spawn_spare(self) -> None:
        async with self._lock:
            if self._idle is None or self._started >= self.size:
                return
            self._started += 1
        try:
            self._idle.put_nowait(await self._start_worker())
        except Exception:
            self._started -= 1

    async def warm_up(self) -> None:
        w = await self._acquire()
        self._release(w)

    async def verify(self, lines: list[str], kind: str, timeout: float = TIMEOUT_S) -> VerifyResult:
        lines = [str(x) for x in lines][:MAX_LINES]
        kind = kind if kind in ("expr", "equation") else "expr"
        w = await self._acquire()
        deadline = asyncio.get_running_loop().time() + timeout
        try:
            got, finished = await w.run(lines, kind, deadline)
        except Exception:
            got, finished = [], False
        if not finished:
            w.kill()  # stuck in simplify/solveset: kill it; a fresh one starts on next acquire
            try:
                await w.proc.wait()
            except Exception:
                pass
        self._release(w)
        if not finished:
            task = asyncio.create_task(self._spawn_spare())  # replace the killed worker in the background
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        by_i = {t["i"]: t for t in got}
        transitions = [
            Transition(**by_i[i]) if i in by_i else Transition(i=i, status="unparsed", method="symbolic")
            for i in range(2, len(lines) + 1)
        ]
        first = next((t.i for t in transitions if t.status == "not_equivalent"), None)
        return VerifyResult(transitions=transitions, first_error_line=first)

    async def close(self) -> None:
        self._closed = True
        for task in list(self._tasks):
            task.cancel()
        for w in list(self._all):
            w.kill()
            try:
                await asyncio.wait_for(w.proc.wait(), 2)
            except Exception:
                pass
        self._all.clear()


_pool = VerifierPool()


async def verify_steps(lines: list[str], kind: Literal["expr", "equation"]) -> VerifyResult:
    """Check each step of a handwritten derivation (SCOPE-v2.md 4.8). Never raises.

    Line numbers are 1-based. transitions[k].i = i means "line i compared with the line before it",
    so i runs 2..n. first_error_line is the 1-based line number of the first `not_equivalent` line, or None.
    Only `not_equivalent` may become a red mark (I1); `unparsed` means "could not verify" (orange).
    """
    try:
        return await _pool.verify(lines, kind)
    except Exception:
        n = len(lines[:MAX_LINES])
        return VerifyResult(
            transitions=[Transition(i=i, status="unparsed", method="symbolic") for i in range(2, n + 1)],
            first_error_line=None,
        )


async def warm_up() -> None:
    try:
        await _pool.warm_up()
    except Exception:
        pass


async def shutdown() -> None:
    await _pool.close()
