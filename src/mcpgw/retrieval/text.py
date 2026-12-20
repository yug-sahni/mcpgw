"""How a tool is turned into text for indexing, and how text is split into tokens."""

from __future__ import annotations

import re
from typing import Any, Literal

from mcpgw.contracts.records import ToolRecord

TextRepr = Literal["name", "name_desc", "name_desc_params"]

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TOKEN = re.compile(r"[a-z0-9]+")

# Small on purpose: function words only. Domain words such as "file" or "list" stay.
# fmt: off
STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "for", "from", "in", "into",
        "is", "it", "its", "me", "my", "of", "on", "or", "that", "the", "this", "to", "was",
        "what", "when", "which", "will", "with", "you", "your", "i", "we", "our", "please",
    }
)
# fmt: on


def identifier_words(identifier: str) -> str:
    """``readFile`` / ``read_file`` / ``read-file`` -> ``read file``."""
    spaced = _CAMEL.sub(" ", identifier)
    return re.sub(r"[_\-.:/]+", " ", spaced).strip()


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with identifiers split and function words removed."""
    return [t for t in _TOKEN.findall(identifier_words(text).lower()) if t not in STOPWORDS]


def _params(schema: dict[str, Any]) -> list[str]:
    props = schema.get("properties")
    if not isinstance(props, dict):
        return []
    out = []
    for name in sorted(props):
        spec = props[name]
        desc = spec.get("description") if isinstance(spec, dict) else None
        words = identifier_words(str(name))
        out.append(f"{words}: {desc}" if isinstance(desc, str) and desc else words)
    return out


def render_tool(record: ToolRecord, text_repr: TextRepr = "name_desc") -> str:
    """Natural-language text for one tool. Used by every retriever, so they see the same input.

    ``name`` is the server alias, tool name and title. ``name_desc`` adds the description.
    ``name_desc_params`` also adds each parameter's name and description."""
    head = f"{identifier_words(record.alias)} {identifier_words(record.name)}"
    parts = [head]
    if record.title:
        parts.append(record.title)
    if text_repr in ("name_desc", "name_desc_params") and record.description:
        parts.append(record.description.strip())
    if text_repr == "name_desc_params":
        params = _params(record.input_schema)
        if params:
            parts.append("Parameters: " + "; ".join(params))
    return ". ".join(p for p in parts if p)
