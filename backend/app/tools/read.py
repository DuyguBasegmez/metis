"""Owner: B. Read tools: the agent pulls document content on demand instead of getting all of it."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from pydantic import BaseModel, Field

from app.agent.prompts import escape_document, wrap_document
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
    status_label: ClassVar[str] = "Sayfa okunuyor"

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: GetPageTextInput, ctx: TurnCtx) -> ToolResult:
        page = await self.docs.page_text(ctx.doc_id, args.page)
        if page is None:
            count = await self.docs.page_count(ctx.doc_id)
            raise ToolError(f"Page {args.page} does not exist; the document has {count} pages.")
        return ToolResult(model_text=wrap_document(page.n, page.text), label=f"s.{page.n} okundu")


class SearchDocumentInput(BaseModel):
    query: str = Field(min_length=2, description="Words or a phrase to look for, in the document's language")


class SearchDocument:
    name: ClassVar[str] = "search_document"
    description: ClassVar[str] = (
        "Find where a term or phrase appears in the whole document. Returns page numbers with short "
        "snippets. Use it before saying something is not in the document, and to find the page to show. "
        "Words match by prefix, so search word stems in the document's language (e.g. 'kural' finds "
        "'kuralı', 'kuralını'); if nothing is found, try a shorter stem or a synonym."
    )
    input_model: ClassVar[type[BaseModel]] = SearchDocumentInput
    status_label: ClassVar[str] = "Dokümanda aranıyor"
    MAX_HITS = 8

    def __init__(self, docs: DocumentSource) -> None:
        self.docs = docs

    async def run(self, args: SearchDocumentInput, ctx: TurnCtx) -> ToolResult:
        terms = [t for t in args.query.casefold().split() if t]
        hits: list[str] = []
        for n in await self.docs.search_pages(ctx.doc_id, args.query):
            page = await self.docs.page_text(ctx.doc_id, n)
            lines = [ln.strip() for ln in (page.text.splitlines() if page else []) if ln.strip()]
            best = [ln for ln in lines if all(t in ln.casefold() for t in terms)]
            # the page matched as a whole: fall back to lines with any of the terms
            best = best or [ln for ln in lines if any(t in ln.casefold() for t in terms)][:2]
            hits += [f"p.{n}: {ln[:160]}" for ln in best]
        if not hits:
            return ToolResult(model_text=f"No match for {args.query!r} in the document.", label=f"'{args.query}' bulunamadı")
        shown = hits[: self.MAX_HITS]
        more = f"\n({len(hits) - len(shown)} more matches not shown)" if len(hits) > len(shown) else ""
        # Snippets are document text: wrap them like any other page content (I6).
        body = "\n".join(shown)
        first = shown[0].split(":")[0].removeprefix("p.")
        return ToolResult(
            model_text=f"<document search=\"{_esc_attr(args.query)}\">\n{escape_document(body)}\n</document>{more}",
            label=f"'{args.query}' s.{first}'de bulundu",
        )


def _esc_attr(s: str) -> str:
    return s.replace('"', "'").replace("<", "")
