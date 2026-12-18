"""Accuracy metrics and additive instrumentation partitions."""
from __future__ import annotations

from dataclasses import dataclass

from .types import AccessResult, Events


def ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


@dataclass(frozen=True, slots=True)
class Metrics:
    references: int = 0
    hits: int = 0
    faults: int = 0
    replacements: int = 0
    events: Events = Events()
    hit_events: Events = Events()
    fault_events: Events = Events()

    def add(self, result: AccessResult) -> Metrics:
        return Metrics(self.references + 1, self.hits + int(result.hit),
                       self.faults + int(result.fault),
                       self.replacements + int(result.victim is not None),
                       self.events + result.events,
                       self.hit_events + result.events if result.hit else self.hit_events,
                       self.fault_events + result.events if result.fault else self.fault_events)

    @property
    def fault_rate(self) -> float:
        return ratio(self.faults, self.references)

    @property
    def hit_ratio(self) -> float:
        return ratio(self.hits, self.references)

    @property
    def software_updates_per_reference(self) -> float:
        return ratio(self.events.software_metadata_updates, self.references)

    @property
    def inspections_per_fault(self) -> float:
        return ratio(self.events.victim_inspections, self.faults)

    @property
    def inspections_per_replacement(self) -> float:
        return ratio(self.events.victim_inspections, self.replacements)
