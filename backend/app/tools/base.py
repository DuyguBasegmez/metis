"""Owner: B. Tool interface (SCOPE-v2.md 4.7).

Tools are rule-free: invariants (I1, I3, I4, I5) are decorators in app/agent/invariants.py.
A tool reports a recoverable problem (e.g. anchor text not found) by raising `ToolError`;
the loop returns it to the model as an error result so it can retry. Tools never guess.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from pydantic import BaseModel, Field

from app.contracts.models import UICommand

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


class ToolResult(BaseModel):
    model_text: str = Field(description="What the model reads back as the tool_result")
    ui_commands: list[UICommand] = []
    evidence_ref: str | None = None
    label: str | None = Field(default=None, description="Short status line for the UI, in Turkish")


class ToolError(Exception):
    """A problem the model can fix by calling again differently."""


class Tool(Protocol):
    name: ClassVar[str]
    description: ClassVar[str]
    input_model: ClassVar[type[BaseModel]]
    status_label: ClassVar[str]  # user-facing, Turkish (SCOPE-v2.md 4.5), shown while the tool runs

    async def run(self, args: Any, ctx: TurnCtx) -> ToolResult: ...


def tool_schema(tool: Tool) -> dict:
    """Anthropic tool definition generated from the tool's Pydantic input model."""
    schema = tool.input_model.model_json_schema()
    schema.pop("title", None)
    return {"name": tool.name, "description": tool.description, "input_schema": schema}
