"""Shared helpers for retrievers."""

from __future__ import annotations

import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import Item, RetrievalFilter


def allowed_mask(records: Sequence[ToolRecord], flt: RetrievalFilter | None) -> list[bool]:
    """Which records a filter lets through. ``tool_ids`` are qualified names."""
    if flt is None:
        return [True] * len(records)
    out = []
    for r in records:
        ok = (flt.aliases is None or r.alias in flt.aliases) and (
            flt.tool_ids is None or r.qualified_name in flt.tool_ids
        )
        out.append(ok)
    return out


def top_k(scored: Sequence[tuple[ToolRecord, float]], k: int, source: str) -> list[Item]:
    """Highest score first; ties broken by qualified name so results are deterministic."""
    ordered = sorted(scored, key=lambda rs: (-rs[1], rs[0].qualified_name))[:k]
    return [
        Item(
            tool_id=r.qualified_name,
            qualified_name=r.qualified_name,
            score=float(s),
            rank=i,
            source=source,
        )
        for i, (r, s) in enumerate(ordered, start=1)
    ]


def check_k(k: int) -> None:
    if k < 1:
        raise ValueError("k must be at least 1")


@contextmanager
def timed(timings: dict[str, float], key: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[key] = round((time.perf_counter() - start) * 1000, 3)
