# Lexical baselines on LiveMCPBench, 20 December 2026

- Corpus: LiveMCPBench at commit 36a51a1 (525 tools, 69 servers, 90 gold queries). Split: all. Tool files: livemcpbench-tools.jsonl.
- Queries: 90. Tools: 525. Seeds averaged: 3. Intervals: 95% bootstrap over queries (first seed).
- Recall: share of needed tools found. All found: every needed tool found.
- Tokens: estimated tokens of the tool definitions returned (about 4 characters each).

## All 525 tools

| Retriever | Query | k | Recall | All found | Any found | MRR | Tokens | Saved | p95 ms |
|---|---|---|---|---|---|---|---|---|---|
| bm25 | per step | 3 | 63.9% (56.0% to 71.8%) | 44.4% | 83.3% | 0.623 | 1,457 | 98.5% | 0.4 |
| bm25 | per step | 5 | 68.4% (60.9% to 75.9%) | 52.2% | 84.4% | 0.617 | 2,413 | 97.5% | 0.4 |
| bm25 | per step | 8 | 75.5% (68.6% to 82.4%) | 61.1% | 90.0% | 0.620 | 3,865 | 96.0% | 0.4 |
| bm25 | per step | 10 | 77.3% (70.5% to 84.4%) | 63.3% | 91.1% | 0.620 | 4,766 | 95.1% | 0.4 |
| bm25 | per step | 20 | 80.3% (73.1% to 86.4%) | 67.8% | 91.1% | 0.617 | 9,219 | 90.5% | 0.4 |
| bm25 | whole request | 3 | 31.7% (24.5% to 39.4%) | 14.4% | 56.7% | 0.441 | 618 | 99.4% | 0.9 |
| bm25 | whole request | 5 | 36.5% (29.1% to 44.6%) | 18.9% | 61.1% | 0.450 | 1,004 | 99.0% | 0.9 |
| bm25 | whole request | 8 | 41.8% (33.8% to 49.7%) | 21.1% | 66.7% | 0.458 | 1,602 | 98.4% | 0.9 |
| bm25 | whole request | 10 | 43.7% (36.1% to 51.3%) | 22.2% | 71.1% | 0.463 | 2,059 | 97.9% | 0.9 |
| bm25 | whole request | 20 | 52.9% (44.9% to 61.2%) | 27.8% | 77.8% | 0.468 | 4,326 | 95.6% | 0.9 |
| random | per step | 3 | 3.6% (1.8% to 6.0%) | 0.0% | 11.1% | 0.030 | 1,562 | 98.4% | 0.5 |
| random | per step | 5 | 4.7% (2.4% to 7.1%) | 0.0% | 14.4% | 0.030 | 2,585 | 97.3% | 0.5 |
| random | per step | 8 | 6.5% (3.9% to 9.4%) | 0.0% | 20.0% | 0.030 | 4,173 | 95.7% | 0.5 |
| random | per step | 10 | 7.8% (5.0% to 10.8%) | 0.0% | 23.3% | 0.031 | 5,229 | 94.6% | 0.5 |
| random | per step | 20 | 16.1% (11.2% to 21.8%) | 3.3% | 36.7% | 0.033 | 10,135 | 89.6% | 0.5 |
| random | whole request | 3 | 1.5% (0.0% to 4.4%) | 1.1% | 2.2% | 0.011 | 528 | 99.5% | 0.7 |
| random | whole request | 5 | 1.5% (0.0% to 4.4%) | 1.1% | 2.2% | 0.011 | 964 | 99.0% | 0.7 |
| random | whole request | 8 | 2.2% (0.4% to 5.2%) | 1.1% | 4.4% | 0.015 | 1,514 | 98.4% | 0.7 |
| random | whole request | 10 | 3.0% (0.7% to 5.9%) | 1.1% | 6.7% | 0.017 | 1,899 | 98.0% | 0.7 |
| random | whole request | 20 | 4.9% (2.0% to 8.4%) | 1.1% | 12.2% | 0.021 | 3,774 | 96.1% | 0.7 |

## Recall as tools increase

| Retriever | Query | k | 50 | 100 | 200 | 400 | 525 |
|---|---|---|---|---|---|---|---|
| bm25 | per step | 3 | 80.7% | 78.0% | 72.6% | 65.9% | 63.9% |
| bm25 | per step | 5 | 82.9% | 81.0% | 78.7% | 71.2% | 68.4% |
| bm25 | per step | 8 | 85.0% | 82.5% | 80.9% | 77.4% | 75.5% |
| bm25 | per step | 10 | 86.1% | 83.6% | 81.5% | 79.2% | 77.3% |
| bm25 | per step | 20 | 90.7% | 86.6% | 83.6% | 82.1% | 80.3% |
| bm25 | whole | 3 | 51.8% | 45.1% | 39.8% | 32.9% | 31.7% |
| bm25 | whole | 5 | 62.9% | 52.5% | 45.8% | 38.8% | 36.5% |
| bm25 | whole | 8 | 69.3% | 61.9% | 53.1% | 44.5% | 41.8% |
| bm25 | whole | 10 | 70.4% | 65.2% | 56.2% | 47.4% | 43.7% |
| bm25 | whole | 20 | 72.8% | 70.6% | 66.8% | 56.6% | 52.9% |
| random | per step | 3 | 22.3% | 11.7% | 6.1% | 4.0% | 3.6% |
| random | per step | 5 | 32.6% | 18.6% | 9.3% | 5.2% | 4.7% |
| random | per step | 8 | 42.4% | 28.4% | 16.6% | 7.8% | 6.5% |
| random | per step | 10 | 47.4% | 31.6% | 19.4% | 9.3% | 7.8% |
| random | per step | 20 | 71.5% | 47.5% | 32.9% | 19.4% | 16.1% |
| random | whole | 3 | 6.8% | 4.1% | 2.5% | 1.6% | 1.5% |
| random | whole | 5 | 10.6% | 5.3% | 3.4% | 2.0% | 1.5% |
| random | whole | 8 | 17.1% | 9.0% | 4.7% | 2.8% | 2.2% |
| random | whole | 10 | 21.6% | 11.4% | 5.7% | 3.4% | 3.0% |
| random | whole | 20 | 46.0% | 21.8% | 11.1% | 6.0% | 4.9% |

## Recall by factor (all 525 tools, k=8)

### Tools the request needs

| Retriever | Query | 1 (n=16) | 2-3 (n=49) | 4+ (n=25) |
|---|---|---|---|---|
| bm25 | per step | 87.5% | 79.6% | 59.7% |
| bm25 | whole | 56.2% | 44.2% | 27.9% |
| random | per step | 0.0% | 7.8% | 8.1% |
| random | whole | 6.2% | 2.0% | 0.0% |

## Paired comparisons (all 525 tools, k=8)

Difference in recall on the same queries, with a 95% bootstrap interval and a two-sided sign-flip permutation p-value.

| Comparison | Query | Difference | 95% interval | p |
|---|---|---|---|---|
| bm25 vs random | per step | +69.0 pts | +60.9 to +76.2 | <0.001 |
| bm25 vs random | whole | +39.6 pts | +32.1 to +47.3 | <0.001 |
| per step vs whole (bm25) | both | +33.7 pts | +25.8 to +41.8 | <0.001 |

Sending all 525 tool definitions costs about 97,376 tokens per request.

![2026-12-20-lexical-baselines-scale](2026-12-20-lexical-baselines-scale.png)

![2026-12-20-lexical-baselines-tradeoff](2026-12-20-lexical-baselines-tradeoff.png)
