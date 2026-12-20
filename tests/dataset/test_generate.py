import json
from pathlib import Path

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.records import ToolRecord, read_snapshot
from mcpgw.dataset.generate import generate_distractors, generate_queries, parse_json_list
from mcpgw.dataset.leakage import leaks, lexical_coverage

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "data" / "sample_tools.jsonl"


def records() -> list[ToolRecord]:
    return read_snapshot(FIXTURE)


def fake_generator(prompt: str) -> str:
    names = [
        line[2:].split(":")[0]
        for line in prompt.splitlines()
        if line.startswith("- ") and "__" in line.split(":")[0]
    ]
    if "decoy" in prompt:
        return json.dumps(
            [
                {
                    "of": n,
                    "name": "x_" + n.split("__")[1],
                    "description": "Something else.",
                    "inputSchema": {"type": "object"},
                }
                for n in names
            ]
        )
    if "three requests" in prompt:
        return (
            "Here you go:\n```json\n"
            + json.dumps(
                [
                    {
                        "tool": n,
                        "named": f"use {n}",
                        "action": "please do the thing",
                        "goal": "I want an outcome",
                    }
                    for n in names
                ]
            )
            + "\n```"
        )
    groups = [
        [part.split(":")[0].strip() for part in line.split(". ", 1)[1].split("; ")]
        for line in prompt.splitlines()
        if line[:1].isdigit()
    ]
    return json.dumps(
        [
            {
                "tools": g,
                "request": "do a few things",
                "steps": [f"step {i}" for i in range(len(g))],
            }
            for g in groups
        ]
    )


def test_parse_json_list() -> None:
    assert parse_json_list('noise [{"a": 1}, 2] more') == [{"a": 1}]
    assert parse_json_list("no json") == [] and parse_json_list("[not json]") == []


def test_generate_queries() -> None:
    report = generate_queries(fake_generator, records(), single_tools=4, multi_groups=2, batch=2)
    singles = [q for q in report.queries if "multi-tool" not in q.tags]
    multis = [q for q in report.queries if "multi-tool" in q.tags]
    assert len(singles) == 12 and {q.vagueness for q in singles} == {"named", "action", "goal"}
    assert len(multis) == 2 and all(len(q.gold) == len(q.steps) >= 2 for q in multis)
    assert len({q.id for q in report.queries}) == len(report.queries)


def test_leaky_queries_are_rejected() -> None:
    def copying(prompt: str) -> str:
        names = [
            line[2:].split(":")[0]
            for line in prompt.splitlines()
            if line.startswith("- ") and "__" in line.split(":")[0]
        ]
        return json.dumps(
            [
                {
                    "tool": n,
                    "named": "n",
                    "action": n.split("__")[1].replace("_", " "),
                    "goal": "zzz qqq",
                }
                for n in names
            ]
        )

    report = generate_queries(
        copying, records(), single_tools=3, multi_groups=0, leakage_threshold=0.5
    )
    assert report.rejected_leaky == 3
    assert {q.vagueness for q in report.queries} == {"named", "goal"}


def test_lexical_coverage() -> None:
    tools = {r.qualified_name: r for r in records()}
    q = QueryRecord(
        id="a", query="read file contents", vagueness="action", gold=[["fs__read_file"]]
    )
    assert lexical_coverage(q, tools) == 1.0 and leaks(q, tools, 0.5)
    named = q.model_copy(update={"vagueness": "named"})
    assert not leaks(named, tools, 0.5) and not leaks(q, tools, None)


def test_generate_distractors() -> None:
    synth = generate_distractors(fake_generator, records(), count=4, batch=3)
    assert len(synth) == 4
    assert all(r.alias.startswith("synth-") and r.flags[0] == "synthetic" for r in synth)
    real = {r.qualified_name for r in records()}
    assert all(r.flags[1].removeprefix("decoy-of:") in real for r in synth)
