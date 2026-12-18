"""Per-reference comparison and independent instrumentation reconciliation."""
from __future__ import annotations

from .oracles import EVENT_NAMES, SOFTWARE_NAMES, reference_steps


class ValidationError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    # These checks remain active under python -O.
    if not condition:
        raise ValidationError(message)


def empty_bucket() -> dict:
    return {"references": 0, "hits": 0, "faults": 0, "replacements": 0,
            "events": dict.fromkeys(EVENT_NAMES, 0),
            "hit_events": dict.fromkeys(EVENT_NAMES, 0),
            "fault_events": dict.fromkeys(EVENT_NAMES, 0)}


def accumulate(bucket: dict, expected) -> None:
    bucket["references"] += 1
    bucket["hits"] += int(expected.hit)
    bucket["faults"] += int(not expected.hit)
    bucket["replacements"] += int(expected.victim is not None)
    path = "hit_events" if expected.hit else "fault_events"
    for key, value in expected.events.items():
        bucket["events"][key] += value
        bucket[path][key] += value


def scalar_equal(actual, expected, context: str) -> None:
    require(actual == expected, f"{context}: expected {expected!r}, got {actual!r}")


class StepChecker:
    def __init__(self, trace: tuple[int, ...], capacity: int, policy: str, warmup: int,
                 label: str = "", previous_lru_masks: list[int] | None = None):
        self.trace, self.capacity, self.policy, self.warmup = trace, capacity, policy, warmup
        self.label = label or policy
        self.oracle = iter(reference_steps(trace, capacity, policy))
        self.index = 0
        self.previous_residents = frozenset()
        self.previous_lru_masks = previous_lru_masks
        self.lru_masks = [] if policy == "LRU" else None
        self.buckets = {name: empty_bucket() for name in ("total", "warmup", "measured")}

    def observe(self, outcome, state) -> None:
        index = self.index
        context = f"{self.label} reference {index}"
        require(index < len(self.trace), f"{context}: unexpected extra access")
        expected = next(self.oracle)
        scalar_equal(outcome.index, index, f"{context} index")
        scalar_equal(outcome.page, self.trace[index], f"{context} page")
        scalar_equal(outcome.hit, expected.hit, f"{context} hit/fault")
        scalar_equal(outcome.victim, expected.victim, f"{context} victim")
        for name, actual, reference in (
            ("frames", state.frames, expected.frames), ("order", state.order, expected.order),
            ("bits", state.reference_bits, expected.bits), ("hand", state.hand, expected.hand)):
            scalar_equal(actual, reference, f"{context} {name}")
        for name in EVENT_NAMES:
            value = getattr(outcome.events, name)
            require(type(value) is int and value >= 0, f"{context}: invalid event {name}")
            scalar_equal(value, expected.events.get(name, 0), f"{context} event {name}")
        residents = frozenset(p for p in state.frames if p is not None)
        require(len(state.frames) == self.capacity, f"{context}: wrong frame length")
        require(sum(p is not None for p in state.frames) == len(residents),
                f"{context}: duplicate resident")
        require(outcome.page in residents, f"{context}: requested page not resident")
        if outcome.hit:
            require(outcome.page in self.previous_residents and outcome.victim is None,
                    f"{context}: hit/victim invariant")
            scalar_equal(residents, self.previous_residents, f"{context} hit residency")
        elif outcome.victim is None:
            require(len(self.previous_residents) < self.capacity, f"{context}: full fault without victim")
            scalar_equal(residents, self.previous_residents | {outcome.page}, f"{context} free insertion")
        else:
            require(outcome.victim in self.previous_residents, f"{context}: nonresident victim")
            scalar_equal(residents, (self.previous_residents - {outcome.victim}) | {outcome.page},
                         f"{context} replacement residency")
        if self.policy == "CLOCK":
            require(0 <= state.hand < self.capacity, f"{context}: hand out of range")
            require(outcome.events.victim_inspections <= self.capacity + 1,
                    f"{context}: Clock scan bound")
            if outcome.hit:
                require(outcome.events.software_metadata_updates == 0,
                        f"{context}: Clock hardware hit counted as software")
        if self.policy == "LRU":
            mask = sum(1 << page for page in residents)
            if self.previous_lru_masks is not None:
                require(self.previous_lru_masks[index] & ~mask == 0,
                        f"{context}: LRU stack inclusion failed")
            self.lru_masks.append(mask)
        accumulate(self.buckets["total"], expected)
        accumulate(self.buckets["warmup" if index < self.warmup else "measured"], expected)
        self.previous_residents = residents
        self.index += 1

    def finish(self, result) -> None:
        scalar_equal(self.index, len(self.trace), f"{self.label} checked references")
        for name, bucket in self.buckets.items():
            metric = getattr(result, name)
            for key in ("references", "hits", "faults", "replacements"):
                scalar_equal(getattr(metric, key), bucket[key], f"{self.label} {name}.{key}")
            for path in ("events", "hit_events", "fault_events"):
                for event in EVENT_NAMES:
                    scalar_equal(getattr(getattr(metric, path), event), bucket[path][event],
                                 f"{self.label} {name}.{path}.{event}")
            require(metric.hits + metric.faults == metric.references,
                    f"{self.label} {name}: accuracy conservation")
            require(metric.events == metric.hit_events + metric.fault_events,
                    f"{self.label} {name}: hit/fault event conservation")
        for key in ("references", "hits", "faults", "replacements"):
            scalar_equal(getattr(result.total, key),
                         getattr(result.warmup, key) + getattr(result.measured, key),
                         f"{self.label} warmup partition {key}")
        for path in ("events", "hit_events", "fault_events"):
            scalar_equal(getattr(result.total, path),
                         getattr(result.warmup, path) + getattr(result.measured, path),
                         f"{self.label} warmup event partition {path}")
        check_record(result.record(), self.buckets, self.label)


