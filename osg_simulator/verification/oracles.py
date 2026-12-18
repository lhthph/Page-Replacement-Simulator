"""Independent reference implementations using plain Python state.

This module does not import production policies, events, metrics, or generators.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

EVENT_NAMES = (
    "fifo_enqueues", "fifo_dequeues", "lru_recency_updates", "lru_removals",
    "clock_frame_writes", "clock_hand_advances", "clock_bit_initializations",
    "clock_bit_clears", "clock_hardware_bit_sets", "opt_frame_writes",
    "opt_future_consumptions", "victim_inspections")
SOFTWARE_NAMES = EVENT_NAMES[:8]


@dataclass(frozen=True, slots=True)
class ExpectedStep:
    hit: bool
    victim: int | None
    frames: tuple[int | None, ...]
    order: tuple[int, ...]
    bits: tuple[bool, ...]
    hand: int | None
    events: dict[str, int]


def reference_steps(trace: tuple[int, ...], capacity: int, policy: str):
    """FIFO/LRU: timestamps; Clock: rotating queue; OPT: backward next-use table."""
    if policy not in ("OPT", "FIFO", "LRU", "CLOCK"):
        raise ValueError("unknown reference policy")
    frames = [None] * capacity
    stamps = {}  # arrival for FIFO; most recent access for LRU
    queue = []   # [physical slot, page, reference bit]
    next_by_page = {}
    next_positions = [len(trace)] * len(trace)
    if policy == "OPT":
        seen = {}
        for index in range(len(trace) - 1, -1, -1):
            page = trace[index]
            next_positions[index] = seen.get(page, len(trace))
            seen[page] = index
    for index, page in enumerate(trace):
        hit = page in frames
        victim = None
        events = {}
        if policy == "OPT":
            next_by_page[page] = next_positions[index]
            events["opt_future_consumptions"] = 1
        if hit:
            if policy == "LRU":
                stamps[page] = index
                events["lru_recency_updates"] = 1
            elif policy == "CLOCK":
                entry = next(e for e in queue if e[1] == page)
                if not entry[2]:
                    events["clock_hardware_bit_sets"] = 1
                entry[2] = True
        else:
            full = None not in frames
            clears = 0
            if full:
                if policy in ("FIFO", "LRU"):
                    victim = min(stamps, key=stamps.get)
                    slot = frames.index(victim)
                    del stamps[victim]
                    events["victim_inspections"] = 1
                elif policy == "OPT":
                    slot = max(range(capacity), key=lambda s: next_by_page[frames[s]])
                    victim = frames[slot]
                    events["victim_inspections"] = capacity
                else:
                    while queue[0][2]:
                        entry = queue.pop(0)
                        entry[2] = False
                        queue.append(entry)
                        clears += 1
                    slot, victim, _ = queue.pop(0)
                    events["victim_inspections"] = clears + 1
            else:
                slot = frames.index(None)
            frames[slot] = page
            if policy == "FIFO":
                stamps[page] = index
                events["fifo_enqueues"] = 1
                events["fifo_dequeues"] = int(full)
            elif policy == "LRU":
                stamps[page] = index
                events["lru_recency_updates"] = 1
                events["lru_removals"] = int(full)
            elif policy == "OPT":
                events["opt_frame_writes"] = 1
            else:
                queue.append([slot, page, True])
                events.update(clock_frame_writes=1, clock_bit_initializations=1,
                              clock_bit_clears=clears, clock_hand_advances=clears + 1)
        order = tuple(sorted(stamps, key=stamps.get)) if policy in ("FIFO", "LRU") else ()
        bits = ()
        hand = None
        if policy == "CLOCK":
            reference_bits = [False] * capacity
            for slot, resident_page, bit in queue:
                reference_bits[slot] = bit
            bits = tuple(reference_bits)
            hand = len(queue) if len(queue) < capacity else queue[0][0]
        yield ExpectedStep(hit, victim, tuple(frames), order, bits, hand, events)


def minimum_faults(trace: tuple[int, ...], capacity: int) -> int:
    """Exhaust all legal evictions for short traces, without a MIN rule."""
    if len(trace) > 14:
        raise ValueError("exhaustive oracle is restricted to short traces")

    @lru_cache(None)
    def solve(index, resident):
        if index == len(trace):
            return 0
        page = trace[index]
        if page in resident:
            return solve(index + 1, resident)
        if len(resident) < capacity:
            return 1 + solve(index + 1, resident | {page})
        return 1 + min(solve(index + 1, (resident - {victim}) | {page})
                       for victim in resident)

    return solve(0, frozenset())
