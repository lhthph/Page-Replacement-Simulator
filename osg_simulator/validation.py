"""Quick release gate; extensive independent tests live in tests/."""
from .engine import POLICIES, Simulator, compare

BELADY_TRACE = (1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5)
FRAME_COUNTS = (2, 3, 4, 6, 8, 12, 16)


def validate_core() -> dict[str, bool]:
    sim = Simulator()
    checks = {}
    for policy in POLICIES:
        checks[f"{policy}_one_page"] = sim.run([0] * 12, 2, policy).total.faults == 1
        checks[f"{policy}_compulsory"] = sim.run([0, 1, 2] * 5, 3, policy).total.faults == 3
    checks["FIFO_Belady_3"] = sim.run(BELADY_TRACE, 3, "FIFO").total.faults == 9
    checks["FIFO_Belady_4"] = sim.run(BELADY_TRACE, 4, "FIFO").total.faults == 10
    checks["OPT_lower_bound"] = all(
        min(r.total.faults for r in compare(BELADY_TRACE, m))
        == sim.run(BELADY_TRACE, m, "OPT").total.faults for m in FRAME_COUNTS)
    for policy in ("OPT", "LRU"):
        counts = [sim.run(BELADY_TRACE, m, policy).total.faults for m in FRAME_COUNTS]
        checks[f"{policy}_monotonic"] = all(a >= b for a, b in zip(counts, counts[1:]))
    if not all(checks.values()):
        raise AssertionError(f"validation failed: {checks}")
    return checks
