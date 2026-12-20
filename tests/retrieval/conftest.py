from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest

from mcpgw.contracts.records import ToolRecord, read_snapshot
from mcpgw.retrieval.dense import Matrix, normalise
from mcpgw.retrieval.text import tokenize

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "data" / "sample_tools.jsonl"


@pytest.fixture(scope="session")
def records() -> list[ToolRecord]:
    return read_snapshot(FIXTURE)


class HashingEncoder:
    """Deterministic stand-in for a sentence-embedding model: bag of hashed tokens plus a few
    synonym links, so tests can check paraphrase matching without downloading a model."""

    SYNONYMS: ClassVar[dict[str, str]] = {
        "grab": "download",
        "url": "page",
        "webpage": "page",
        "folder": "directory",
    }

    def __init__(self, dim: int = 64, model_id: str = "test/hashing@v1") -> None:
        self.dim = dim
        self.model_id = model_id
        self.calls = 0
        self.texts_encoded = 0

    def encode(self, texts: Sequence[str], *, is_query: bool) -> Matrix:
        self.calls += 1
        self.texts_encoded += len(texts)
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            for tok in tokenize(text):
                tok = self.SYNONYMS.get(tok, tok)
                out[i, sum(map(ord, tok)) % self.dim] += 1.0
        return normalise(out)


@pytest.fixture
def encoder() -> HashingEncoder:
    return HashingEncoder()
