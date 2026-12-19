import asyncio
import copy

from anthropic.types import Message, TextBlock, ToolUseBlock, Usage


def text(t: str) -> TextBlock:
    return TextBlock(type="text", text=t)


def tool_use(name: str, input: dict, id: str) -> ToolUseBlock:
    return ToolUseBlock(type="tool_use", id=id, name=name, input=input)


def message(*blocks, stop: str | None = None) -> Message:
    if stop is None:
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return Message(
        id="msg", type="message", role="assistant", model="fake", content=list(blocks),
        stop_reason=stop, stop_sequence=None, usage=Usage(input_tokens=100, output_tokens=10),
    )


class ScriptedLLM:
    """Returns the scripted messages in order and records every request."""

    model = "fake"

    def __init__(self, *responses, delay: float = 0.0) -> None:
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.delay = delay

    async def stream(self, *, system, tools, messages, on_text, tool_choice=None):
        self.requests.append({"messages": copy.deepcopy(messages), "tool_choice": tool_choice, "tools": tools})
        if self.delay:
            await asyncio.sleep(self.delay)
        msg = self.responses.pop(0)
        for block in msg.content:
            if block.type == "text":
                on_text(block.text)
        return msg
