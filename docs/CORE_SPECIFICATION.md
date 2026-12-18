# Core Engine Specification

## Scope and source

This implementation follows Sections 3.1 and 3.2 of the supplied report `OSG_RBL_Report_ClassSE2111_Group4(2).docx`. The basic replacement rules were cross-checked against the supplied course ebook, Section 3.4.1 and Sections 3.4.3–3.4.6. The simulator isolates a single demand-reference stream with fixed, equal-size frames. It does not model dirty pages, prefetching, TLBs, I/O latency or global replacement.

Version 1.2 implements W1–W6 and the full pre-experiment validation gate in addition to the core. Small correctness fixtures remain distinct from the materialized research traces in `workloads/`. No statistical research conclusions are produced by this release. Generator and metric details are specified in `WORKLOADS_AND_METRICS.md`.

## Common policy contract

`ReplacementPolicy` defines `name`, `capacity`, `access(page, index)`, `snapshot()` and `validate()`. `access` returns `AccessResult(index, page, hit, victim, events)`. A fault is exactly `not hit`. `victim=None` means that no resident page was evicted; page ID zero is a valid page. A hit never replaces a page. A free-frame fault also has no victim.

Page IDs are nonnegative integers; booleans, floating-point values and negative IDs are rejected. Capacity is a positive integer. Access indices must start at zero and increase by one. Invalid accesses do not consume an index. OPT additionally checks that the page matches the corresponding position in its supplied trace.

Each simulation creates a fresh policy. Returned metrics, outcomes and snapshots are immutable. The optional `policy_factory(capacity, trace)` accepts another policy satisfying the same contract. Online policies require only capacity; only OPT uses future references.

## State and deterministic choices

| Policy | State | Free frames | Full-frame fault | Hit |
| --- | --- | --- | --- | --- |
| FIFO | Arrival deque, membership/slot map | Fill lowest unused slot | Remove queue head, reuse its slot, append new page | Preserve queue order |
| LRU | Page-to-node map, doubly linked list from LRU to MRU | Fill lowest unused slot, append MRU node | Remove head, reuse its slot, append new page | Unlink and append referenced node, including an MRU hit |
| Clock | Circular frame array, membership/slot map, reference bits, hand | Fill hand slot, initialize bit to one, advance hand | Inspect hand; clear set bits and advance; replace first clear-bit page; initialize bit to one; advance | Set bit using modeled hardware; hand unchanged |
| OPT | Future-position queues, membership/slot map, frame array | Fill lowest unused slot | Inspect every resident page; evict farthest next use | Consume current future position |

Clock starts at hand zero with all bits clear. Its resident ring uses ascending physical frame slots. A full replacement inspects at most `m + 1` frames: all `m` bits can be cleared, followed by a repeated inspection of the initial frame. Empty slots are not victim candidates and are not counted as victim inspections. A hand advance counts as one cyclic advance operation, including capacity one where the numeric hand value remains zero.

For OPT, a page with no future use has next-use value `N`, beyond every valid trace index. Ties are resolved by the lowest physical frame slot. The current reference is consumed before victim selection. OPT does not stop early when it finds an infinite next use; all `m` candidates are inspected, making its diagnostic count deterministic.

## Event counting convention version 1.0

Each field is an abstract algorithm event, not a count of pointer assignments, Python bytecodes or processor cycles. Shared page-table lookup and physical residency maintenance are excluded. Policy-specific ordered queues, recency list and circular frame metadata are included as follows.

| Counter | Counting rule | Included in software metadata updates |
| --- | --- | --- |
| `fifo_enqueues` | One queue append per fault | Yes |
| `fifo_dequeues` | One queue removal per replacement | Yes |
| `lru_recency_updates` | One insertion/reorder per reference, including an already-MRU reference | Yes |
| `lru_removals` | One eviction removal per replacement; hit unlinking is already part of the reorder event | Yes |
| `clock_frame_writes` | One circular policy-slot assignment per fault | Yes |
| `clock_hand_advances` | One cyclic advance after insertion/replacement and after each cleared bit | Yes |
| `clock_bit_initializations` | One reference-bit initialization to one for each newly loaded page | Yes |
| `clock_bit_clears` | One transition from one to zero in the software victim scan | Yes |
| `clock_hardware_bit_sets` | One zero-to-one transition caused by a hit; repeated hits on a set bit count zero | No |
| `opt_frame_writes` | One offline frame assignment per fault | No; offline diagnostic |
| `opt_future_consumptions` | One consumption of a preprocessed future index per reference | No; offline diagnostic |
| `victim_inspections` | FIFO/LRU: one selected resident; Clock: each scanned resident including repeated inspections; OPT: every resident candidate | No; separate read/search proxy |

