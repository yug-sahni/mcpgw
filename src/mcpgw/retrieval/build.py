"""Build the configured retriever from a list of tools."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from mcpgw.config import Config, ModelRef
from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import Retriever
from mcpgw.retrieval.bm25 import BM25Retriever
from mcpgw.retrieval.dense import DenseRetriever, EmbeddingCache, Encoder
from mcpgw.retrieval.expansion import read_expansions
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
    expansions: Mapping[str, str] | None = None,
) -> Retriever:
    """``kind`` overrides ``retrieval.retriever``; ``embedding`` overrides the dense model.

    A ``+exp`` suffix (``bm25+exp``, ``dense+exp``, ``hybrid+exp``) indexes each tool with its
    description expansion (Q12), read from ``expansions`` or ``data/corpora/expansions.jsonl``.
    ``retrieval.with_expansion: true`` applies it to the configured retriever."""
    r = cfg.retrieval
    kind = kind or r.retriever
    expand = kind.endswith("+exp") or (r.with_expansion and kind == r.retriever)
    base = kind.removesuffix("+exp")
    exp: Mapping[str, str] | None = None
    if expand:
        exp = (
            expansions
            if expansions is not None
            else read_expansions(cfg.data_dir / "corpora" / "expansions.jsonl", records)
        )
        if not exp:
            raise ValueError("no description expansions found; run: mcpgw dataset expand")
    name = base + ("+exp" if expand else "")
    if base == "random":
        return RandomRetriever(records)
    if base == "bm25":
        return BM25Retriever(records, text_repr=r.text_repr, expansions=exp, name=name)
    if base in ("dense", "hybrid"):
        ref = embedding or r.embedding
        if ref is None:
            raise ValueError(f"retriever {kind!r} needs retrieval.embedding")
        dense = DenseRetriever(
            records,
            encoder_factory(ref),
            text_repr=r.text_repr,
            cache=EmbeddingCache(cfg.index_dir / "embeddings"),
            name=name if base == "dense" else "dense",
            expansions=exp,
        )
        if base == "dense":
            return dense
        bm25 = BM25Retriever(records, text_repr=r.text_repr, expansions=exp)
        return RRFRetriever(
            [bm25, dense],
            weights=r.rrf.weights,
            constant=r.rrf.constant,
            depth=r.depth,
            name=name,
        )
    raise ValueError(f"retriever {base!r} is not built yet")
