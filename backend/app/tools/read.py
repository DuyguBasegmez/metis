"""Owner: B. Read tools: the agent pulls document content on demand instead of getting all of it."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from pydantic import BaseModel, Field

from app.agent.prompts import wrap_document
from app.tools.base import ToolError, ToolResult
from app.tools.doc_source import DocumentSource

if TYPE_CHECKING:
    from app.agent.turns import TurnCtx


class GetPageTextInput(BaseModel):
    page: int = Field(ge=1, description="1-based page number")


class GetPageText:
    name: ClassVar[str] = "get_page_text"
    description: ClassVar[str] = (
        "Read the full text of one page of the student's document. Use it for pages that are not "
        "in view, or when you need the exact wording before explaining or highlighting something."
    )
    input_model: ClassVar[type[BaseModel]] = GetPageTextInput

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: GetPageTextInput, ctx: TurnCtx) -> ToolResult:
        page = await self.docs.page_text(ctx.doc_id, args.page)
        if page is None:
            count = await self.docs.page_count(ctx.doc_id)
            raise ToolError(f"Page {args.page} does not exist; the document has {count} pages.")
        return ToolResult(model_text=wrap_document(page.n, page.text), label=f"Read p.{page.n}")
