"""FIFO: O(1) membership and arrival queue operations."""
from collections import deque

from ..policy import BasePolicy
from ..types import AccessResult, Events, PolicyState


class FIFOPolicy(BasePolicy):
    name = "FIFO"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._frames: list[int | None] = [None] * capacity
        self._slots: dict[int, int] = {}
        self._arrival: deque[int] = deque()

    def access(self, page: int, index: int) -> AccessResult:
        self._check_access(page, index)
        if page in self._slots:
            return self._finish(AccessResult(index, page, True))
        victim = None
        if len(self._slots) == self.capacity:
            victim = self._arrival.popleft()
            slot = self._slots.pop(victim)
        else:
            slot = len(self._slots)
        self._frames[slot] = page
        self._slots[page] = slot
        self._arrival.append(page)
        return self._finish(AccessResult(index, page, False, victim,
            Events(fifo_enqueues=1, fifo_dequeues=int(victim is not None),
                   victim_inspections=int(victim is not None))))

    def snapshot(self) -> PolicyState:
        return PolicyState(tuple(self._frames), tuple(self._arrival))

    def validate(self) -> None:
        super().validate()
        assert len(self._arrival) == len(self._slots)
        assert set(self._arrival) == set(self._slots)
        assert all(self._frames[slot] == page for page, slot in self._slots.items())