def check_record(row: dict, buckets: dict, label: str) -> None:
    """Check every metric/proxy column using independent integer arithmetic."""
    for phase, bucket in buckets.items():
        def eq(suffix, value):
            scalar_equal(row[f"{phase}_{suffix}"], value, f"{label} CSV {phase}_{suffix}")

        def divide(value, denominator):
            return value / denominator if denominator else 0.0

        for key in ("references", "hits", "faults", "replacements"):
            eq(key, bucket[key])
        for event in EVENT_NAMES:
            eq(event, bucket["events"][event])
            eq(f"hit_{event}", bucket["hit_events"][event])
            eq(f"fault_{event}", bucket["fault_events"][event])
        updates = sum(bucket["events"][e] for e in SOFTWARE_NAMES)
        hit_updates = sum(bucket["hit_events"][e] for e in SOFTWARE_NAMES)
        fault_updates = sum(bucket["fault_events"][e] for e in SOFTWARE_NAMES)
        inspections = bucket["events"]["victim_inspections"]
        eq("fault_rate", divide(bucket["faults"], bucket["references"]))
        eq("hit_ratio", divide(bucket["hits"], bucket["references"]))
        eq("software_metadata_updates", updates)
        eq("hit_software_metadata_updates", hit_updates)
        eq("fault_software_metadata_updates", fault_updates)
        eq("software_updates_per_reference", divide(updates, bucket["references"]))
        eq("software_updates_per_hit", divide(hit_updates, bucket["hits"]))
        eq("software_updates_per_fault", divide(fault_updates, bucket["faults"]))
        eq("inspections_per_fault", divide(inspections, bucket["faults"]))
        eq("inspections_per_replacement", divide(inspections, bucket["replacements"]))
        eq("hardware_bit_sets_per_hit",
           divide(bucket["hit_events"]["clock_hardware_bit_sets"], bucket["hits"]))
