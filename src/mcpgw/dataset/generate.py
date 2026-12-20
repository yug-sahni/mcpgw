"""Generated benchmark queries and synthetic distractor tools, written by the generator model
(ADR 0003: a different model from the agents, so no agent is tested on its own writing).

Queries come at three vagueness levels for single tools (``named`` mentions the tool, ``action``
describes the operation, ``goal`` describes what the user wants), plus multi-tool goals with
steps. Distractors (open decision Q6) are plausible tools that look like a real one but do
something different; they are flagged ``synthetic`` and live on ``synth-*`` servers.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.records import ToolRecord
from mcpgw.dataset.leakage import leaks
from mcpgw.evaluation.candidates import seeded_order

Generate = Callable[[str], str]
DECOY_PREFIX = "decoy-of:"  # flag naming the real tool a distractor imitates

QUERY_PROMPT = """You write test requests for a tool-search benchmark.
For each tool below, write three requests a user might type, as JSON.
- "named": mentions the tool or its server by name.
- "action": describes the operation in plain words without the tool's name or its key terms.
- "goal": describes what the user wants to achieve, from which the tool is needed but not obvious.
Use concrete, realistic details. Do not copy phrases from the tool description.
Reply with only a JSON list: [{{"tool": "<name>", "named": "...", "action": "...", "goal": "..."}}].

Tools:
{tools}"""

MULTI_PROMPT = """You write test requests for a tool-search benchmark.
For each group of tools below, write one realistic user request that needs all of them, plus
the steps in order (one short step per tool). Do not use the tools' names or copy their
descriptions in the request.
Reply with only a JSON list:
[{{"tools": ["<name>", ...], "request": "...", "steps": ["...", ...]}}].

Groups:
{groups}"""

DISTRACTOR_PROMPT = """You write decoy tools for a tool-search benchmark.
For each tool below, invent one different tool that looks similar (same domain, overlapping
words) but does a different job, so a careless search could confuse them. Give it a new
snake_case name, a one-sentence description and a JSON input schema.
Reply with only a JSON list: [{{"of": "<original name>", "name": "...", "description": "...",
"inputSchema": {{...}}}}].

