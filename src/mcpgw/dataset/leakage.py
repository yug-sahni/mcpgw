"""Query-to-tool lexical coverage (open decision Q16).

Coverage is the share of a query's content words that also appear in its gold tools' text. A
query that repeats the tool's own words is too easy for keyword search, so action and goal
queries above ``dataset.leakage_threshold`` are rejected. Named queries are exempt: naming the
tool is the point of that level. Pilot the measure on 30 queries before fixing the threshold.
"""

from __future__ import annotations

from collections.abc import Mapping

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.records import ToolRecord
from mcpgw.retrieval.text import render_tool, tokenize


def lexical_coverage(query: QueryRecord, tools: Mapping[str, ToolRecord]) -> float:
    words = set(tokenize(query.query))
    if not words:
        return 0.0
    tool_words: set[str] = set()
    for group in query.gold:
        for q in group:
            if q in tools:
                tool_words.update(tokenize(render_tool(tools[q], "name_desc_params")))
    return len(words & tool_words) / len(words)


def leaks(query: QueryRecord, tools: Mapping[str, ToolRecord], threshold: float | None) -> bool:
    if threshold is None or query.vagueness == "named":
        return False
    return lexical_coverage(query, tools) > threshold
