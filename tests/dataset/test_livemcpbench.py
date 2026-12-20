import json
from pathlib import Path

import pytest

from mcpgw.contracts.dataset import QueryRecord, read_dataset
from mcpgw.contracts.errors import ContractError
from mcpgw.contracts.records import read_snapshot
from mcpgw.dataset import assign_splits, build_livemcpbench
from mcpgw.dataset.livemcpbench import numbered_lines, server_alias


def tool(name: str, desc: str = "") -> dict[str, object]:
    return {"name": name, "description": desc, "inputSchema": {"type": "object"}}


def make_source(root: Path) -> Path:
    (root / "tools" / "LiveMCPTool").mkdir(parents=True)
    (root / "annotated_data").mkdir(parents=True)
    servers = [
        {"tools": {"Word_Server": {"tools": [tool("create_document"), tool("add_paragraph")]}}},
        {"tools": {"fetch": {"tools": [tool("fetch", "Fetch a URL")]}}},
        {"tools": {"other-fetch": {"tools": [tool("fetch", "Also fetches")]}}},
    ]
    tasks = [
        {
            "task_id": "t1",
            "Question": "Write a report from this page",
            "category": "Office",
            "Annotator Metadata": {
                "Steps": "1. Fetch the page\n2. Create a document\n3. Write the text",
                "Tools": "1. fetch\n2. create_document\n3. add_paragraph",
            },
        },
        {
            "task_id": "t2",
            "Question": "Use a tool that does not exist",
            "Annotator Metadata": {"Steps": "1. Do it", "Tools": "1. nope"},
        },
    ]
    (root / "tools" / "LiveMCPTool" / "tools.json").write_text(json.dumps(servers))
    (root / "annotated_data" / "all_annotations.json").write_text(json.dumps(tasks))
    return root


def test_build(tmp_path: Path) -> None:
    report = build_livemcpbench(make_source(tmp_path / "src"), tmp_path / "out")
    assert (report.tools, report.servers, report.queries) == (4, 3, 1)
    assert report.dropped == [{"id": "t2", "missing_tools": ["nope"]}]
    records = read_snapshot(tmp_path / "out" / "livemcpbench-tools.jsonl")
    assert {r.alias for r in records} == {"word-server", "fetch", "other-fetch"}
    (q,) = read_dataset(tmp_path / "out" / "livemcpbench-queries.jsonl")
    assert q.gold == [
        ["fetch__fetch", "other-fetch__fetch"],  # same name on two servers: interchangeable
        ["word-server__create_document"],
        ["word-server__add_paragraph"],
    ]
    assert q.steps == ["Fetch the page", "Create a document", "Write the text"]
    assert "multi-tool" in q.tags and "category:Office" in q.tags
    manifest = json.loads((tmp_path / "out" / "livemcpbench-manifest.json").read_text())
    assert manifest["license"] == "Apache-2.0" and manifest["queries"] == 1


def test_build_rejects_other_folders(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        build_livemcpbench(tmp_path, tmp_path / "out")


def test_server_alias() -> None:
    taken: set[str] = set()
    assert server_alias("Asset_Price_MCP", taken) == "asset-price-mcp"
    assert server_alias("asset price mcp", taken) == "asset-price-mcp-2"
    assert len(server_alias("x" * 60, taken)) <= 32


def test_numbered_lines() -> None:
    assert numbered_lines("1. a\n\n2) b \n3.c") == ["a", "b", "c"]


def test_splits_are_stratified_and_stable() -> None:
    qs = [
        QueryRecord(id=f"q{i}", query="x", vagueness="goal", gold=[["a__b"]] * (1 + i % 2))
        for i in range(20)
    ]
    a = assign_splits(qs, dev_ratio=0.6)
    assert [q.split for q in a] == [q.split for q in assign_splits(qs, dev_ratio=0.6)]
    for n_groups in (1, 2):
        members = [q for q in a if len(q.gold) == n_groups]
        assert sum(q.split == "dev" for q in members) == 6
