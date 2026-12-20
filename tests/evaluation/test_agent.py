from collections.abc import Sequence
from pathlib import Path

import pytest

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.llm import LLMResponse, Message, ToolCall, Usage
from mcpgw.contracts.records import ToolRecord, read_snapshot
from mcpgw.contracts.selector import ToolDefinition
from mcpgw.evaluation.agent import run_task, summarise
from mcpgw.gateway.selector import RetrieverSelector
from mcpgw.retrieval import BM25Retriever

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "data" / "sample_tools.jsonl"
QUERY = QueryRecord(id="q", query="show recent commits", vagueness="action", gold=[["git__log"]])


class Scripted:
    """Replays a fixed list of replies and records what it was sent."""

    def __init__(self, replies: list[list[ToolCall] | str]) -> None:
        self.replies = replies
        self.seen_tools: list[list[str]] = []

    def complete(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition] = (),
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        self.seen_tools.append([t.name for t in tools])
        reply = self.replies.pop(0)
        usage = Usage(input_tokens=100 * len(tools), output_tokens=5)
        if isinstance(reply, str):
            return LLMResponse(text=reply, usage=usage)
        return LLMResponse(tool_calls=reply, usage=usage)

    def generate(self, prompt: str) -> str:
        return ""


@pytest.fixture(scope="module")
def records() -> list[ToolRecord]:
    return read_snapshot(FIXTURE)


def test_all_tools_setup_succeeds(records: list[ToolRecord]) -> None:
    llm = Scripted([[ToolCall(id="1", name="git__log", arguments={})], "Done."])
    r = run_task(llm, QUERY, records, setup="all-tools")
    assert r.success and r.stopped == "answered" and r.turns == 2
    assert len(llm.seen_tools[0]) == 12
    assert r.input_tokens == 2 * 1200


def test_gateway_setup_searches_then_calls(records: list[ToolRecord]) -> None:
    llm = Scripted(
        [
            [ToolCall(id="1", name="search_tools", arguments={"query": "recent commits"})],
            [ToolCall(id="2", name="call_tool", arguments={"name": "git__log", "arguments": {}})],
            "Here are the commits.",
        ]
    )
    sel = RetrieverSelector(records, BM25Retriever(records))
    r = run_task(llm, QUERY, records, setup="gateway-bm25", selector=sel, k=3)
    assert llm.seen_tools[0] == ["search_tools", "call_tool"]
    assert r.retrieved_all and r.selected_all and r.args_valid and r.success
    assert r.searches == 1 and r.calls == ["git__log"]


def test_invalid_arguments_fail_criterion_3(records: list[ToolRecord]) -> None:
    q = QueryRecord(id="r", query="read a file", vagueness="action", gold=[["fs__read_file"]])
    llm = Scripted([[ToolCall(id="1", name="fs__read_file", arguments={"path": 5})], "ok"])
    r = run_task(llm, q, records, setup="all-tools")
    assert r.selected_all and not r.args_valid and not r.success and r.invalid_calls == 1


def test_wrong_tool_and_max_turns(records: list[ToolRecord]) -> None:
    llm = Scripted(
        [[ToolCall(id=str(i), name="web__search", arguments={"query": "x"})] for i in range(3)]
    )
    r = run_task(llm, QUERY, records, setup="all-tools", max_turns=3)
    assert not r.selected_all and r.stopped == "max_turns"
    table = summarise([r])
    assert "| all-tools | 1 | 0.0% |" in table
