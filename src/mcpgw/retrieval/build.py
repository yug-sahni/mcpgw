"""Build the configured retriever from a list of tools."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from mcpgw.config import Config, ModelRef
from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import Retriever
from mcpgw.retrieval.bm25 import BM25Retriever
from mcpgw.retrieval.dense import DenseRetriever, EmbeddingCache, Encoder
from mcpgw.retrieval.hybrid import RRFRetriever
from mcpgw.retrieval.random_baseline import RandomRetriever

EncoderFactory = Callable[[ModelRef], Encoder]


def default_encoder_factory(ref: ModelRef) -> Encoder:
    from mcpgw.retrieval.dense import SentenceTransformerEncoder

    return SentenceTransformerEncoder(ref.model, ref.revision)


def build_retriever(
    cfg: Config,
    records: Sequence[ToolRecord],
    *,
    kind: str | None = None,
    embedding: ModelRef | None = None,
    encoder_factory: EncoderFactory = default_encoder_factory,
) -> Retriever:
    """``kind`` overrides ``retrieval.retriever``; ``embedding`` overrides the dense model."""
    r = cfg.retrieval
    kind = kind or r.retriever
    if kind == "random":
        return RandomRetriever(records)
    if kind == "bm25":
        return BM25Retriever(records, text_repr=r.text_repr)
    if kind in ("dense", "hybrid"):
        ref = embedding or r.embedding
        if ref is None:
            raise ValueError(f"retriever {kind!r} needs retrieval.embedding")
        dense = DenseRetriever(
            records,
            encoder_factory(ref),
            text_repr=r.text_repr,
            cache=EmbeddingCache(cfg.index_dir / "embeddings"),
        )
        if kind == "dense":
            return dense
        bm25 = BM25Retriever(records, text_repr=r.text_repr)
        return RRFRetriever(
            [bm25, dense], weights=r.rrf.weights, constant=r.rrf.constant, depth=r.depth
        )
    raise ValueError(f"retriever {kind!r} is not built yet")
