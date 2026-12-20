import json
from pathlib import Path
from typing import Any

import pytest

from mcpgw.config import LLMRoleConfig
from mcpgw.contracts.llm import Message, ToolCall
from mcpgw.contracts.selector import ToolDefinition
from mcpgw.llm import DailyLimitReached, LLMError, OpenAICompatClient, RateLimiter
from mcpgw.llm.client import function_name

ROLE = LLMRoleConfig(provider="groq", model="qwen/qwen3.8-27b", max_rpm=100, max_rpd=3)


class FakeTransport:
    def __init__(self, replies: list[dict[str, Any] | Exception]) -> None:
        self.replies = replies
        self.bodies: list[dict[str, Any]] = []
        self.urls: list[str] = []

    def __call__(
        self, url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        self.urls.append(url)
        self.bodies.append(body)
        assert headers["Authorization"] == "Bearer k"
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def chat(content: str = "", calls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = calls
    return {
        "model": "served",
        "choices": [{"message": msg}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 3, "total_tokens": 14},
    }


def client(tmp_path: Path, transport: FakeTransport) -> OpenAICompatClient:
    return OpenAICompatClient(
        ROLE, tmp_path, api_key="k", transport=transport, sleep=lambda s: None
    )


def test_text_reply_is_cached(tmp_path: Path) -> None:
    t = FakeTransport([chat("hello")])
    c = client(tmp_path, t)
    assert c.generate("hi") == "hello"
    assert c.generate("hi") == "hello"
    assert len(t.bodies) == 1 and c.cache_hits == 1
    assert t.urls[0] == "https://api.groq.com/openai/v1/chat/completions"
    saved = json.loads(next((tmp_path / "groq").rglob("*.json")).read_text())
    assert saved["model"] == "qwen/qwen3.8-27b" and saved["served_model"] == "served"
    assert "date" in saved


def test_tool_calls_round_trip_names(tmp_path: Path) -> None:
    tools = [ToolDefinition(name="12306-mcp__get_tickets", description="d", inputSchema={})]
    wire = function_name("12306-mcp__get_tickets")
    t = FakeTransport(
        [chat(calls=[{"id": "c1", "function": {"name": wire, "arguments": '{"a": 1}'}}])]
    )
    reply = client(tmp_path, t).complete(
        [
            Message(role="user", content="go"),
            Message(
                role="assistant",
                content="",
                tool_calls=[ToolCall(id="c0", name="12306-mcp__get_tickets", arguments={})],
            ),
            Message(role="tool", content="ok", tool_call_id="c0"),
        ],
        tools,
        system="sys",
    )
    assert reply.tool_calls == [
        ToolCall(id="c1", name="12306-mcp__get_tickets", arguments={"a": 1})
    ]
    assert reply.usage.input_tokens == 11
    body = t.bodies[0]
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert body["messages"][2]["tool_calls"][0]["function"]["name"] == wire
    assert body["tools"][0]["function"]["name"] == wire


def test_function_name_rules() -> None:
    assert function_name("fs__read_file") == "fs__read_file"
    assert function_name("12306-mcp__x").startswith("t_")
    assert len(function_name("a" * 100)) == 64


def test_retries_rate_limits_then_counts_failures(tmp_path: Path) -> None:
    t = FakeTransport([LLMError("HTTP 429: slow down"), chat("ok")])
    c = client(tmp_path, t)
    assert c.generate("x") == "ok"
    assert c.limiter.usage_today()["requests"] == 2  # the failed try counts (ADR 0003 rule 2)


def test_non_retryable_error(tmp_path: Path) -> None:
    with pytest.raises(LLMError, match="400"):
        client(tmp_path, FakeTransport([LLMError("HTTP 400: bad")])).generate("x")


def test_daily_limit(tmp_path: Path) -> None:
    c = client(tmp_path, FakeTransport([chat("1"), chat("2"), chat("3")]))
    for i in range(3):
        c.generate(f"q{i}")
    with pytest.raises(DailyLimitReached):
        c.generate("q4")
    assert c.generate("q0") == "1"  # cached answers still work after the limit


def test_missing_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    c = OpenAICompatClient(ROLE, tmp_path, transport=FakeTransport([]))
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        c.generate("x")


def test_rate_limiter_waits_per_minute(tmp_path: Path) -> None:
    now = [0.0]
    waits: list[float] = []

    def sleep(s: float) -> None:
        waits.append(s)
        now[0] += s

    lim = RateLimiter(tmp_path, "t", rpm=2, rpd=10, clock=lambda: now[0], sleep=sleep)
    lim.acquire()
    lim.acquire()
    lim.acquire()
    assert waits and sum(waits) >= 59
