"""Description expansion (open decision Q12): extra text indexed with each tool.

The generator model writes a few short example requests per tool, in users' words rather than
the tool's. Retrievers index ``tool text + expansion``, which targets the paraphrase gap the
pilot found (e.g. "homestays" for ``airbnb_search``). Expansions are generated once, saved as
JSONL keyed by qualified name and content hash, and reused; a changed tool is re-expanded.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from mcpgw.contracts.records import ToolRecord

EXPANSION_PROMPT = """For each tool below, write 4 short, varied requests a user might type when
they need it. Use everyday words and synonyms; avoid the tool's own name and wording.
Reply with only a JSON list: [{{"tool": "<name>", "requests": ["...", "...", "...", "..."]}}].

Tools:
{tools}"""


def read_expansions(path: Path, records: Sequence[ToolRecord]) -> dict[str, str]:
    """Expansions whose content hash still matches the tool."""
    if not path.is_file():
        return {}
    current = {r.qualified_name: r.content_hash for r in records}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if current.get(row["tool"]) == row["content_hash"]:
            out[row["tool"]] = row["text"]
    return out


def generate_expansions(
    generate: Callable[[str], str],
    records: Sequence[ToolRecord],
    path: Path,
    *,
    batch: int = 10,
) -> dict[str, str]:
    """Expand every tool without a current expansion; append results to ``path``."""
    from mcpgw.dataset.generate import parse_json_list

    have = read_expansions(path, records)
    todo = [r for r in records if r.qualified_name not in have]
    by_name = {r.qualified_name: r for r in records}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for i in range(0, len(todo), batch):
            chunk = todo[i : i + batch]
            lines = "\n".join(
                f"- {r.qualified_name}: {r.description or r.title or r.name}" for r in chunk
            )
            for item in parse_json_list(generate(EXPANSION_PROMPT.format(tools=lines))):
                name = str(item.get("tool", ""))
                reqs = [str(x).strip() for x in item.get("requests", []) if str(x).strip()]
                if name in by_name and reqs:
                    text = " ".join(f"{q.rstrip('.')}." for q in reqs[:6])
                    have[name] = text
                    row = {"tool": name, "content_hash": by_name[name].content_hash, "text": text}
                    fh.write(json.dumps(row) + "\n")
            fh.flush()
    return have


def with_expansion(text: str, qualified_name: str, expansions: Mapping[str, str] | None) -> str:
    extra = (expansions or {}).get(qualified_name)
    return f"{text}. Example requests: {extra}" if extra else text
