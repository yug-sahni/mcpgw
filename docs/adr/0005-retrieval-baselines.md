# ADR 0005: Retrieval baselines and the dense index

Status: accepted for development; the index choice is provisional. Date: 2026-12-20.
Covers M3 and M4 and gives a provisional answer to open decision Q18.

## Decision
- **Tool text.** Every retriever indexes the same text from `retrieval.render_tool`: server alias
  and tool name split into words, the title, the description, and with `name_desc_params` each
  parameter's name and description. `retrieval.text_repr` chooses the level.
- **Retrievers.** `random` (floor), `bm25` (lexical baseline), `dense` (BGE-M3, cosine), and
  `hybrid` (reciprocal rank fusion of BM25 and dense, constant 60, depth 100). These are the
  methods the research statement compares.
- **Determinism.** Ties break by qualified name. The random baseline is seeded by query and
  seed, so every run can be repeated exactly.
- **Degradation.** If the dense model fails, the hybrid returns the BM25 ranking and sets
  `degraded`, instead of failing the search.
- **Dense index (Q18, provisional).** A normalised float32 matrix in memory, scored by one matrix
  product. Tool vectors are cached under `indexes/embeddings/<model>@<revision>/`, keyed by a
  hash of the rendered text, so a changed tool or a new model revision is re-embedded and nothing
  else is. At 1,000 tools and 1,024 dimensions this is 4 MB and well under a millisecond per
  query, so a vector database adds nothing yet. Revisit if the corpus grows past about 100,000
  tools.
- **Dependencies.** `sentence-transformers` is an optional extra (`uv sync --extra dense`), so
  BM25 work and CI do not download a model. The device is Apple's MPS backend when available,
  otherwise CPU.

## Not built yet
The cross-encoder reranker (`hybrid_rerank`), description expansion (Q12) and the gateway's
`search_tools`.
