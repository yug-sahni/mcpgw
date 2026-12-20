"""Nested candidate sets: how retrieval holds up as the number of available tools grows.

For each query and seed, the candidate set of size n holds every tool in the query's gold groups,
their look-alike decoys when the corpus has them, and the first n - |those| tools of a seeded
order of the rest. Sets are nested (the set of size
50 is inside the set of size 100), so a drop in quality is caused by the added tools alone.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence

from mcpgw.contracts.dataset import QueryRecord


def seeded_order(names: Sequence[str], seed: int) -> list[str]:
    return sorted(names, key=lambda q: hashlib.sha256(f"{seed}\0{q}".encode()).hexdigest())


def candidate_set(
    query: QueryRecord,
    all_names: Sequence[str],
    size: int | None,
    seed: int,
    decoys: Mapping[str, Sequence[str]] | None = None,
) -> frozenset[str]:
    """``size=None`` means every tool."""
    if size is None or size >= len(all_names):
        return frozenset(all_names)
    gold = {q for group in query.gold for q in group}
    gold |= {d for q in list(gold) for d in (decoys or {}).get(q, [])}
    rest = [q for q in seeded_order(all_names, seed) if q not in gold]
    fill = max(0, size - len(gold))
    return frozenset(gold | set(rest[:fill]))
