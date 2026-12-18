# OSG202 Page Replacement Simulator

A deterministic, trace-driven page replacement simulator implementing **OPT (Belady's MIN)**, **FIFO**, **LRU**, and **Clock** with cycle-free algorithm-level instrumentation, preregistered workloads (**W1–W6**), and an independent verification gate.

This repository implements the experimental specification from Sections 3.1–3.2 of `OSG_RBL_Report_ClassSE2111_Group4(2).docx` (core simulator v1.2.0), together with the materialized 42-trace suite in `workloads/` and the Stage 3 experimental outputs and bootstrap analysis in `results_stage3/`.

---

## Key Features

- **Four Replacement Policies:** Exact `OPT`, `FIFO`, `LRU`, and `CLOCK` implementations sharing a unified `ReplacementPolicy` protocol and immutable outcomes/snapshots.
- **Zero External Runtime Dependencies:** Built entirely on the Python **3.11+** standard library.
- **Preregistered Workloads (`W1`–`W6`):** Canonical configuration in [`osg_simulator/config/experimental_specification.json`](osg_simulator/config/experimental_specification.json), local `random.Random(seed)` isolation, SHA-256 trace verification, and replay checks.
- **Fine-Grained Instrumentation:** Splits metrics into `total`, `warmup`, and `measured` partitions, separates hit-path vs. fault-path event counters, and derives explicit overhead proxies (`OverheadProxies`) without conflating hardware bit sets or offline OPT bookkeeping with online software updates.
- **Independent Verification Gate:** 75 unit/oracle tests plus a full-suite validation framework checking 1,176 runs (11,480,336 reference observations) step-by-step against independent reference oracles.

---

## Quick Start

Requires **Python 3.11 or later** with no external dependencies for the core simulator and test suite. Run all commands from the repository root:

```bash
# Run unit, oracle, CLI, and workload tests (75 tests)
python -m unittest discover -s tests -v

# Run quick sanity validation gate
python -m osg_simulator validate

# Run full validation gate (unit tests + 42-trace matrix + fresh-process replay)
python scripts/verify.py --full

# Compare all four policies on the Belady trace
python -m osg_simulator run examples/belady.json --frames 3
python -m osg_simulator run examples/belady.json --frames 4 --workload-id W1 --output w1_m4.csv

# Materialize workloads and run on a preregistered artifact
python -m osg_simulator generate --workload W3 --seed 0 --output my_w3_seed0.json
python -m osg_simulator generate-suite --output my_workloads
python -m osg_simulator run workloads/W3_seed_00.json --frames 8 --output w3_seed0_m8.csv
```

### CLI Notes

- The `run` subcommand accepts either a raw JSON array of nonnegative integer page IDs or an exported workload artifact.
- For exported artifacts, the CLI automatically loads `seed` and `warmup` from metadata, verifies the SHA-256 trace hash and generator replay, and rejects attempts to override preregistered parameters.
- Output CSVs include all four policies, configuration metadata, `seed`, `trace_sha256`, `total`/`warmup`/`measured` metric partitions, hit/fault event breakdowns, and overhead proxies.
- Existing output paths are never overwritten (`x` exclusive creation mode). No package installation is required to run from the project root.

---

## Python API Usage

```python
from osg_simulator import Simulator, compare

trace = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]
results = compare(trace, capacity=3, warmup=0)
for result in results:
    print(result.policy, result.measured.faults, result.measured.fault_rate)

debug = Simulator().run(
    trace, 3, "CLOCK", capture_steps=True, check_invariants=True
)
for step in debug.steps:
    print(step.outcome, step.state)
```

Using preregistered workloads and structured CSV-ready records:

```python
from osg_simulator import generate_w3, compare_workload

workload = generate_w3(seed=0)
rows = compare_workload(workload, capacity=8)
for row in rows:
    print(
        row["policy"],
        row["measured_fault_rate"],
        row["measured_software_updates_per_hit"],
    )
```

- `compare` materializes any iterator once and instantiates a fresh policy per run.
- During `warmup`, policy state updates normally; only accesses at index `>= warmup` contribute to `measured` metrics.
- `OPTPolicy` preprocesses the complete trace, including the suffix after warm-up.
- `capture_steps` and `check_invariants` are optional debugging aids.

---

## Project Structure

| Path | Description |
| --- | --- |
| `osg_simulator/__init__.py` | Public API exports (`v1.2.0`) |
| `osg_simulator/__main__.py` | CLI entry point (`validate`, `generate`, `generate-suite`, `run`) |
| `osg_simulator/policy.py` | `ReplacementPolicy` protocol, `BasePolicy`, and input contracts |
| `osg_simulator/types.py` | Immutable `AccessResult`, `Events`, and `PolicyState` snapshots |
| `osg_simulator/engine.py` | `Simulator`, warm-up accounting, `SimulationResult`, and `compare()` |
| `osg_simulator/workloads.py` | Generators `W1`–`W6`, seed replay, and artifact export/import |
| `osg_simulator/instrumentation.py` | Shared collector partitioning `total`, `warmup`, and `measured` |
| `osg_simulator/metrics.py` | Faults, hits, replacements, rates, and hit/fault event buckets |
| `osg_simulator/overhead.py` | `OverheadProxies` with explicit numerators and denominators |
| `osg_simulator/experiment.py` | `compare_workload()` binding trace metadata to four-policy records |
| `osg_simulator/policies/fifo.py` | `FIFOPolicy`: arrival queue and slot map |
| `osg_simulator/policies/lru.py` | `LRUPolicy`: page-to-node map and doubly linked recency list |
| `osg_simulator/policies/clock.py` | `ClockPolicy`: circular frame ring, reference bits, and clock hand |
| `osg_simulator/policies/opt.py` | `OPTPolicy`: future-position queues and Belady MIN victim selection |
| `osg_simulator/validation.py` | Quick release gate (`validate_core()`) |
| `osg_simulator/verification/` | Independent policy oracles, invariants, and reproducibility checks |
| `osg_simulator/config/experimental_specification.json` | Canonical preregistered experimental specification |
| `tests/` | Unit, exhaustive, oracle, CLI, metrics, and workload test suite |
| `scripts/verify.py` | Unit/regression runner (`--full` delegates to `validate_suite.py`) |
| `scripts/validate_suite.py` | Full 42-trace matrix and integration validation gate |
| `scripts/replay_manifest.py` | Independent-process trace generator replay check |
| `examples/belady.json` | Canonical 12-reference Belady anomaly trace |
| `workloads/` | 42 materialized trace JSON artifacts and `index.json` |
| `docs/` | Specifications, test reports, and suite validation evidence |
| `results_stage3/` | Stage 3 batch CSVs (`batch_A`, `batch_B`), bootstrap tables, and figures |

---

## Experimental Specification & Conventions

### Workloads (`W1`–`W6`) and Frame Allocations

Frame allocations: `{2, 3, 4, 6, 8, 12, 16}`.

| ID | Description | Length | Warm-up | Replications |
| --- | --- | --- | --- | --- |
| `W1` | Belady validation sequence (`1..5`), `validation_only=True` | 12 | 0 | Deterministic |
| `W2` | Uniform random draws over 32 pages (`randrange(32)`) | 10,000 | 1,000 | Seeds `0..9` |
| `W3` | Finite Zipf (`alpha = 1.25`) over 32 pages | 10,000 | 1,000 | Seeds `0..9` |
| `W4` | Deterministic 8-page cyclic scan (`0..7`) | 10,000 | 1,000 | Deterministic |
| `W5` | 5 disjoint phases of 2,000 draws each (8-page Zipf, `alpha = 1.25`) | 10,000 | 1,000 | Seeds `0..9` |
| `W6` | Alternating 400 hot Zipf draws (`0..5`) + 16-page scan (`6..21`), truncated | 10,000 | 1,000 | Seeds `0..9` |

- Each stochastic trace uses an isolated `random.Random(seed)` instance.
- Zipf sampling uses a finite categorical inverse CDF with weights `rank ** (-1.25)`.
- The 42 materialized artifacts consist of **1 validation trace** (`W1`) and **41 research traces** (`W2`–`W6`). `W1` is flagged `validation_only=True` to exclude it from statistical comparisons; `W4` is a single deterministic realization and is not replicated as 10 stochastic seeds.
- Trace generation is completely independent of policy and frame count.

### Instrumentation & Overhead Conventions

- Abstract algorithm-level event counts must not be interpreted as raw CPU cycles.
- **Clock hit bit transitions** (`clock_hardware_bit_sets`) are tracked separately and excluded from `software_metadata_updates`.
- **OPT overhead** is marked `online_overhead_applicable=False` (`offline_diagnostic`) and must not be used to rank online algorithms.
- Event counters are partitioned by hit vs. fault (`software_updates_per_hit`, `software_updates_per_fault`), while `inspections_per_fault` retains free-frame faults in the denominator.
- Event counting scheme `1.0` is preserved; CSV record schema `1.1` adds hit/fault event breakdowns and applicability flags.

### Note on OPT Lower Bound After Warm-up

The theoretical OPT fault lower bound and LRU/OPT monotonicity apply to **complete cold-start traces** (`total_faults`). Because policies may hold different resident sets at the warm-up boundary, `measured_gap_to_opt = measured_faults - OPT.measured_faults` is a signed difference and can be negative in post-warm-up suffixes. The engine preserves the signed `measured_gap_to_opt` alongside `total_gap_to_opt`. See [`docs/CORE_SPECIFICATION.md`](docs/CORE_SPECIFICATION.md) for a concrete counterexample and reporting guidance.

---

## Verification & Validation Gates

- **Quick & Unit Gate:**
  ```bash
  python scripts/verify.py
  ```
  Runs all 75 `unittest` checks, runs `osg_simulator validate`, checks Python 3.11 AST compatibility across all 31 `.py` files, and updates [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md) and [`docs/test_output.txt`](docs/test_output.txt).

- **Full Suite Gate:**
  ```bash
  python scripts/verify.py --full
  ```
  Runs the unit gate followed by **42 traces × 7 frame counts × 4 policies = 1,176 simulation runs** (**11,480,336 reference observations**). Independent step-by-step oracles verify every hit/fault decision, evicted victim, physical frame layout, policy order, Clock bits/hand position, event counter, derived proxy, LRU stack inclusion, OPT full-trace lower bound, LRU/OPT monotonicity, exhaustive short-window evictions, and CLI-to-CSV byte reproducibility across different `PYTHONHASHSEED` values. Results are recorded in [`docs/SUITE_VALIDATION.md`](docs/SUITE_VALIDATION.md) and [`docs/SUITE_VALIDATION.json`](docs/SUITE_VALIDATION.json).

  > **Note:** Exact artifact byte-replay checks embed `platform.python_version()` in the serialized JSON metadata; cross-patch Python replay is not claimed.

---

## Stage 3 Experimental Outputs (`results_stage3/`)

The `results_stage3/` directory contains the outputs from running the 41 research traces across all 7 frame allocations (1,148 rows):

- `smoke_W3_seed00_m8.csv`: Single-configuration smoke output (`W3`, seed `0`, `frames=8`).
- `batch_A/` and `batch_B/`: 287 per-run CSV/log pairs each (byte-identical across batches A and B).
- `raw_results_A.csv`: Consolidated 1,148-row raw dataset.
- `analysis/analysis_ready.csv`: Analysis-ready dataset (undefined `0/0` ratios on `W4` encoded as empty/`NaN` cells).
- `analysis/tables/`: Paired-seed bootstrap (`10,000` resamples, `bootstrap_seed=2026`, 95% percentile CIs) summary and difference tables (`summary_statistics.csv`, `paired_fault_rate_by_seed.csv`, `paired_fault_rate_differences.csv`, and manifest JSONs).
- `analysis/figures/`: Publication figures (`.pdf` and `.png`) for fault rate, gap to OPT, metadata updates, hit-path updates, paired fault rate, and victim inspections.

For deeper technical details, refer to [`docs/CORE_SPECIFICATION.md`](docs/CORE_SPECIFICATION.md) and [`docs/WORKLOADS_AND_METRICS.md`](docs/WORKLOADS_AND_METRICS.md).
