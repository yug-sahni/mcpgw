from pathlib import Path

import pytest

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, RetrievalResult, Retriever
from mcpgw.retrieval import (
    BM25Retriever,
    DenseRetriever,
    EmbeddingCache,
    RandomRetriever,
    RRFRetriever,
)

from .conftest import HashingEncoder


def names(result: RetrievalResult) -> list[str]:
    return [i.qualified_name for i in result.items]


def test_all_retrievers_satisfy_the_contract(
    records: list[ToolRecord], encoder: HashingEncoder
) -> None:
    bm25 = BM25Retriever(records)
    dense = DenseRetriever(records, encoder)
    for r in (bm25, dense, RandomRetriever(records), RRFRetriever([bm25, dense])):
        assert isinstance(r, Retriever)
        res = r.retrieve("read a file", 3)
        assert 0 < len(res.items) <= 3
        assert [i.rank for i in res.items] == list(range(1, len(res.items) + 1))
        assert all(i.tool_id == i.qualified_name for i in res.items)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("read the contents of a file", "fs__read_file"),
        ("show recent commits", "git__log"),
        ("what changed between two revisions", "git__diff"),
        ("search the web", "web__search"),
        ("list folders in a directory", "fs__list_directory"),
    ],
)
def test_bm25_ranks_the_obvious_tool_first(
    records: list[ToolRecord], query: str, expected: str
) -> None:
    assert names(BM25Retriever(records).retrieve(query, 3))[0] == expected


def test_bm25_returns_only_matching_tools(records: list[ToolRecord]) -> None:
    assert BM25Retriever(records).retrieve("zzz unknown words", 5).items == []


def test_bm25_scores_decrease(records: list[ToolRecord]) -> None:
    scores = [i.score for i in BM25Retriever(records).retrieve("file", 12).items]
    assert scores == sorted(scores, reverse=True)


def test_filter_by_alias_and_tool_ids(records: list[ToolRecord]) -> None:
    bm25 = BM25Retriever(records)
    res = bm25.retrieve("search", 10, RetrievalFilter(aliases=frozenset({"web"})))
    assert names(res) == ["web__search"]
    res = bm25.retrieve("file", 10, RetrievalFilter(tool_ids=frozenset({"git__show_file"})))
    assert names(res) == ["git__show_file"]


def test_k_must_be_positive(records: list[ToolRecord]) -> None:
    with pytest.raises(ValueError):
        BM25Retriever(records).retrieve("file", 0)


def test_random_is_deterministic_per_seed(records: list[ToolRecord]) -> None:
    a = names(RandomRetriever(records, seed=1).retrieve("q", 12))
    assert a == names(RandomRetriever(records, seed=1).retrieve("q", 12))
    assert sorted(a) == sorted(r.qualified_name for r in records)
    assert a != names(RandomRetriever(records, seed=2).retrieve("q", 12))


def test_dense_matches_a_paraphrase_bm25_misses(
    records: list[ToolRecord], encoder: HashingEncoder
) -> None:
    query = "grab this webpage"  # the tool says "download a web page"
    assert "web__fetch_page" not in names(BM25Retriever(records).retrieve(query, 1))
    assert names(DenseRetriever(records, encoder).retrieve(query, 1)) == ["web__fetch_page"]


def test_embedding_cache_reuses_vectors(
    tmp_path: Path, records: list[ToolRecord], encoder: HashingEncoder
) -> None:
    cache = EmbeddingCache(tmp_path)
    first = DenseRetriever(records, encoder, cache=cache)
    assert first.newly_embedded == len(records)
    again = DenseRetriever(records, HashingEncoder(), cache=cache)
    assert again.newly_embedded == 0
    assert (again.matrix == first.matrix).all()
    other = DenseRetriever(records, HashingEncoder(model_id="test/hashing@v2"), cache=cache)
    assert other.newly_embedded == len(records)  # a new revision never reuses old vectors


def test_rrf_scores_and_order(records: list[ToolRecord], encoder: HashingEncoder) -> None:
    bm25 = BM25Retriever(records)
    dense = DenseRetriever(records, encoder)
    rrf = RRFRetriever([bm25, dense], constant=60)
    res = rrf.retrieve("read a file", 5)
    assert all(i.source == "rrf" for i in res.items)
    top = res.items[0]
    b = {i.qualified_name: i.rank for i in bm25.retrieve("read a file", 100).items}
    d = {i.qualified_name: i.rank for i in dense.retrieve("read a file", 100).items}
    expected = sum(
        1 / (60 + ranks[top.qualified_name]) for ranks in (b, d) if top.qualified_name in ranks
    )
    assert top.score == pytest.approx(expected)


class Broken:
    name = "broken"

    def retrieve(
        self, query: str, k: int, filter: RetrievalFilter | None = None
    ) -> RetrievalResult:
        raise RuntimeError("model unavailable")


def test_rrf_degrades_when_one_retriever_fails(records: list[ToolRecord]) -> None:
    res = RRFRetriever([BM25Retriever(records), Broken()]).retrieve("read a file", 3)
    assert res.degraded
    assert names(res)[0] == "fs__read_file"


def test_rrf_raises_when_every_retriever_fails() -> None:
    with pytest.raises(RuntimeError):
        RRFRetriever([Broken()]).retrieve("anything", 3)


def test_rrf_needs_matching_weights(records: list[ToolRecord]) -> None:
    with pytest.raises(ValueError):
        RRFRetriever([BM25Retriever(records)], weights=[1.0, 1.0])