FIFO and LRU report one victim inspection when they directly select a victim. This is not a claim that they perform a linear search. LRU has one recency update per reference plus an additional removal event on replacement. For Clock, insertion combines a circular policy-slot assignment, bit initialization and hand advance; these are separately reported. `software_metadata_updates` sums the “Yes” fields above. Aggregates depend on this declared granularity and should always be accompanied by component counters.

OPT preprocessing is `O(N)` and occurs before accesses. It is excluded from per-access event rates. Its overhead columns are labeled `offline_diagnostic`, and its software-update aggregate is zero by exclusion. A zero aggregate must not be interpreted as a free online implementation.

## Metrics and warm-up

The common instrumentation collector maintains three partitions: `total`, `warmup`, and `measured`. Each partition additionally separates events generated on hits and faults. For warm-up `w`, indices `[0, w)` update state and warm-up metrics; `[w, N)` update state and measured metrics. Each additive counter satisfies `total = warmup + measured` and `events = hit_events + fault_events`. No policy state is reset at the boundary. Warm-up must lie between zero and trace length, inclusive. A run with no measured references is allowed for edge-case testing and returns zero rates by convention.

For a selected partition with `R` references, `F` faults, `H` hits, `E` replacements, `U` software events and `I` victim inspections:

- Fault rate: `F / R`.
- Hit ratio: `H / R`.
- Software metadata updates per reference: `U / R`.
- Victim inspections per fault: `I / F`, including free-frame faults in the denominator, as specified by the report.
- Additional diagnostic, victim inspections per replacement: `I / E`.

Every zero denominator yields `0.0`; counts remain present so consumers can distinguish no observations from an observed zero rate. Measurement denominators and event numerators come from the same partition. Python execution time is not an accuracy or kernel-overhead metric.

## OPT bound and a warm-up qualification

For the complete trace and identical cold starts, `F_OPT <= F_online`. The engine checks this in `compare()`. LRU and OPT total fault curves are tested for nonincrease as capacity grows. Measured suffix curves are retained as observations, not subjected to the same assertions.

After warm-up, the policies do not necessarily begin the measured suffix with the same resident set. Subtracting warm-up faults from each total can therefore remove the ordering. For example:

```text
trace = [5, 2, 4, 10, 11, 3, 8, 6, 5, 4, 2, 11, 10, 8, 3]
capacity = 7
warmup = 11
```

With the documented tie rule, OPT incurs one fault in the measured suffix and FIFO incurs zero. The measured FIFO gap is `-1`; the full-trace OPT bound still holds. This behavior has a regression test. The measured gap is a signed difference, even though the report calls the metric an “absolute gap”; it is not an absolute-value transformation.

For consistency, the final report should state: “The optimal bound and monotonicity checks apply to complete cold-start traces. Post-warm-up gaps are signed comparisons between policy-specific states at the measurement boundary and are not guaranteed to be nonnegative.” This release does not modify the submitted DOCX. The specified 1,000-reference warm-up is preserved.

## Complexity

| Policy | Hit | Fault with replacement | Policy memory |
| --- | --- | --- | --- |
| FIFO | Expected O(1) | Expected O(1) | O(m) |
| LRU | Expected O(1) | Expected O(1) | O(m) |
| Clock | Expected O(1) | O(m), at most m+1 inspected candidates | O(m) |
| OPT | Expected O(1) after preprocessing | O(m) | O(N + m) |

Hash-map operations have expected constant cost. The common engine materializes an O(N) trace so every policy receives identical input. Optional step capture adds O(Nm) snapshot storage. Debug invariant validation is additional diagnostic work and is excluded from policy event counters.

## Reproducibility and release gate

Trace hashes use SHA-256 over the compact JSON representation of the materialized integer array. CLI CSV rows carry config ID, workload ID, seed, policy, capacity, warm-up, trace hash and event-scheme version. A new output path is required; the CLI never overwrites an existing CSV. This prevents accidental replacement, but is not filesystem-enforced archival immutability.

The release gate consists of the full unittest suite and the quick `validate` command. Independent tests cover all 1,093 strings of length zero through six over three page IDs: OPT is compared with exhaustive legal-eviction search for four capacities; all online policies are compared with independent timestamp/second-chance implementations for three capacities. Seeded tests additionally cover every specified frame count, OPT total lower bounds, monotonic LRU/OPT total curves, per-step state integrity, Clock scan termination and LRU stack inclusion.

Version 1.2 adds independent stepwise oracles and invariants for all 42 traces, all seven frame allocations and all four policies. A streaming observer checks states without storing all snapshots. Independent reference representations use timestamps for FIFO/LRU, a rotating queue for Clock and a backward next-use table for OPT. Short windows are additionally verified by exhaustive eviction search. Fresh-process generator and CLI/CSV replay are also checked. Full coverage and hashes are recorded in `SUITE_VALIDATION.md` and `.json`.

Production batch orchestration, bootstrap intervals and research figures remain outside this stage. The pre-existing core oracle and invariant checks are retained and rerun as regression tests.
