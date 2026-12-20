"""End-to-end runs (open decision Q5): an LLM agent works on each task in one of two setups.

- ``all-tools``: every candidate tool definition is sent with each request.
- ``gateway``: the agent only has ``search_tools`` and ``call_tool``, as with ``mcpgw serve``.

Tools are simulated: valid arguments get a generic success result, invalid ones an error, so no
real service is touched. Scoring follows Q5. Criteria 1-3 are checked in code. Criteria 4-5
(expected tool results and the final answer) need expected outputs per task, which LiveMCPBench
does not provide, so they are reported as not scored and ``success`` means 1-3 all hold.
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from jsonschema import validators

from mcpgw.contracts.dataset import QueryRecord, gold_satisfied
from mcpgw.contracts.llm import LLMClient, Message, ToolCall
from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter
from mcpgw.contracts.selector import ToolDefinition
from mcpgw.gateway.selector import RetrieverSelector, tool_definition

SYSTEM = (
    "You are an assistant that completes the user's task by calling tools. Call the tools the "
    "task needs, one step at a time, then reply with a short final answer. Tool results in this "
    "session are simulated; treat a successful result as done and move on."
)
GATEWAY_SYSTEM = SYSTEM + (
    " You do not see the tools directly. Before each step, call search_tools with a short "
    "description of that step, then call the right tool through call_tool with its exact name "
    "and arguments matching its schema."
)

SEARCH_DEF = ToolDefinition(
    name="search_tools",
    description="Find the tools relevant to one step of the task. Returns names and full schemas.",
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What the next step needs to do."},
            "k": {"type": "integer", "description": "How many tools to return."},
        },
        "required": ["query"],
    },
)
CALL_DEF = ToolDefinition(
    name="call_tool",
    description="Call a tool found with search_tools.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Exact tool name."},
            "arguments": {"type": "object", "description": "Arguments matching its schema."},
        },
        "required": ["name"],
    },
)


@dataclass
class TaskResult:
    id: str
    setup: str
    retrieved_all: bool  # Q5 criterion 1
    selected_all: bool  # Q5 criterion 2
    args_valid: bool  # Q5 criterion 3
    success: bool  # criteria 1-3; criteria 4-5 not scored on this corpus
    calls: list[str] = field(default_factory=list)
    invalid_calls: int = 0
    searches: int = 0
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    stopped: str = ""  # "answered", "max_turns" or an error

    def to_json(self) -> str:
        return json.dumps(asdict(self))


def _valid(record: ToolRecord, args: dict[str, Any]) -> bool:
    schema = record.input_schema or {"type": "object"}
    try:
        cls = validators.validator_for(schema)
        cls.check_schema(schema)
    except Exception:
        return True
    return not any(True for _ in cls(schema).iter_errors(args))


def run_task(
    llm: LLMClient,
    query: QueryRecord,
    records: Sequence[ToolRecord],
    *,
    setup: str,
    selector: RetrieverSelector | None = None,
    candidates: frozenset[str] | None = None,
    k: int = 8,
    max_turns: int = 8,
) -> TaskResult:
    """``selector`` given means the gateway setup; otherwise all candidate tools are sent."""
    by_name = {r.qualified_name: r for r in records}
    allowed = candidates or frozenset(by_name)
    gateway = selector is not None
    tools = (
        [SEARCH_DEF, CALL_DEF]
        if gateway
        else [tool_definition(by_name[q]) for q in sorted(allowed)]
    )
    messages = [Message(role="user", content=query.query)]
    retrieved: set[str] = set()
    called: list[str] = []
    invalid = searches = turns = tin = tout = 0
    stopped = "max_turns"
    start = time.perf_counter()

    def execute(call: ToolCall) -> str:
        nonlocal invalid, searches
        if gateway and call.name == "search_tools":
            searches += 1
            text = str(call.arguments.get("query", "")).strip() or query.query
            n = call.arguments.get("k", k)
            n = n if isinstance(n, int) and 1 <= n <= 50 else k
            assert selector is not None
            res = selector.retriever.retrieve(text, n, RetrievalFilter(tool_ids=allowed))
            found = [by_name[i.qualified_name] for i in res.items]
            retrieved.update(r.qualified_name for r in found)
            return json.dumps(
                {"tools": [tool_definition(r).model_dump(by_alias=True) for r in found]}
            )
        name, args = call.name, call.arguments
        if gateway:
            if call.name != "call_tool":
                return json.dumps({"error": {"code": "tool_not_found", "message": call.name}})
            name = str(call.arguments.get("name", ""))
            raw = call.arguments.get("arguments") or {}
            args = raw if isinstance(raw, dict) else {}
        record = by_name.get(name)
        if record is None or name not in allowed:
            invalid += 1
            return json.dumps({"error": {"code": "tool_not_found", "message": name}})
        called.append(name)
        if not _valid(record, args):
            invalid += 1
            return json.dumps({"error": {"code": "invalid_arguments", "message": name}})
        return json.dumps({"status": "ok", "tool": name, "result": "simulated success"})

    try:
        for turns in range(1, max_turns + 1):  # noqa: B007 - turns is reported
            reply = llm.complete(messages, tools, system=GATEWAY_SYSTEM if gateway else SYSTEM)
            tin += reply.usage.input_tokens
            tout += reply.usage.output_tokens
            messages.append(
                Message(role="assistant", content=reply.text, tool_calls=reply.tool_calls)
            )
            if not reply.tool_calls:
                stopped = "answered"
                break
            for call in reply.tool_calls:
                messages.append(Message(role="tool", content=execute(call), tool_call_id=call.id))
    except Exception as e:
        stopped = f"{type(e).__name__}: {e}"
        if type(e).__name__ == "DailyLimitReached":
            raise

    retrieved_all = gold_satisfied(query.gold, retrieved) if gateway else True
    selected_all = gold_satisfied(query.gold, called)
    args_valid = bool(called) and invalid == 0
    return TaskResult(
        id=query.id,
        setup=setup,
        retrieved_all=retrieved_all,
        selected_all=selected_all,
        args_valid=args_valid,
        success=retrieved_all and selected_all and args_valid,
        calls=called,
        invalid_calls=invalid,
        searches=searches,
        turns=turns,
        input_tokens=tin,
        output_tokens=tout,
        seconds=round(time.perf_counter() - start, 3),
        stopped=stopped,
    )


def summarise(results: Sequence[TaskResult]) -> str:
    """Markdown table: one row per setup."""
    setups = sorted({r.setup for r in results})
    lines = [
        "| Setup | Tasks | Success (Q5 1-3) | Retrieved all | Selected all | Args valid | "
        "Input tokens/task | Turns/task |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in setups:
        rs = [r for r in results if r.setup == s]
        n = len(rs)

        def share(attr: str, rows: list[TaskResult] = rs, total: int = n) -> str:
            return f"{100 * sum(bool(getattr(r, attr)) for r in rows) / total:.1f}%"

        lines.append(
            f"| {s} | {n} | {share('success')} | {share('retrieved_all')} | "
            f"{share('selected_all')} | {share('args_valid')} | "
            f"{sum(r.input_tokens for r in rs) / n:,.0f} | {sum(r.turns for r in rs) / n:.1f} |"
        )
    return "\n".join(lines) + "\n"
