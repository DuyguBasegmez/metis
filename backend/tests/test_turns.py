import asyncio
import json

import pytest

from app.agent.hub import StreamHub
from app.agent.mock_tutor import MockTutor
from app.agent.turns import TurnCtx, TurnManager
from app.api.stream import stream_messages
from app.contracts.models import STREAM_EVENTS, Rect


def drain(queue: asyncio.Queue) -> list[tuple[str, dict]]:
    out = []
    while not queue.empty():
        name, data = queue.get_nowait()
        out.append((name, json.loads(data)))
    return out


class SlowTutor:
    def __init__(self) -> None:
        self.release = asyncio.Event()

    async def run(self, ctx: TurnCtx) -> None:
        ctx.text(f"working:{ctx.cause}")
        await self.release.wait()


class BoomTutor:
    async def run(self, ctx: TurnCtx) -> None:
        raise RuntimeError("boom")


async def test_mock_turn_emits_contract_sequence():
    hub = StreamHub()
    turns = TurnManager(hub, MockTutor(delay=0))
    async with hub.subscribe("d1") as q:
        turn_id = turns.start("d1", "chat")
        await turns.drain()
        events = drain(q)

    names = [n for n, _ in events]
    assert names[0] == "turn_start" and names[-1] == "done"
    assert {"tool_status", "ui", "text_delta"} <= set(names)
    for name, data in events:
        STREAM_EVENTS[name].model_validate(data)  # every payload matches the contract
        assert data["turn_id"] == turn_id


async def test_events_go_to_every_stream_of_the_doc_only():
    hub = StreamHub()
    turns = TurnManager(hub, MockTutor(delay=0))
    async with hub.subscribe("d1") as a, hub.subscribe("d1") as b, hub.subscribe("other") as c:
        turns.start("d1", "chat")
        await turns.drain()
        assert drain(a) == drain(b) != []
        assert drain(c) == []
    assert hub.subscriber_count("d1") == 0


async def test_publish_without_stream_is_dropped_but_turn_runs():
    hub = StreamHub()
    turns = TurnManager(hub, MockTutor(delay=0))
    turns.start("d1", "chat")
    await turns.drain()  # no exception, nothing to receive


async def test_chat_queues_behind_running_turn():
    hub = StreamHub()
    tutor = SlowTutor()
    turns = TurnManager(hub, tutor)
    async with hub.subscribe("d1") as q:
        t1 = turns.start("d1", "chat")
        await asyncio.sleep(0)
        t2 = turns.start("d1", "chat")
        await asyncio.sleep(0.01)
        # second turn has not started while the first holds the lock
        assert [d["turn_id"] for n, d in drain(q) if n == "turn_start"] == [t1]
        tutor.release.set()
        await turns.drain()
        order = [(n, d["turn_id"]) for n, d in drain(q) if n in ("turn_start", "done")]
    assert order == [("done", t1), ("turn_start", t2), ("done", t2)]


async def test_proactive_dropped_when_busy():
    hub = StreamHub()
    tutor = SlowTutor()
    turns = TurnManager(hub, tutor)
    async with hub.subscribe("d1") as q:
        turns.start("d1", "chat")
        await asyncio.sleep(0)
        assert turns.try_start_proactive("d1", trigger="page_dwell") is None
        events = drain(q)
        tutor.release.set()
        await turns.drain()
    decision = [d for n, d in events if n == "decision"]
    assert decision and decision[0]["entry"]["chosen"] == "dropped_busy"
    assert decision[0]["entry"]["trigger"] == "page_dwell"


async def test_proactive_runs_when_idle():
    hub = StreamHub()
    turns = TurnManager(hub, MockTutor(delay=0))
    async with hub.subscribe("d1") as q:
        assert turns.try_start_proactive("d1", goal="explain_current_passage") is not None
        await turns.drain()
        start = drain(q)[0]
    assert start == ("turn_start", start[1]) and start[1]["cause"] == "proactive"
    assert start[1]["goal"] == "explain_current_passage"


async def test_tutor_error_sends_error_and_releases_lock():
    hub = StreamHub()
    turns = TurnManager(hub, BoomTutor())
    async with hub.subscribe("d1") as q:
        turns.start("d1", "chat")
        await turns.drain()
        names = [n for n, _ in drain(q)]
    assert names == ["turn_start", "error"]
    assert not turns.is_busy("d1")


async def test_publish_rejects_non_stream_models():
    with pytest.raises(TypeError):
        StreamHub().publish("d1", Rect(x=0, y=0, width=1, height=1))


async def test_stream_sends_initial_and_idle_pings():
    hub = StreamHub()
    gen = stream_messages(hub, "d1", ping_seconds=0.01)
    assert (await anext(gen))["event"] == "ping"
    assert (await anext(gen))["event"] == "ping"  # idle timeout ping
    await gen.aclose()
    assert hub.subscriber_count("d1") == 0
