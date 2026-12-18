# Preregistered Workloads and Measurement Specification

## Scope

This stage implements all six workloads specified in Sections 3.1–3.2 of the supplied report, binds their materialized traces to the existing four policies, and provides explicit instrumentation and metrics modules. Workload definitions, lengths, warm-up rules, frame allocations, Zipf exponent and seed replication counts are preserved. Page labeling, sampling mechanics and RNG initialization complete details that were not specified in the report.

The canonical configuration is `osg_simulator/config/experimental_specification.json`. The generator exposes fixed workload definitions rather than parameters that could silently alter the preregistered experiment. Custom traces remain supported by the core CLI, but they are not exported as preregistered workloads.

## Workload definitions

| ID | Reference rule | Page IDs | Replications | Warm-up |
| --- | --- | --- | --- | --- |
| W1 | Exact sequence 1,2,3,4,1,2,5,1,2,3,4,5 | 1–5 | One deterministic validation trace | 0 of 12 |
| W2 | Independent uniform draws over 32 pages | 0–31 | Seeds 0–9 | 1,000 of 10,000 |
| W3 | Independent finite Zipf draws over 32 ranks, alpha 1.25 | 0–31 | Seeds 0–9 | 1,000 of 10,000 |
| W4 | Repeated ordered cycle through eight pages | 0–7 | One deterministic trace | 1,000 of 10,000 |
| W5 | Five phases of 2,000 draws, each using an eight-page finite Zipf distribution with alpha 1.25 | Phase k uses 8k–8k+7, k=0..4 | Seeds 0–9 | First 1,000 references only |
| W6 | 400 finite Zipf hot draws, alpha 1.25, followed by an ascending 16-page scan; repeat and truncate | Hot 0–5; scan 6–21 | Seeds 0–9 | First 1,000 references only |

W5 phase boundaries are `[0,2000)`, `[2000,4000)`, `[4000,6000)`, `[6000,8000)` and `[8000,10000)`. Sets are disjoint. The generator uses one continuous local RNG for the entire trace; it does not reseed or warm up again at phase changes. Policy state also persists across all phases.

W6 has a 416-reference block: 400 hot references plus the deterministic ordered scan `6,7,...,21`. A 10,000-reference trace contains 24 complete blocks and 16 additional hot references: 9,616 hot references and 384 scan references. Scan pages are reused across scan blocks; the scan set is disjoint from the hot set. There is no leading scan or trailing padding. Each retained segment is recorded using half-open reference-index bounds.

The suite has 42 traces and 410,012 total references. W1 is validation only; the research suite has 41 traces. A later main batch would have 41 traces × 7 frame allocations × 4 policies = 1,148 research runs. That batch and statistical analysis are not executed by this release. W4 supplies a single deterministic realization and must not be treated as ten independent seed observations.

## Sampling and reproducibility

Each stochastic trace creates its own `random.Random(seed)`. Generator calls do not access or modify the global RNG. W2 uses `randrange(32)`. W3, W5 and W6 use a finite categorical inverse-CDF sampler. For K pages and rank r in 1..K, the probability is:

`p(r) = r^(-1.25) / sum(j^(-1.25), j=1..K)`.

Rank one maps to the smallest page ID in the current set. The CDF uses `math.fsum` and terminates at exactly one; each draw applies `bisect_right` to `rng.random()`. This implements the finite distribution directly rather than clipping samples from an unbounded Zipf distribution. In W6, scans consume no random draws. In W5, all phases share the trace's RNG stream.

The fixed seeds 0–9 were selected in the previous core release to complete the report's requirement of ten recorded seeds. Identical seed IDs pair policy evaluations on one materialized trace; they do not imply that different workload families contain identical random references.

Every artifact contains the generator version, schema version, Python version, seed, page mapping, full parameters, segment boundaries, warm-up, validation flag, configuration hash, trace hash and page sequence. Loading checks the configuration and trace hash and replays the recorded generator/seed. A trace that does not replay under the current implementation is rejected instead of silently being relabeled. Reproducing an artifact across Python versions should use the recorded runtime; floating-point or RNG implementation changes may affect replay. The saved page sequence and hash preserve the actual experimental input.

The generator does not inspect policy names, frame allocations or simulation outcomes. All four policies receive the same trace object for a given workload/seed/capacity comparison.

## Instrumentation architecture