Tools:
{tools}"""


def parse_json_list(text: str) -> list[dict[str, Any]]:
    """The first JSON list in ``text`` (models sometimes wrap it in prose or a code fence)."""
    match = re.search(r"\[.*\]", text, flags=re.S)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def _tool_line(r: ToolRecord) -> str:
    return f"- {r.qualified_name}: {r.description or r.title or '(no description)'}"


def _qid(prefix: str, *parts: str) -> str:
    return f"{prefix}-" + hashlib.sha256("\0".join(parts).encode()).hexdigest()[:12]


def _gold_group(name: str, by_name: Mapping[str, list[str]], qualified: str) -> list[str]:
    return sorted(by_name.get(name, [qualified]))


@dataclass
class GenerationReport:
    queries: list[QueryRecord] = field(default_factory=list)
    rejected_leaky: int = 0
    unparsed_batches: int = 0


def generate_queries(
    generate: Generate,
    records: Sequence[ToolRecord],
    *,
    single_tools: int = 30,
    multi_groups: int = 20,
    group_size: int = 3,
    batch: int = 5,
    seed: int = 7,
    leakage_threshold: float | None = None,
) -> GenerationReport:
    """About ``3 * single_tools + multi_groups`` queries. Calls: ceil(single/batch) +
    ceil(multi/batch), so the defaults use 10 generator requests."""
    tools = {r.qualified_name: r for r in records if "synthetic" not in r.flags}
    by_name: dict[str, list[str]] = defaultdict(list)
    for r in tools.values():
        by_name[r.name].append(r.qualified_name)
    described = [q for q in seeded_order(sorted(tools), seed) if tools[q].description]
    report = GenerationReport()

    picked = described[:single_tools]
    for i in range(0, len(picked), batch):
        chunk = [tools[q] for q in picked[i : i + batch]]
        items = parse_json_list(
            generate(QUERY_PROMPT.format(tools="\n".join(map(_tool_line, chunk))))
        )
        if not items:
            report.unparsed_batches += 1
        for item in items:
            q = str(item.get("tool", ""))
            if q not in tools:
                continue
            levels: tuple[Literal["named"], Literal["action"], Literal["goal"]] = (
                "named",
                "action",
                "goal",
            )
            for level in levels:
                text = str(item.get(level, "")).strip()
                if not text:
                    continue
                rec = QueryRecord(
                    id=_qid("gen", q, level),
                    query=text,
                    vagueness=level,
                    gold=[_gold_group(tools[q].name, by_name, q)],
                    tags=["source:generated", f"server:{tools[q].alias}"],
                )
                if leaks(rec, tools, leakage_threshold):
                    report.rejected_leaky += 1
                    continue
                report.queries.append(rec)

    # Multi-tool groups: tools from different servers, taken from the rest of the order.
    rest = described[single_tools:]
    groups: list[list[str]] = []
    pool = list(rest)
    while pool and len(groups) < multi_groups:
        group: list[str] = []
        servers: set[str] = set()
        for q in list(pool):
            if tools[q].alias not in servers:
                group.append(q)
                servers.add(tools[q].alias)
                pool.remove(q)
            if len(group) == group_size:
                break
        if len(group) < 2:
            break
        groups.append(group)
    for i in range(0, len(groups), batch):
        group_chunk = groups[i : i + batch]
        text = "\n".join(
            f"{n + 1}. " + "; ".join(_tool_line(tools[q])[2:] for q in g)
            for n, g in enumerate(group_chunk)
        )
        items = parse_json_list(generate(MULTI_PROMPT.format(groups=text)))
        if not items:
            report.unparsed_batches += 1
        for item in items:
            names = [str(n) for n in item.get("tools", [])]
            request = str(item.get("request", "")).strip()
            if not request or not names or any(n not in tools for n in names):
                continue
            rec = QueryRecord(
                id=_qid("gen", *names),
                query=request,
                vagueness="goal",
                gold=[_gold_group(tools[n].name, by_name, n) for n in names],
                tags=["source:generated", "multi-tool"],
                steps=[str(s) for s in item.get("steps", []) if str(s).strip()],
            )
            if leaks(rec, tools, leakage_threshold):
                report.rejected_leaky += 1
                continue
            report.queries.append(rec)
    return report


def generate_distractors(
    generate: Generate,
    records: Sequence[ToolRecord],
    *,
    count: int = 100,
    batch: int = 5,
    seed: int = 11,
) -> list[ToolRecord]:
    """One synthetic look-alike for each of ``count`` sampled real tools."""
    tools = {r.qualified_name: r for r in records if "synthetic" not in r.flags}
    picked = [q for q in seeded_order(sorted(tools), seed) if tools[q].description][:count]
    out: dict[str, ToolRecord] = {}
    for i in range(0, len(picked), batch):
        chunk = [tools[q] for q in picked[i : i + batch]]
        items = parse_json_list(
            generate(DISTRACTOR_PROMPT.format(tools="\n".join(map(_tool_line, chunk))))
        )
        for item in items:
            original = tools.get(str(item.get("of", "")))
            name = re.sub(r"[^A-Za-z0-9_-]", "_", str(item.get("name", "")).strip())[:64]
            if original is None or not name or name == original.name:
                continue
            alias = ("synth-" + original.alias)[:32].rstrip("-")
            schema = item.get("inputSchema")
            rec = ToolRecord.model_validate(
                {
                    "alias": alias,
                    "name": name,
                    "description": str(item.get("description", "")).strip(),
                    "inputSchema": schema if isinstance(schema, dict) else {"type": "object"},
                    "flags": ["synthetic", f"{DECOY_PREFIX}{original.qualified_name}"],
                }
            )
            out.setdefault(rec.qualified_name, rec)
    return list(out.values())
