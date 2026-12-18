"""Explicit event-based overhead proxies, without CPU-cycle conversion."""
from dataclasses import asdict, dataclass

from .metrics import Metrics, ratio


@dataclass(frozen=True, slots=True)
class OverheadProxies:
    software_metadata_updates: int
    software_updates_per_reference: float
    inspections_per_fault: float
    inspections_per_replacement: float
    hit_software_metadata_updates: int
    fault_software_metadata_updates: int
    software_updates_per_hit: float
    software_updates_per_fault: float
    hardware_bit_sets_per_hit: float

    @classmethod
    def from_metrics(cls, metrics: Metrics) -> "OverheadProxies":
        hit_updates = metrics.hit_events.software_metadata_updates
        fault_updates = metrics.fault_events.software_metadata_updates
        return cls(metrics.events.software_metadata_updates,
                   metrics.software_updates_per_reference,
                   metrics.inspections_per_fault, metrics.inspections_per_replacement,
                   hit_updates, fault_updates, ratio(hit_updates, metrics.hits),
                   ratio(fault_updates, metrics.faults),
                   ratio(metrics.hit_events.clock_hardware_bit_sets, metrics.hits))

    def record(self) -> dict:
        return asdict(self)