`Instrumentation.observe(outcome)` accepts sequential access outcomes from the common policy interface. It checks index order, the hit/victim relationship and nonnegative integer event counters. Invalid observations do not update collector state. It maintains immutable `Metrics` snapshots for total, warm-up and measured references, with separate `hit_events` and `fault_events` in each partition.

`Metrics` records references, hits, faults, replacements and all component events. `OverheadProxies.from_metrics()` derives rates from one partition. The engine's previous `Metrics` import remains available for compatibility. `compare_workload()` verifies the exported workload contract, enforces the seven preregistered frame allocations and attaches the workload metadata to each policy record.

No event definition from scheme 1.0 is changed. CSV record schema 1.1 adds hit/fault component columns and overhead applicability. Existing total counters and primary metrics retain their meaning.

## Accuracy measures

For measured reference count R, faults F and hits H:

- `fault_rate = F / R`.
- `hit_ratio = H / R`.
- `measured_gap_to_opt = F_policy - F_OPT` for the same trace, warm-up and frame count.
- `total_gap_to_opt` applies the same difference to the full cold-start trace.

The gap is a signed count difference, not the absolute value of a difference. OPT's theoretical bound is checked on the full cold-start trace. Policy-specific states at the warm-up boundary can yield a negative measured gap; this is preserved as documented in the core specification.

## Overhead proxies

Let U be software metadata events, U_hit the events generated on hits, U_fault those generated on faults, I victim inspections, E replacements and B hardware reference-bit transitions generated on hits.

| Proxy | Formula | Interpretation |
| --- | --- | --- |
| `software_updates_per_reference` | U/R | Primary software metadata proxy |
| `inspections_per_fault` | I/F | Primary victim-search proxy; free-frame faults remain in denominator |
| `inspections_per_replacement` | I/E | Diagnostic excluding free-frame faults |
| `software_updates_per_hit` | U_hit/H | Hit-path software maintenance |
| `software_updates_per_fault` | U_fault/F | Fault-path software maintenance |
| `hardware_bit_sets_per_hit` | B/H | Clock zero-to-one hit-bit transitions, excluded from software events |

The software event aggregate is the sum of FIFO enqueue/dequeue events, LRU recency update/removal events, and Clock circular-frame writes, hand advances, bit initializations and bit clears. Every component is also exported independently. One LRU recency insertion/reorder counts as one event, including an already-MRU hit. Clock hardware hit-bit transitions count zero toward software updates. Clock bit initialization for a newly loaded page and software clears during scanning are recorded separately.

FIFO and LRU count one directly selected victim on a replacement. Clock counts every scan inspection, including repeated inspection after a full revolution. OPT scans all resident candidates and records offline future-index bookkeeping. Its event counters remain diagnostics; `online_overhead_applicable=False` prevents a zero software aggregate from being interpreted as the cost of a deployable online policy.

Every zero denominator returns `0.0`, accompanied by the relevant counts. A no-observation rate is not statistical evidence of zero cost. These rates are algorithm-level proxies; no weighted composite score, CPU-cycle conversion or kernel timing claim is made.

## Verification in this stage

Ordinary unit tests check suite membership, lengths, seeds, exact cycles, phase sets, scans, truncation, empirical sampler frequencies, replay, tamper rejection, export behavior, warm-up defaults and hand-calculated proxy formulas. The pre-existing core oracle/invariant tests are retained and rerun for regression safety.

Version 1.2 additionally compares all four policies with independent stepwise oracles on every saved trace and frame allocation. It reconciles all component counters, hit/fault buckets, warm-up partitions and rate columns with oracle counts. It checks LRU stack inclusion at every reference, full-trace OPT bounds and full-trace LRU/OPT monotonicity. Small windows around workload transitions are checked against exhaustive legal-eviction search.

Fresh processes replay all 42 generated artifacts with forward/reverse generation order and different hash seeds. Six family-level CLI integration checks independently reconcile all metrics and require byte-identical CSV outputs across process repetitions. Corruption-injection unit tests confirm that wrong victims, states, events, metrics and proxy rates cause gate failures. New explicit checks remain active under Python optimization.

Empirical sampler-frequency checks use fixed test seeds and generous seven-standard-deviation tolerances around the declared categorical probabilities. They are sampler tests, not confidence intervals or research results.

Full validation evidence is recorded in `SUITE_VALIDATION.md` and `.json`. After a pass tied to the current source/configuration/input hashes, the next stage is research batch orchestration. Paired bootstrap analysis, charts and report findings remain pending.
