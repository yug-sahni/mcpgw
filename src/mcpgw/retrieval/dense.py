"""Dense retrieval: tools and queries embedded by a sentence-embedding model, ranked by cosine.

The index is a normalised float32 matrix held in memory, and tool embeddings are cached on disk
by model, revision and text, so they are computed once (provisional answer to open decision Q18).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, RetrievalResult
from mcpgw.retrieval.base import allowed_mask, check_k, timed, top_k
from mcpgw.retrieval.expansion import with_expansion
from mcpgw.retrieval.text import TextRepr, render_tool

Matrix = NDArray[np.float32]

# Instructions some models expect in front of a search query. Documents get none.
QUERY_PREFIXES: dict[str, str] = {
    "BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: ",
    "BAAI/bge-base-en-v1.5": "Represent this sentence for searching relevant passages: ",
    "BAAI/bge-large-en-v1.5": "Represent this sentence for searching relevant passages: ",
}


@runtime_checkable
class Encoder(Protocol):
    """Turns texts into L2-normalised vectors, one row per text."""

    model_id: str  # model and revision, e.g. "BAAI/bge-m3@<commit>"

    def encode(self, texts: Sequence[str], *, is_query: bool) -> Matrix: ...


def normalise(vectors: NDArray[Any]) -> Matrix:
    v = np.asarray(vectors, dtype=np.float32)
    if v.ndim != 2:
        raise ValueError("expected a 2-D array of vectors")
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    out: Matrix = (v / norms).astype(np.float32)
    return out


def pick_device() -> str:
    """Apple's MPS backend on a Mac when available, otherwise CPU (no CUDA assumed)."""
    try:
        import torch

        if torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


class SentenceTransformerEncoder:
    """Any sentence-transformers model, pinned by revision. Needs the ``dense`` extra."""

    def __init__(
        self,
        model: str,
        revision: str = "main",
        *,
        device: str | None = None,
        batch_size: int = 32,
        max_seq_length: int | None = 512,
    ) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise ImportError(
                "dense retrieval needs the 'dense' extra: uv sync --extra dense"
            ) from e
        self.model = model
        self.revision = revision
        self.model_id = f"{model}@{revision}"
        self.batch_size = batch_size
        self._st = SentenceTransformer(model, revision=revision, device=device or pick_device())
        if max_seq_length is not None:
            self._st.max_seq_length = max_seq_length
        self._prefix = QUERY_PREFIXES.get(model, "")

    def encode(self, texts: Sequence[str], *, is_query: bool) -> Matrix:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        inputs = [self._prefix + t for t in texts] if is_query else list(texts)
        vectors = self._st.encode(
            inputs,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return normalise(vectors)


def _slug(model_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model_id)


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EmbeddingCache:
    """Document vectors on disk, one folder per model and revision, keyed by text hash.

    ``vectors.npy`` holds the rows and ``keys.json`` the matching text hashes. Writes go to a
    temporary file first and are moved into place, so an interrupted run leaves the old cache."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, model_id: str) -> Path:
        return self.root / _slug(model_id)

    def load(self, model_id: str) -> dict[str, Matrix]:
        d = self._dir(model_id)
        keys_path, vec_path = d / "keys.json", d / "vectors.npy"
        if not keys_path.is_file() or not vec_path.is_file():
            return {}
        keys = json.loads(keys_path.read_text(encoding="utf-8"))
        vectors = np.load(vec_path)
        if len(keys) != len(vectors):
            return {}  # inconsistent: treat as empty and rebuild
        return {k: vectors[i] for i, k in enumerate(keys)}

    def save(self, model_id: str, entries: dict[str, Matrix]) -> None:
        d = self._dir(model_id)
        d.mkdir(parents=True, exist_ok=True)
        keys = sorted(entries)
        vectors = (
            np.stack([entries[k] for k in keys]).astype(np.float32)
            if keys
            else np.zeros((0, 0), dtype=np.float32)
        )
        tmp_vec, tmp_keys = d / "vectors.tmp.npy", d / "keys.tmp.json"
        np.save(tmp_vec, vectors)
        tmp_keys.write_text(json.dumps(keys), encoding="utf-8")
        os.replace(tmp_vec, d / "vectors.npy")
        os.replace(tmp_keys, d / "keys.json")


def embed_documents(
    encoder: Encoder, texts: Sequence[str], cache: EmbeddingCache | None = None
) -> tuple[Matrix, int]:
    """Embed texts, reusing cached rows. Returns the matrix and how many texts were new."""
    keys = [text_key(t) for t in texts]
    known = cache.load(encoder.model_id) if cache else {}
    missing = [i for i, k in enumerate(keys) if k not in known]
    if missing:
        fresh = encoder.encode([texts[i] for i in missing], is_query=False)
        for row, i in enumerate(missing):
            known[keys[i]] = fresh[row]
        if cache:
            cache.save(encoder.model_id, known)
    if not keys:
        return np.zeros((0, 0), dtype=np.float32), 0
    return normalise(np.stack([known[k] for k in keys])), len(missing)


class DenseRetriever:
    """Cosine similarity between the query vector and every allowed tool vector."""

    def __init__(
        self,
        records: Sequence[ToolRecord],
        encoder: Encoder,
        *,
        text_repr: TextRepr = "name_desc",
        cache: EmbeddingCache | None = None,
        name: str = "dense",
        expansions: Mapping[str, str] | None = None,
    ) -> None:
        self.name = name
        self.records = list(records)
        self.encoder = encoder
        texts = [
            with_expansion(render_tool(r, text_repr), r.qualified_name, expansions)
            for r in self.records
        ]
        self.matrix, self.newly_embedded = embed_documents(encoder, texts, cache)

    def score(self, query: str) -> NDArray[np.float32]:
        if not self.records:
            return np.zeros(0, dtype=np.float32)
        q = self.encoder.encode([query], is_query=True)[0]
        scores: NDArray[np.float32] = self.matrix @ q
        return scores

    def retrieve(
        self, query: str, k: int, filter: RetrievalFilter | None = None
    ) -> RetrievalResult:
        check_k(k)
        timings: dict[str, float] = {}
        with timed(timings, self.name):
            scores = self.score(query)
            mask = allowed_mask(self.records, filter)
            scored = [
                (r, float(s)) for r, s, ok in zip(self.records, scores, mask, strict=True) if ok
            ]
            items = top_k(scored, k, self.name)
        return RetrievalResult(items=items, timings_ms=timings)
