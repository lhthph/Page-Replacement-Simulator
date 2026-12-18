"""Shared trace execution, warm-up accounting and comparison metrics."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
import hashlib
import json

from .policy import ReplacementPolicy, nonnegative_int, positive_capacity
from .policies import ClockPolicy, FIFOPolicy, LRUPolicy, OPTPolicy
from .types import AccessResult, PolicyState
from .metrics import Metrics
from .instrumentation import Instrumentation
from .overhead import OverheadProxies

POLICIES = ("OPT", "FIFO", "LRU", "CLOCK")
EVENT_SCHEME_VERSION = "1.0"
PolicyFactory = Callable[[int, tuple[int, ...]], ReplacementPolicy]
StepObserver = Callable[[AccessResult, PolicyState], None]


def create_policy(name: str, capacity: int, trace: tuple[int, ...]) -> ReplacementPolicy:
    if not isinstance(name, str) or name.upper() not in POLICIES:
        raise ValueError(f"policy must be one of {POLICIES}")
    name = name.upper()
    if name == "OPT":
        return OPTPolicy(capacity, trace)
    return {"FIFO": FIFOPolicy, "LRU": LRUPolicy, "CLOCK": ClockPolicy}[name](capacity)


@dataclass(frozen=True, slots=True)
class Step:
    outcome: AccessResult
    measured: bool
    state: PolicyState


@dataclass(frozen=True, slots=True)
class SimulationResult:
    policy: str
    capacity: int
    warmup_references: int
    trace_sha256: str
    total: Metrics
    warmup: Metrics
    measured: Metrics
    final_state: PolicyState
    steps: tuple[Step, ...] = ()

    def record(self, *, workload_id: str = "manual", seed: int | None = None,
               config_id: str = "manual", opt: SimulationResult | None = None) -> dict:
        row = {"config_id": config_id, "workload_id": workload_id, "seed": seed,
               "policy": self.policy, "frames": self.capacity,
               "warmup_references": self.warmup_references,
               "trace_sha256": self.trace_sha256,
               "event_scheme_version": EVENT_SCHEME_VERSION,
               "record_schema_version": "1.1",
               "online_overhead_applicable": self.policy != "OPT",
               "overhead_interpretation": ("offline_diagnostic" if self.policy == "OPT"
                                           else "online_algorithm_events")}
        for prefix, metric in (("total", self.total), ("warmup", self.warmup),
                               ("measured", self.measured)):
            row.update({f"{prefix}_{key}": value for key, value in
                        asdict(metric).items() if key not in ("events", "hit_events", "fault_events")})
            row.update({f"{prefix}_{key}": value for key, value in asdict(metric.events).items()})
            for path, events in (("hit", metric.hit_events), ("fault", metric.fault_events)):
                row.update({f"{prefix}_{path}_{key}": value for key, value in asdict(events).items()})
            row.update({f"{prefix}_fault_rate": metric.fault_rate,
                        f"{prefix}_hit_ratio": metric.hit_ratio})
            row.update({f"{prefix}_{key}": value for key, value in
                        OverheadProxies.from_metrics(metric).record().items()})
        if opt is not None:
            if (opt.policy != "OPT" or opt.capacity != self.capacity
                    or opt.trace_sha256 != self.trace_sha256
                    or opt.warmup_references != self.warmup_references):
                raise ValueError("OPT baseline must have identical trace, capacity and warmup")
            row["total_gap_to_opt"] = self.total.faults - opt.total.faults
            row["measured_gap_to_opt"] = self.measured.faults - opt.measured.faults
        return row


class Simulator:
    """Each run creates fresh policy state; no carryover between configurations."""

    def run(self, trace: Iterable[int], capacity: int, policy: str = "FIFO", *,
            warmup: int = 0, capture_steps: bool = False, check_invariants: bool = False,
            policy_factory: PolicyFactory | None = None,
            step_observer: StepObserver | None = None) -> SimulationResult:
        positive_capacity(capacity)
        nonnegative_int(warmup, "warmup")
        pages = tuple(trace)
        for page in pages:
            nonnegative_int(page, "page")
        if warmup > len(pages):
            raise ValueError("warmup cannot exceed trace length")
        instance = (policy_factory(capacity, pages) if policy_factory is not None
                    else create_policy(policy, capacity, pages))
        if instance.capacity != capacity:
            raise ValueError("factory returned a policy with the wrong capacity")
        instrumentation = Instrumentation(warmup)
        steps = []
        for index, page in enumerate(pages):
            outcome = instance.access(page, index)
            if outcome.index != index or outcome.page != page:
                raise AssertionError("policy violated access outcome contract")
            instrumentation.observe(outcome)
            if check_invariants:
                instance.validate()
            if capture_steps or step_observer is not None:
                state = instance.snapshot()
                if step_observer is not None:
                    step_observer(outcome, state)
                if capture_steps:
                    steps.append(Step(outcome, index >= warmup, state))
        instance.validate()
        digest = hashlib.sha256(json.dumps(pages, separators=(",", ":")).encode()).hexdigest()
        return SimulationResult(instance.name, capacity, warmup, digest,
                                instrumentation.total, instrumentation.warmup,
                                instrumentation.measured, instance.snapshot(), tuple(steps))


def compare(trace: Iterable[int], capacity: int, *, warmup: int = 0,
            capture_steps: bool = False, check_invariants: bool = False
            ) -> tuple[SimulationResult, ...]:
    pages = tuple(trace)  # Materialize one-shot iterables once for all four policies.
    simulator = Simulator()
    results = tuple(simulator.run(pages, capacity, name, warmup=warmup,
                    capture_steps=capture_steps, check_invariants=check_invariants)
                    for name in POLICIES)
    # The theoretical lower bound applies to the complete cold-start trace.
    if any(r.total.faults < results[0].total.faults for r in results[1:]):
        raise AssertionError("OPT total fault lower bound violated")
    return results
