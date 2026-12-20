import json
from pathlib import Path

import pytest

from mcpgw.config import parse_config
from mcpgw.contracts.records import ToolRecord
from mcpgw.retrieval import BM25Retriever, build_retriever
from mcpgw.retrieval.expansion import generate_expansions, read_expansions


def fake(prompt: str) -> str:
    names = [
        line[2:].split(":")[0]
        for line in prompt.splitlines()
        if line.startswith("- ") and "__" in line.split(":")[0]
    ]
    requests = {"web__fetch_page": ["grab this webpage", "save an article for offline reading"]}
    return json.dumps([{"tool": n, "requests": requests.get(n, ["something"])} for n in names])


def test_expansion_closes_a_paraphrase_gap(tmp_path: Path, records: list[ToolRecord]) -> None:
    path = tmp_path / "expansions.jsonl"
    exp = generate_expansions(fake, records, path, batch=5)
    assert len(exp) == len(records)
    assert read_expansions(path, records) == exp
    query = "save an article to read offline"
    plain = BM25Retriever(records).retrieve(query, 1).items
    expanded = BM25Retriever(records, expansions=exp, name="bm25+exp").retrieve(query, 1).items
    assert not plain or plain[0].qualified_name != "web__fetch_page"
    assert expanded[0].qualified_name == "web__fetch_page"


def test_changed_tools_are_re_expanded(tmp_path: Path, records: list[ToolRecord]) -> None:
    path = tmp_path / "e.jsonl"
    generate_expansions(fake, records[:3], path)
    changed = records[0].model_copy(update={"content_hash": "0" * 64})
    assert records[0].qualified_name not in read_expansions(path, [changed])
    calls: list[str] = []

    def counting(prompt: str) -> str:
        calls.append(prompt)
        return fake(prompt)

    generate_expansions(counting, records[:3], path)
    assert calls == []  # nothing new to do


def test_builder_suffix(tmp_path: Path, records: list[ToolRecord]) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    with pytest.raises(ValueError, match="mcpgw dataset expand"):
        build_retriever(cfg, records, kind="bm25+exp")
    (tmp_path / "data" / "corpora").mkdir(parents=True)
    generate_expansions(fake, records, tmp_path / "data" / "corpora" / "expansions.jsonl")
    assert build_retriever(cfg, records, kind="bm25+exp").name == "bm25+exp"
