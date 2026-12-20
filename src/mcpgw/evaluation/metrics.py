"""Per-query retrieval metrics against grouped gold labels."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass

from mcpgw.contracts.records import ToolRecord


def tool_tokens(record: ToolRecord) -> int:
    """Estimated tokens for one tool definition as an agent receives it (name, description,
    input schema): about 4 characters per token. Only used to compare setups with each other;
    reported LLM usage comes from the provider (open decision Q17)."""
    text = json.dumps(
        {
            "name": record.qualified_name,
            "description": record.description or "",
            "inputSchema": record.input_schema,
        },
        separators=(",", ":"),
    )
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class QueryScore:
    recall: float  # fraction of gold groups with a retrieved member
    all_found: bool  # every gold group satisfied
    any_found: bool  # at least one gold group satisfied
    rr: float  # reciprocal rank of the first retrieved tool in any gold group (0 if none)
    returned: int  # distinct tools returned
    tokens: int  # estimated tokens of the returned tool definitions


def score_query(
    gold: Sequence[Sequence[str]],
    ranked: Sequence[str],
    token_of: dict[str, int],
) -> QueryScore:
    """``ranked`` is the retrieved tools in order (duplicates ignored)."""
    seen = list(dict.fromkeys(ranked))
    got = set(seen)
    hits = [any(q in got for q in group) for group in gold]
    gold_any = {q for group in gold for q in group}
    first = next((i for i, q in enumerate(seen, start=1) if q in gold_any), None)
    return QueryScore(
        recall=sum(hits) / len(hits),
        all_found=all(hits),
        any_found=any(hits),
        rr=1.0 / first if first else 0.0,
        returned=len(seen),
        tokens=sum(token_of[q] for q in seen),
    )
