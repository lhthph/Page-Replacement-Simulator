"""Full suite correctness gate, without producing research batch statistics."""
from __future__ import annotations

from dataclasses import fields
from pathlib import Path
import json

from ..engine import POLICIES, Simulator
from ..types import Events
from ..workloads import (generate_suite, load_specification, specification_hash,
                         workload_from_dict)
from .checks import StepChecker, require, scalar_equal
from .oracles import EVENT_NAMES, minimum_faults


def load_suite(directory: Path) -> tuple:
    index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
    expected = generate_suite()
    scalar_equal(index["trace_count"], 42, "suite trace count")
    scalar_equal(index["reference_count"], 410012, "suite reference count")
    scalar_equal(index["specification_sha256"], specification_hash(), "suite configuration hash")
    entries = index["traces"]
    scalar_equal(len(entries), 42, "suite index entries")
    filenames = [entry["filename"] for entry in entries]
    scalar_equal(filenames, [t.filename for t in expected], "suite membership and order")
    scalar_equal(set(p.name for p in directory.glob("W*.json")), set(filenames), "suite files")
    traces = []
    for entry, template in zip(entries, expected):
        payload = json.loads((directory / entry["filename"]).read_text(encoding="utf-8"))
        trace = workload_from_dict(payload)
        scalar_equal(trace.pages, template.pages, f"{trace.filename} replay")
        scalar_equal(entry, {k: v for k, v in trace.to_dict().items() if k != "pages"}
                     | {"filename": trace.filename}, f"{trace.filename} index metadata")
        traces.append(trace)
    return tuple(traces)


def validate_short_windows(trace) -> int:
    if trace.workload_id == "W1":
        starts = [0, 4]
    elif trace.workload_id == "W5":
        starts = [0, 996, 1996, 3996, 7996]
    elif trace.workload_id == "W6":
        starts = [0, 396, 412, 996, 9984]
    else:
        starts = [0, 996, 4996, 9992]
    checks = 0
    for start in starts:
        window = trace.pages[start:start + 8]
        for capacity in (1, 2, 3):
            actual = Simulator().run(window, capacity, "OPT").total.faults
            scalar_equal(actual, minimum_faults(window, capacity),
                         f"{trace.filename} exhaustive window start={start}, capacity={capacity}")
            checks += 1
    return checks


def validate_suite(directory: Path, progress=None) -> dict:
    scalar_equal(tuple(f.name for f in fields(Events)), EVENT_NAMES, "event schema")
    traces = load_suite(directory)
    capacities = load_specification()["frame_counts"]
    cases = []
    reference_checks = stack_checks = window_checks = 0
    for ordinal, trace in enumerate(traces, 1):
        if progress:
            progress(f"[{ordinal}/42] checking {trace.filename}")
        curves = {policy: [] for policy in POLICIES}
        previous_lru_masks = None
        for capacity in capacities:
            results = {}
            for policy in POLICIES:
                label = f"{trace.filename} capacity={capacity} policy={policy}"
                checker = StepChecker(trace.pages, capacity, policy, trace.warmup, label,
                                      previous_lru_masks if policy == "LRU" else None)
                result = Simulator().run(trace.pages, capacity, policy, warmup=trace.warmup,
                                         check_invariants=True, step_observer=checker.observe)
                checker.finish(result)
                reference_checks += checker.index
                results[policy] = result
                curves[policy].append(result.total.faults)
                if policy == "LRU":
                    if previous_lru_masks is not None:
                        stack_checks += checker.index
                    previous_lru_masks = checker.lru_masks
                cases.append({"workload_id": trace.workload_id, "seed": trace.seed,
                              "policy": policy, "frames": capacity,
                              "trace_sha256": trace.trace_sha256,
                              "checked_references": checker.index, "status": "passed"})
            opt = results["OPT"]
            require(all(opt.total.faults <= r.total.faults for r in results.values()),
                    f"{trace.filename} capacity={capacity}: OPT full-trace bound failed")
            for result in results.values():
                row = result.record(opt=opt)
                scalar_equal(row["total_gap_to_opt"], result.total.faults - opt.total.faults,
                             f"{trace.filename} total OPT gap")
                scalar_equal(row["measured_gap_to_opt"], result.measured.faults - opt.measured.faults,
                             f"{trace.filename} signed measured OPT gap")
            if trace.workload_id == "W1" and capacity in (3, 4):
                scalar_equal(results["FIFO"].total.faults, {3: 9, 4: 10}[capacity], "FIFO Belady anomaly")
        for policy in ("OPT", "LRU"):
            require(all(a >= b for a, b in zip(curves[policy], curves[policy][1:])),
                    f"{trace.filename} {policy}: full-trace monotonicity failed")
        window_checks += validate_short_windows(trace)
        if progress:
            progress(f"[{ordinal}/42] passed {trace.filename}; {len(cases)} policy runs checked")
    scalar_equal(len(cases), 1176, "complete matrix case coverage")
    scalar_equal(reference_checks, 11480336, "complete reference coverage")
    return {"status": "passed", "trace_count": len(traces),
            "frame_counts": capacities, "policy_run_checks": len(cases),
            "reference_checks": reference_checks, "lru_stack_inclusion_checks": stack_checks,
            "exhaustive_short_window_checks": window_checks,
            "opt_lower_bound_checks": len(traces) * len(capacities),
            "monotonic_curve_checks": len(traces) * 2,
            "cases": cases}
