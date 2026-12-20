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
- `retrieval.embedding.revision` is pinned to Hugging Face commit `5617a9f61b028005a4858fdac845db406aefb181`
  (checked 2026-12-20). Change it only with a new ADR entry, and re-embed every index.
- BM25 stays as the baseline, and the hybrid (BM25 + BGE-M3 with reciprocal rank fusion) is the
  main candidate.

## Index
The vector store (open decision Q18) has a provisional answer in ADR 0005.
