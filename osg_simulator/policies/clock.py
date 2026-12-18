"""Classical Clock with hardware-modeled hit reference bits."""
from ..policy import BasePolicy
from ..types import AccessResult, Events, PolicyState


class ClockPolicy(BasePolicy):
    name = "CLOCK"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._frames: list[int | None] = [None] * capacity
        self._slots: dict[int, int] = {}
        self._bits = [False] * capacity
        self._hand = 0

    def access(self, page: int, index: int) -> AccessResult:
        self._check_access(page, index)
        if page in self._slots:
            slot = self._slots[page]
            changed = not self._bits[slot]
            self._bits[slot] = True
            return self._finish(AccessResult(index, page, True,
                events=Events(clock_hardware_bit_sets=int(changed))))
        inspections = clears = advances = 0
        if len(self._slots) == self.capacity:
            while True:
                inspections += 1
                if not self._bits[self._hand]:
                    break
                self._bits[self._hand] = False
                clears += 1
                self._hand = (self._hand + 1) % self.capacity
                advances += 1
        slot = self._hand
        victim = self._frames[slot]
        if victim is not None:
            del self._slots[victim]
        self._frames[slot] = page
        self._slots[page] = slot
        self._bits[slot] = True
        self._hand = (slot + 1) % self.capacity
        advances += 1
        return self._finish(AccessResult(index, page, False, victim,
            Events(clock_frame_writes=1, clock_hand_advances=advances,
                   clock_bit_initializations=1, clock_bit_clears=clears,
                   victim_inspections=inspections)))

    def snapshot(self) -> PolicyState:
        return PolicyState(tuple(self._frames), reference_bits=tuple(self._bits),
                           hand=self._hand)

    def validate(self) -> None:
        super().validate()
        assert 0 <= self._hand < self.capacity
        assert len(self._bits) == self.capacity
        assert set(self._slots) == self.snapshot().residents
        assert all(self._frames[slot] == page for page, slot in self._slots.items())
        assert all(p is not None or not self._bits[i]
                   for i, p in enumerate(self._frames))
