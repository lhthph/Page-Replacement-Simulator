# Suite Validation Report

The pre-experiment validation gate passed. No research batch CSV collection, statistical analysis or research conclusions were produced.

| Check | Coverage | Outcome |
| --- | --- | --- |
| Unit and regression tests | 75 tests | Passed |
| Materialized workload suite | 42 traces, all recorded seeds | Passed |
| Stepwise independent policy oracles | 1,176 runs, all seven frame counts | Passed |
| Reference outcomes, victims, frame states and event counters | 11,480,336 accesses | Passed |
| LRU resident-set inclusion | 2,460,072 adjacent-capacity observations | Passed |
| OPT full-trace lower bound | 294 trace/capacity configurations | Passed |
| LRU and OPT total-fault monotonicity | 84 curves | Passed |
| Exhaustive legal-eviction oracle on short trace windows | 558 window/capacity checks | Passed |
| Trace generation in fresh processes | 42 byte-identical artifacts, forward/reverse orders, different hash seeds | Passed |
| CLI and CSV integration | 6 workload families, 12 fresh processes, 24 independently reconciled rows | Passed |
| CSV reproducibility | 6 byte-identical CSV pairs | Passed |

## Evidence and scope

Verification time UTC: 2026-10-06T06:52:11.870775+00:00. Actual runtime: Python 3.14.7 on Linux x86_64. Target Python 3.11 grammar is checked by the unit verification script; this environment has not executed Python 3.11.

Specification SHA-256: `c4fbe277c1ee55d470aaff4957a9727a6a0d597bb2e489d10681debd36bd9eea`.

Source and test SHA-256: `699fb2079a375739e2b77c6fa86f32aa75452f6c33e4c7e017a2a39494ccb4df`.

Suite index byte SHA-256: `7ea0edf8aff7b359c991f9e45c6de5bc3eb6a69fca6a120df40c929044cc2254`.

Per-case coverage, trace hashes and integration CSV hashes are stored in `SUITE_VALIDATION.json`. These hashes identify the code and inputs that passed; changes to code, configuration or trace artifacts require rerunning the gate.

The matrix comprises 1,148 research-input checks and 28 W1 validation checks. This is a correctness pass across the full matrix; it does not execute the research export/analysis pipeline or publish comparative findings. Correctness simulation internally observes fault counts but reports coverage rather than workload performance tables.

FIFO reproduces the canonical 9/10 anomaly at three/four frames. Each run starts cold, processes warm-up without a state reset, and checks metadata/rate numerators and denominators against independently counted events. Clock bit/hand states, scan bounds and hardware-hit exclusions are verified. OPT overhead remains an offline diagnostic.

OPT uses a backward next-use oracle independent of production future-position queues. Small windows around trace beginnings, warm-up boundaries, phase changes, hot/scan transitions and trace ends are additionally checked by exhaustive search over legal evictions. Exhaustive checks on isolated windows start cold; they validate algorithm rules, not the original suffix's initial state.

Full-trace OPT bounds and full-trace LRU/OPT monotonicity are enforced. Measured suffix gaps retain their sign. FIFO/Clock monotonicity and arbitrary OPT resident-set inclusion are not asserted. Per-reference stack inclusion is checked for LRU only; deterministic OPT ties do not warrant that assertion.

Reproducibility evidence is within the recorded Python runtime. Different `PYTHONHASHSEED` values and generation orders are exercised; cross-version Python replay is not claimed. Tests improve confidence for the preregistered suite without proving correctness for all possible traces.

## Reproduction

From the extracted project root:

```bash
python scripts/verify.py --full
```

The full gate can take several minutes and prints per-trace progress. It exits nonzero on failure. `python scripts/verify.py` runs the smaller unit/regression gate only. A failing full run replaces this report with a failure record rather than retaining a stale pass.
