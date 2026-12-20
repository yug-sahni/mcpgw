# ADR 0004: Embedding model

Status: accepted. Date: 2026-12-20. Resolves SRS open decision Q3.

## Decision
Dense retrieval uses BGE-M3 (`BAAI/bge-m3`). It is the default in `mcpgw.config` and in
`mcpgw.example.yaml`.

## Reasons
- The retrieval pilot showed keyword search missing paraphrases, such as "homestays" for
  `airbnb_search`. A strong dense model is needed to close that gap.
- Open weights, runs on CPU or Apple's MPS backend within 16 GB RAM, and supports long inputs, so
  full tool schemas fit.

## Rules
- Pin `retrieval.embedding.revision` to a commit hash before any reported run. `main` is only a
  development default.
- BM25 stays as the baseline, and the hybrid (BM25 + BGE-M3 with reciprocal rank fusion) is the
  main candidate.

## Still open
The vector store (open decision Q18). With about 500 to 1,000 tools, an in-memory index saved
to disk is likely enough, but this is not decided.
