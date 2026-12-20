"""Per-query retrieval metrics against grouped gold labels."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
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
    # Share of gold groups with a look-alike decoy where a decoy is ranked above every real
    # member (or a decoy is returned and no real member is). None when no gold tool has a decoy.
    decoy_confusion: float | None = None


def decoy_map(records: Sequence[ToolRecord]) -> dict[str, list[str]]:
    """Real qualified name -> the synthetic tools that imitate it (``decoy-of:`` flags)."""
    from mcpgw.dataset.generate import DECOY_PREFIX

    out: dict[str, list[str]] = {}
    for r in records:
        for flag in r.flags:
            if flag.startswith(DECOY_PREFIX):
                out.setdefault(flag.removeprefix(DECOY_PREFIX), []).append(r.qualified_name)
    return out


def score_query(
    gold: Sequence[Sequence[str]],
    ranked: Sequence[str],
    token_of: Mapping[str, int],
    decoys: Mapping[str, Sequence[str]] | None = None,
) -> QueryScore:
    """``ranked`` is the retrieved tools in order (duplicates ignored)."""
    seen = list(dict.fromkeys(ranked))
    got = set(seen)
    position = {q: i for i, q in enumerate(seen)}
    hits = [any(q in got for q in group) for group in gold]
    gold_any = {q for group in gold for q in group}
    first = next((i for i, q in enumerate(seen, start=1) if q in gold_any), None)
    confusion: float | None = None
    if decoys:
        affected = confused = 0
        for group in gold:
            fakes = [d for q in group for d in decoys.get(q, [])]
            if not fakes:
                continue
            affected += 1
            best_real = min((position[q] for q in group if q in position), default=None)
            best_fake = min((position[d] for d in fakes if d in position), default=None)
            if best_fake is not None and (best_real is None or best_fake < best_real):
                confused += 1
        confusion = confused / affected if affected else None
    return QueryScore(
        recall=sum(hits) / len(hits),
        all_found=all(hits),
        any_found=any(hits),
        rr=1.0 / first if first else 0.0,
        returned=len(seen),
        tokens=sum(token_of[q] for q in seen),
        decoy_confusion=confusion,
    )
