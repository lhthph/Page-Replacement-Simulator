"""Common interface, input validation and sequential access contract."""
from __future__ import annotations

from typing import Protocol, runtime_checkable
from abc import ABC, abstractmethod

from .types import AccessResult, PolicyState


def nonnegative_int(value: object, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a nonnegative integer (not bool)")
    return value


def positive_capacity(value: object) -> int:
    nonnegative_int(value, "capacity")
    if value == 0:
        raise ValueError("capacity must be positive")
    return value


@runtime_checkable
class ReplacementPolicy(Protocol):
    name: str
    capacity: int

    def access(self, page: int, index: int) -> AccessResult: ...
    def snapshot(self) -> PolicyState: ...
    def validate(self) -> None: ...


class BasePolicy(ABC):
    name: str

    def __init__(self, capacity: int) -> None:
        self.capacity = positive_capacity(capacity)
        self._next_index = 0

    def _check_access(self, page: int, index: int) -> None:
        nonnegative_int(page, "page")
        nonnegative_int(index, "index")
        if index != self._next_index:
            raise ValueError(f"expected reference index {self._next_index}, got {index}")

    def _finish(self, outcome: AccessResult) -> AccessResult:
        self._next_index += 1
        return outcome

    @abstractmethod
    def access(self, page: int, index: int) -> AccessResult: ...

    @abstractmethod
    def snapshot(self) -> PolicyState: ...

    def validate(self) -> None:
        state = self.snapshot()
        pages = [p for p in state.frames if p is not None]
        if len(state.frames) != self.capacity or len(pages) != len(set(pages)):
            raise AssertionError("invalid frame count or duplicate resident page")
