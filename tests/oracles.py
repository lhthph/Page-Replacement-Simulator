"""Slow, independent correctness oracles; never used by the engine."""
from functools import lru_cache


def minimum_faults(trace, capacity):
    """Exhaust all legal eviction decisions, without implementing MIN."""
    trace = tuple(trace)

    @lru_cache(None)
    def solve(index, resident):
        if index == len(trace):
            return 0
        page = trace[index]
        resident = frozenset(resident)
        if page in resident:
            return solve(index + 1, resident)
        if len(resident) < capacity:
            return 1 + solve(index + 1, resident | {page})
        return 1 + min(solve(index + 1, (resident - {victim}) | {page})
                       for victim in resident)

    return solve(0, frozenset())


def reference_online(trace, capacity, policy):
    """FIFO/LRU use timestamps; Clock uses a rotating second-chance queue."""
    resident = {}  # page -> arrival/last access time
    queue = []  # [page, bit] for second chance
    outcomes = []
    for index, page in enumerate(trace):
        hit = page in resident
        victim = None
        if hit:
            if policy == "LRU":
                resident[page] = index
            elif policy == "CLOCK":
                for entry in queue:
                    if entry[0] == page:
                        entry[1] = True
                        break
        else:
            if len(resident) == capacity:
                if policy == "CLOCK":
                    while queue[0][1]:
                        entry = queue.pop(0)
                        entry[1] = False
                        queue.append(entry)
                    victim = queue.pop(0)[0]
                else:
                    victim = min(resident, key=resident.get)
                del resident[victim]
            resident[page] = index
            if policy == "CLOCK":
                queue.append([page, True])
        outcomes.append((hit, victim, frozenset(resident)))
    return outcomes
