# Workload and Measurement Verification Report

Version 1.2 passed all 75 unittest tests and the report-based quick validation gate.

- Verification time UTC: 2026-10-06T06:52:48.364311+00:00.
- Actual runtime: Python 3.14.7 on Linux x86_64.
- Target runtime: Python 3.11 or later; all 31 Python source files parse under Python 3.11 grammar.
- Python 3.11 execution was not available in the verification environment. Grammar checking is not a substitute for running the suite on that interpreter.
- External runtime dependencies: none; tests use standard-library unittest.
- Detailed test output: `test_output.txt` in this directory.

## Tests and independent evidence

The new workload tests verify all 42 artifacts, length and warm-up contracts, seeds, finite uniform/Zipf sampling frequencies, the exact W4 cycle, W5 disjoint phase sets, and W6's 24 scans plus final 16 hot references. Replay, altered-artifact rejection, local RNG isolation and output overwrite rejection also pass.

New instrumentation and metric tests compare component counters and derived proxies with hand-calculated values, verify hit/fault buckets and warm-up partitions, and check zero-denominator behavior. CLI checks exercise generate, generate-suite and simulation from an exported artifact. Integration smoke checks feed W2/W3/W5/W6 at seed zero into all four policies at six frames. W1 and W4 are also exercised through the workload-aware pipeline.

The older oracle/invariant checks below are retained from the core release. Version 1.2 adds a separate suite-wide framework; its full-matrix evidence is recorded in `SUITE_VALIDATION.md` and `SUITE_VALIDATION.json` after `python scripts/verify.py --full`. A unit-gate pass alone does not establish a full-suite pass.

The suite covers policy outcomes, deterministic victim rules, LRU list links, Clock hand and bit transitions, exact event totals, warm-up accounting, invalid inputs, immutable snapshots, independent run state, common-interface extension, CSV metadata and rejection of output overwrite.

Independent exhaustive checks evaluate all 1,093 strings over three page IDs with lengths zero through six. OPT is verified against a search over all legal eviction choices at capacities 1–4 (4,372 cases). FIFO, LRU and Clock are verified step by step against independent timestamp and rotating second-chance oracles at capacities 1–3 (9,837 cases).

Thirty fixed test seeds supply additional 100-reference traces over 20 pages at every experimental frame count. The checks compare online outcomes with independent oracles, verify the OPT bound on full traces, verify nonincreasing LRU/OPT total faults, and inspect state and event invariants. A separate check verifies LRU resident-set inclusion at each reference across capacities 1–18.

A fixed 10,000-reference cyclic fixture verifies 1,000 warm-up plus 9,000 measured references for all four policies at all seven specified frame allocations. This is a correctness fixture, not a workload-generator implementation or an experimental result.

FIFO reproduces the canonical anomaly: 9 faults at three frames and 10 faults at four frames. Known counts for the same trace are OPT 7/6, LRU 10/8 and Clock 9/10 at capacities three/four respectively.

The signed post-warm-up gap regression verifies a case where FIFO has zero measured faults and OPT has one, while OPT still satisfies the full-trace lower bound. Negative measured gaps are retained without clamping.

## Quick validation output

```json
{
  "OPT_one_page": true,
  "OPT_compulsory": true,
  "FIFO_one_page": true,
  "FIFO_compulsory": true,
  "LRU_one_page": true,
  "LRU_compulsory": true,
  "CLOCK_one_page": true,
  "CLOCK_compulsory": true,
  "FIFO_Belady_3": true,
  "FIFO_Belady_4": true,
  "OPT_lower_bound": true,
  "OPT_monotonic": true,
  "LRU_monotonic": true
}
```

## Reproduction

Run from the project root:

```bash
python scripts/verify.py
```

Tests establish correctness for covered fixtures; they do not prove correctness for every possible trace. The full-suite gate is separate. The main research batch, seed-paired statistical analysis and empirical conclusions remain for later stages.
