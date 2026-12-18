"""Immutable policy outcomes and algorithm-level instrumentation."""
from __future__ import annotations

from dataclasses import dataclass, fields


@dataclass(frozen=True, slots=True)
class Events:
    fifo_enqueues: int = 0
    fifo_dequeues: int = 0
    lru_recency_updates: int = 0
    lru_removals: int = 0
    clock_frame_writes: int = 0
    clock_hand_advances: int = 0
    clock_bit_initializations: int = 0
    clock_bit_clears: int = 0
    clock_hardware_bit_sets: int = 0
    opt_frame_writes: int = 0
    opt_future_consumptions: int = 0
    victim_inspections: int = 0

    def __add__(self, other: Events) -> Events:
        return Events(**{f.name: getattr(self, f.name) + getattr(other, f.name)
                         for f in fields(self)})

    @property
    def software_metadata_updates(self) -> int:
        # Hardware accesses, victim reads and offline oracle bookkeeping excluded.
        return (self.fifo_enqueues + self.fifo_dequeues
                + self.lru_recency_updates + self.lru_removals
                + self.clock_frame_writes + self.clock_hand_advances
                + self.clock_bit_initializations + self.clock_bit_clears)


@dataclass(frozen=True, slots=True)
class AccessResult:
    index: int
    page: int
    hit: bool
    victim: int | None = None
    events: Events = Events()

    @property
    def fault(self) -> bool:
        return not self.hit


@dataclass(frozen=True, slots=True)
class PolicyState:
    """Snapshot; frame order is stable, order is policy-specific."""
    frames: tuple[int | None, ...]
    order: tuple[int, ...] = ()
    reference_bits: tuple[bool, ...] = ()
    hand: int | None = None

    @property
    def residents(self) -> frozenset[int]:
        return frozenset(p for p in self.frames if p is not None)
