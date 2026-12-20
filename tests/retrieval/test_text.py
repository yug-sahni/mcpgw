from mcpgw.contracts.records import ToolRecord
from mcpgw.retrieval.text import identifier_words, render_tool, tokenize


def _by_name(records: list[ToolRecord], q: str) -> ToolRecord:
    return next(r for r in records if r.qualified_name == q)


def test_identifier_words() -> None:
    assert identifier_words("readFile") == "read File"
    assert identifier_words("read_file") == "read file"
    assert identifier_words("HTTPRequest") == "HTTP Request"
    assert identifier_words("git-log") == "git log"


def test_tokenize_splits_identifiers_and_drops_function_words() -> None:
    assert tokenize("Please read_file from the repo") == ["read", "file", "repo"]
    assert tokenize("") == []


def test_render_levels(records: list[ToolRecord]) -> None:
    r = _by_name(records, "fs__read_file")
    assert render_tool(r, "name") == "fs read file"
    assert (
        render_tool(r, "name_desc") == "fs read file. Read the complete contents of a file as text."
    )
    full = render_tool(r, "name_desc_params")
    assert full.endswith("Parameters: path: Absolute path of the file")


def test_render_without_description(records: list[ToolRecord]) -> None:
    r = _by_name(records, "docs__get_document")
    assert render_tool(r, "name_desc") == "docs get document"
    assert render_tool(r, "name_desc_params") == "docs get document. Parameters: id"
