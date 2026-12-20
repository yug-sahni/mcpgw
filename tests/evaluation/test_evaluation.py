from pathlib import Path

import pytest

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.records import ToolRecord, read_snapshot
from mcpgw.evaluation import run_retrieval, score_query
from mcpgw.evaluation.candidates import candidate_set
from mcpgw.evaluation.report import markdown_report
from mcpgw.evaluation.stats import bootstrap_ci, percentile
from mcpgw.retrieval import BM25Retriever, RandomRetriever

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "data" / "sample_tools.jsonl"


@pytest.fixture(scope="module")
def records() -> list[ToolRecord]:
    return read_snapshot(FIXTURE)


def queries() -> list[QueryRecord]:
    return [
        QueryRecord(id="a", query="read a file", vagueness="action", gold=[["fs__read_file"]]),
        QueryRecord(
            id="b",
            query="look at the history and then fetch the docs page",
            vagueness="goal",
            gold=[["git__log"], ["web__fetch_page"]],
            steps=["show recent commits", "download a web page"],
        ),
    ]


def test_score_query() -> None:
    tokens = {"a__x": 10, "a__y": 20, "b__z": 5}
    s = score_query([["a__y"], ["b__z", "b__w"]], ["a__x", "a__y", "a__y"], tokens)
    assert (s.recall, s.all_found, s.any_found, s.rr) == (0.5, False, True, 0.5)
    assert (s.returned, s.tokens) == (2, 30)
    assert score_query([["a__x"]], [], tokens).rr == 0.0


def test_candidate_sets_are_nested_and_keep_gold() -> None:
    names = [f"s__t{i}" for i in range(100)]
    q = QueryRecord(id="q", query="x", vagueness="goal", gold=[["s__t7"], ["s__t70", "s__t71"]])
    small = candidate_set(q, names, 10, seed=1)
    big = candidate_set(q, names, 40, seed=1)
    assert len(small) == 10 and len(big) == 40 and small <= big
    assert {"s__t7", "s__t70", "s__t71"} <= small
    assert candidate_set(q, names, None, 1) == frozenset(names)
    assert candidate_set(q, names, 10, seed=2) != small


def test_stats() -> None:
    lo, hi = bootstrap_ci([0.0, 1.0] * 50, resamples=200, seed=1)
    assert 0.3 < lo < 0.5 < hi < 0.7
    assert percentile([1, 2, 3, 4, 100], 95) == 100


def test_run_per_step_beats_whole_request(records: list[ToolRecord]) -> None:
    run = run_retrieval(
        records,
        queries(),
        {"bm25": lambda: BM25Retriever(records), "random": lambda: RandomRetriever(records)},
        ks=(1, 3),
        sizes=(6, None),
        seeds=(1, 2),
        resamples=50,
    )
    assert len(run.rows) == 2 * 2 * 2 * 2 * 2  # retrievers x modes x sizes x seeds x ks
    row = {(r.retriever, r.mode, r.k, r.size, r.seed): r for r in run.rows}
    step = row[("bm25", "step", 1, 12, 1)]
    whole = row[("bm25", "whole", 1, 12, 1)]
    assert step.recall == 1.0 and step.all_found == 1.0
    assert whole.recall < step.recall
    assert 0 < step.token_reduction < 1
    report = markdown_report(run.rows, "test run")
    assert "## All 12 tools" in report and "## Recall as tools increase" in report


def test_write_csv(tmp_path: Path, records: list[ToolRecord]) -> None:
    run = run_retrieval(
        records, queries(), {"bm25": lambda: BM25Retriever(records)}, ks=(3,), resamples=10
    )
    out = tmp_path / "r.csv"
    run.write_csv(out)
    assert out.read_text().splitlines()[0].startswith("retriever,mode,k,size,seed")


def test_decoy_confusion() -> None:
    tokens = {q: 1 for q in ("a__x", "a__y", "synth-a__x2", "b__z")}
    decoys = {"a__x": ["synth-a__x2"]}
    gold = [["a__x"], ["b__z"]]
    fooled = score_query(gold, ["synth-a__x2", "a__x", "b__z"], tokens, decoys)
    assert fooled.decoy_confusion == 1.0  # only the group with a decoy counts
    fine = score_query(gold, ["a__x", "synth-a__x2"], tokens, decoys)
    assert fine.decoy_confusion == 0.0
    missed = score_query(gold, ["synth-a__x2"], tokens, decoys)
    assert missed.decoy_confusion == 1.0
    assert score_query(gold, ["a__x"], tokens).decoy_confusion is None


def test_candidate_sets_keep_decoys_of_gold() -> None:
    names = [f"s__t{i}" for i in range(50)] + ["synth-s__fake"]
    q = QueryRecord(id="q", query="x", vagueness="goal", gold=[["s__t7"]])
    cand = candidate_set(q, names, 5, seed=1, decoys={"s__t7": ["synth-s__fake"]})
    assert {"s__t7", "synth-s__fake"} <= cand and len(cand) == 5


def test_paired_test() -> None:
    from mcpgw.evaluation.stats import paired_test

    better = [1.0] * 30 + [0.5] * 10
    worse = [0.0] * 30 + [0.5] * 10
    diff, lo, _, p = paired_test(better, worse, resamples=2000)
    assert diff == pytest.approx(0.75) and lo > 0 and p < 0.01
    same = paired_test([0.3, 0.7], [0.3, 0.7])
    assert same[0] == 0 and same[3] == 1.0
    with pytest.raises(ValueError):
        paired_test([1.0], [])


def test_report_breakdowns_and_comparisons(records: list[ToolRecord]) -> None:
    qs = [
        *queries(),
        QueryRecord(id="c", query="use web__search", vagueness="named", gold=[["web__search"]]),
    ]
    run = run_retrieval(
        records,
        qs,
        {"bm25": lambda: BM25Retriever(records), "random": lambda: RandomRetriever(records)},
        ks=(3, 8),
        resamples=20,
    )
    report = markdown_report(run.rows, "t", per_query=run.per_query)
    assert "### Query vagueness" in report and "named (n=1)" in report
    assert "### Tools the request needs" in report
    assert "| bm25 vs random | per step |" in report
    assert "| per step vs whole (bm25) | both |" in report
    assert {"vagueness", "tools_needed", "source"} <= set(run.per_query[0])


def test_charts(tmp_path: Path, records: list[ToolRecord]) -> None:
    pytest.importorskip("matplotlib")
    from mcpgw.evaluation.charts import write_charts

    run = run_retrieval(
        records,
        queries(),
        {"bm25": lambda: BM25Retriever(records), "random": lambda: RandomRetriever(records)},
        ks=(1, 3),
        sizes=(6, None),
        resamples=10,
    )
    paths = write_charts(run.rows, tmp_path, "t")
    assert [p.name for p in paths] == ["t-scale.png", "t-tradeoff.png"]
    assert all(p.stat().st_size > 10_000 for p in paths)
