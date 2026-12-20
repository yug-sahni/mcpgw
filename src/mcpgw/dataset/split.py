"""Deterministic dev/test split, stratified by how many tools a query needs (open decision Q10)."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence

from mcpgw.contracts.dataset import QueryRecord


def _bucket(record: QueryRecord) -> str:
    n = len(record.gold)
    size = "1" if n == 1 else "2-3" if n <= 3 else "4+"
    return f"{record.vagueness}|{size}"


def assign_splits(
    records: Sequence[QueryRecord], dev_ratio: float = 0.6, seed: str = "mcpgw"
) -> list[QueryRecord]:
    """Within each stratum (vagueness x number of gold groups), order queries by a seeded hash
    of their id and put the first ``round(dev_ratio * n)`` in dev. Same input, same split."""
    strata: dict[str, list[QueryRecord]] = defaultdict(list)
    for r in records:
        strata[_bucket(r)].append(r)
    split_of: dict[str, str] = {}
    for members in strata.values():
        ordered = sorted(
            members, key=lambda r: hashlib.sha256(f"{seed}:{r.id}".encode()).hexdigest()
        )
        n_dev = round(dev_ratio * len(ordered))
        for i, r in enumerate(ordered):
            split_of[r.id] = "dev" if i < n_dev else "test"
    return [r.model_copy(update={"split": split_of[r.id]}) for r in records]
