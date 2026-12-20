"""``ToolSelector`` over a retriever: the harness-mode entry point used by the evaluation."""

from __future__ import annotations

from collections.abc import Sequence

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, Retriever
from mcpgw.contracts.selector import SelectionResult, ToolDefinition


def tool_definition(record: ToolRecord) -> ToolDefinition:
    """The full schema an agent sees for one tool (open decision Q8)."""
    return ToolDefinition(
        name=record.qualified_name,
        description=record.description or record.title or "",
        input_schema=record.input_schema,
    )


class RetrieverSelector:
    def __init__(self, records: Sequence[ToolRecord], retriever: Retriever) -> None:
        self.by_name = {r.qualified_name: r for r in records}
        self.retriever = retriever

    def select(
        self, query: str, k: int = 8, servers: Sequence[str] | None = None
    ) -> SelectionResult:
        flt = RetrievalFilter(aliases=frozenset(servers)) if servers else None
        result = self.retriever.retrieve(query, k, flt)
        items = [i for i in result.items if i.qualified_name in self.by_name]
        return SelectionResult(
            tools=[tool_definition(self.by_name[i.qualified_name]) for i in items],
            scores=[i.score for i in items],
            degraded=result.degraded,
            timings_ms=result.timings_ms,
        )
