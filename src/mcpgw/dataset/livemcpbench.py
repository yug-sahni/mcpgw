"""LiveMCPBench as the offline corpus: 69 real MCP servers, 525 tools, 95 annotated tasks.

The data is not stored in this repository (open decision Q11). ``fetch_livemcpbench`` clones it
at a pinned commit, and ``build_livemcpbench`` converts it into a tool snapshot and a query
dataset. LiveMCPBench is Apache-2.0; the manifest records the source, commit and license.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcpgw.contracts.dataset import QueryRecord, write_dataset
from mcpgw.contracts.errors import ContractError
from mcpgw.contracts.records import ToolRecord, write_snapshot
from mcpgw.dataset.split import assign_splits

LIVEMCPBENCH_URL = "https://github.com/icip-cas/LiveMCPBench"
LIVEMCPBENCH_COMMIT = "36a51a1"
LICENSE = "Apache-2.0"

_NUMBERED = re.compile(r"^\s*\d+\s*[.)]\s*")


def fetch_livemcpbench(dest: Path, commit: str = LIVEMCPBENCH_COMMIT) -> Path:
    """Clone (or reuse) the repository and check out ``commit``."""
    if not (dest / ".git").is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", LIVEMCPBENCH_URL, str(dest)], check=True)
    subprocess.run(["git", "-C", str(dest), "checkout", "--quiet", commit], check=True)
    return dest


def server_alias(key: str, taken: set[str]) -> str:
    """``Asset_Price_MCP`` -> ``asset-price-mcp``; unique and at most 32 characters."""
    base = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")[:32].strip("-") or "server"
    alias, n = base, 2
    while alias in taken:
        suffix = f"-{n}"
        alias = base[: 32 - len(suffix)] + suffix
        n += 1
    taken.add(alias)
    return alias


def numbered_lines(text: str) -> list[str]:
    return [_NUMBERED.sub("", line).strip() for line in text.splitlines() if line.strip()]


@dataclass
class BuildReport:
    tools: int
    servers: int
    queries: int
    dropped: list[dict[str, Any]] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)


def convert_tools(servers: list[dict[str, Any]]) -> tuple[list[ToolRecord], dict[str, str]]:
    """ToolRecords for every tool, and a map from server key to alias."""
    taken: set[str] = set()
    records: list[ToolRecord] = []
    aliases: dict[str, str] = {}
    for server in servers:
        for key, block in sorted(server["tools"].items()):
            alias = server_alias(key, taken)
            aliases[key] = alias
            for tool in block.get("tools", []):
                records.append(
                    ToolRecord.model_validate(
                        {
                            "alias": alias,
                            "name": tool["name"],
                            "description": tool.get("description") or "",
                            "inputSchema": tool.get("inputSchema") or {"type": "object"},
                            "annotations": tool.get("annotations"),
                        }
                    )
                )
    return records, aliases


def convert_tasks(
    tasks: list[dict[str, Any]], records: list[ToolRecord]
) -> tuple[list[QueryRecord], list[dict[str, Any]]]:
    """One QueryRecord per task. Each annotated tool becomes a gold group holding every
    qualified name with that tool name, since same-named tools on two servers are
    interchangeable. Tasks naming a tool that is not in the corpus are dropped and reported."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for r in records:
        by_name[r.name].append(r.qualified_name)
    queries: list[QueryRecord] = []
    dropped: list[dict[str, Any]] = []
    for task in tasks:
        meta = task["Annotator Metadata"]
        tool_names = list(dict.fromkeys(numbered_lines(meta.get("Tools", ""))))
        missing = [n for n in tool_names if n not in by_name]
        if missing or not tool_names:
            dropped.append({"id": task["task_id"], "missing_tools": missing})
            continue
        queries.append(
            QueryRecord(
                id=f"lmb-{task['task_id']}",
                query=task["Question"].strip(),
                vagueness="goal",
                gold=[sorted(by_name[n]) for n in tool_names],
                tags=["source:livemcpbench", f"category:{task.get('category', 'unknown')}"]
                + (["multi-tool"] if len(tool_names) > 1 else []),
                steps=numbered_lines(meta.get("Steps", "")),
            )
        )
    return queries, dropped


def build_livemcpbench(source: Path, out_dir: Path, dev_ratio: float = 0.6) -> BuildReport:
    """Write ``livemcpbench-tools.jsonl``, ``livemcpbench-queries.jsonl`` and a manifest."""
    tools_path = source / "tools" / "LiveMCPTool" / "tools.json"
    tasks_path = source / "annotated_data" / "all_annotations.json"
    if not tools_path.is_file() or not tasks_path.is_file():
        raise ContractError(f"{source} does not look like a LiveMCPBench checkout")
    servers = json.loads(tools_path.read_text(encoding="utf-8"))
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    records, aliases = convert_tools(servers)
    queries, dropped = convert_tasks(tasks, records)
    queries = assign_splits(queries, dev_ratio=dev_ratio)

    out_dir.mkdir(parents=True, exist_ok=True)
    snap = write_snapshot(records, out_dir / "livemcpbench-tools.jsonl")
    write_dataset(queries, out_dir / "livemcpbench-queries.jsonl")
    commit = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    manifest = {
        "source": LIVEMCPBENCH_URL,
        "commit": commit or LIVEMCPBENCH_COMMIT,
        "license": LICENSE,
        "tools": snap,
        "servers": {key: aliases[key] for key in sorted(aliases)},
        "queries": len(queries),
        "splits": {s: sum(q.split == s for q in queries) for s in ("dev", "test")},
        "dropped_tasks": dropped,
    }
    (out_dir / "livemcpbench-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return BuildReport(
        tools=len(records),
        servers=len(aliases),
        queries=len(queries),
        dropped=dropped,
        manifest=manifest,
    )
