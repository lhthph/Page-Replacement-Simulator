"""Exact LRU using a page-to-node map and an explicit doubly linked list."""
from __future__ import annotations

from dataclasses import dataclass

from ..policy import BasePolicy
from ..types import AccessResult, Events, PolicyState


@dataclass(slots=True, eq=False)
class _Node:
    page: int
    slot: int
    prev: _Node | None = None
    next: _Node | None = None


class LRUPolicy(BasePolicy):
    name = "LRU"

    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self._frames: list[int | None] = [None] * capacity
        self._nodes: dict[int, _Node] = {}
        self._head: _Node | None = None  # least recent
        self._tail: _Node | None = None  # most recent

    def _unlink(self, node: _Node) -> None:
        if node.prev is None:
            self._head = node.next
        else:
            node.prev.next = node.next
        if node.next is None:
            self._tail = node.prev
        else:
            node.next.prev = node.prev
        node.prev = node.next = None

    def _append(self, node: _Node) -> None:
        node.prev = self._tail
        node.next = None
        if self._tail is None:
            self._head = node
        else:
            self._tail.next = node
        self._tail = node

    def access(self, page: int, index: int) -> AccessResult:
        self._check_access(page, index)
        hit = page in self._nodes
        victim = None
        if hit:
            node = self._nodes[page]
            # Even an MRU hit performs the declared abstract recency update.
            self._unlink(node)
        else:
            if len(self._nodes) == self.capacity:
                node = self._head
                assert node is not None
                victim, slot = node.page, node.slot
                self._unlink(node)
                del self._nodes[victim]
            else:
                slot = len(self._nodes)
            node = _Node(page, slot)
            self._nodes[page] = node
            self._frames[slot] = page
        self._append(node)
        return self._finish(AccessResult(index, page, hit, victim,
            Events(lru_recency_updates=1, lru_removals=int(victim is not None),
                   victim_inspections=int(victim is not None))))

    def snapshot(self) -> PolicyState:
        order = []
        node = self._head
        while node is not None:
            order.append(node.page)
            if len(order) > self.capacity:
                raise AssertionError("cycle in LRU list")
            node = node.next
        return PolicyState(tuple(self._frames), tuple(order))

    def validate(self) -> None:
        super().validate()
        assert set(self.snapshot().order) == set(self._nodes)
        assert (self._head is None) == (self._tail is None)
        node, prev = self._head, None
        while node is not None:
            assert node.prev is prev
            assert self._nodes[node.page] is node
            assert self._frames[node.slot] == node.page
            prev, node = node, node.next
        assert prev is self._tail
