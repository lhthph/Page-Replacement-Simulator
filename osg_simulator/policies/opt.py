"""Offline MIN with O(N) future-index preprocessing and O(m) victim search."""
from collections import defaultdict, deque
from collections.abc import Iterable

from ..policy import BasePolicy, nonnegative_int
from ..types import AccessResult, Events, PolicyState


class OPTPolicy(BasePolicy):
    name = "OPT"

    def __init__(self, capacity: int, trace: Iterable[int]) -> None:
        super().__init__(capacity)
        self._trace = tuple(trace)
        self._future: dict[int, deque[int]] = defaultdict(deque)
        for i, page in enumerate(self._trace):
            nonnegative_int(page, "page")
            self._future[page].append(i)
        self._frames: list[int | None] = [None] * capacity
        self._slots: dict[int, int] = {}

    def access(self, page: int, index: int) -> AccessResult:
        self._check_access(page, index)
        if index >= len(self._trace) or self._trace[index] != page:
            raise ValueError("OPT access must match its materialized trace")
        self._future[page].popleft()
        if page in self._slots:
            return self._finish(AccessResult(index, page, True,
                events=Events(opt_future_consumptions=1)))
        victim = None
        inspections = 0
        if len(self._slots) == self.capacity:
            # Scan in frame order; strict greater-than preserves lowest-slot tie.
            farthest = -1
            slot = 0
            for candidate_slot, candidate in enumerate(self._frames):
                assert candidate is not None
                inspections += 1
                positions = self._future[candidate]
                next_use = positions[0] if positions else len(self._trace)
                if next_use > farthest:
                    farthest, slot = next_use, candidate_slot
            victim = self._frames[slot]
            assert victim is not None
            del self._slots[victim]
        else:
            slot = len(self._slots)
        self._frames[slot] = page
        self._slots[page] = slot
        return self._finish(AccessResult(index, page, False, victim,
            Events(opt_frame_writes=1, opt_future_consumptions=1,
                   victim_inspections=inspections)))

    def snapshot(self) -> PolicyState:
        return PolicyState(tuple(self._frames))

    def validate(self) -> None:
        super().validate()
        assert set(self._slots) == self.snapshot().residents
        assert all(self._frames[slot] == page for page, slot in self._slots.items())
        assert all(not q or q[0] >= self._next_index for q in self._future.values())
