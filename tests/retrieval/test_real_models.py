"""Runs the real embedding model. Slow: downloads about 2.3 GB the first time.

Run with: uv sync --extra dense && uv run pytest -m slow tests/retrieval/test_real_models.py
"""

from pathlib import Path

import pytest

from mcpgw.contracts.records import ToolRecord

pytestmark = pytest.mark.slow


def test_bge_m3_ranks_paraphrases(tmp_path: Path, records: list[ToolRecord]) -> None:
    pytest.importorskip("sentence_transformers")
    from mcpgw.config import BGE_M3_REVISION
    from mcpgw.retrieval import DenseRetriever, EmbeddingCache
    from mcpgw.retrieval.dense import SentenceTransformerEncoder

    encoder = SentenceTransformerEncoder("BAAI/bge-m3", BGE_M3_REVISION)
    dense = DenseRetriever(records, encoder, cache=EmbeddingCache(tmp_path))
    assert dense.matrix.shape == (len(records), 1024)
    top = dense.retrieve("grab this webpage as markdown", 3).items
    assert top[0].qualified_name == "web__fetch_page"
    top = dense.retrieve("who changed this code recently", 3).items
    assert "git__log" in [i.qualified_name for i in top]
