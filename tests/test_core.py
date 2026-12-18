from dataclasses import FrozenInstanceError, fields
from itertools import product
import random
import unittest

from osg_simulator import (ClockPolicy, FIFOPolicy, LRUPolicy, OPTPolicy,
                           ReplacementPolicy, Simulator, compare, create_policy)
from osg_simulator.engine import POLICIES, Metrics
from osg_simulator.types import Events
from osg_simulator.validation import BELADY_TRACE, FRAME_COUNTS, validate_core
from tests.oracles import minimum_faults, reference_online


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.sim = Simulator()

    def test_release_gate(self):
        self.assertTrue(all(validate_core().values()))

    def test_known_belady_counts(self):
        expected = {3: [7, 9, 10, 9], 4: [6, 10, 8, 10]}
        for capacity, counts in expected.items():
            self.assertEqual([r.total.faults for r in compare(BELADY_TRACE, capacity)], counts)

    def test_empty_trace(self):
        for r in compare([], 2):
            self.assertEqual(r.total, Metrics())
            self.assertEqual(r.final_state.residents, frozenset())
            self.assertEqual(r.measured.fault_rate, 0)
            self.assertEqual(r.measured.hit_ratio, 0)
            self.assertEqual(r.measured.inspections_per_fault, 0)

    def test_one_page_and_page_zero(self):
        for r in compare([0] * 20, 1, check_invariants=True):
            self.assertEqual((r.total.faults, r.total.hits), (1, 19))

    def test_capacity_one_alternation(self):
        for r in compare([0, 1] * 20, 1, check_invariants=True):
            self.assertEqual((r.total.faults, r.total.replacements), (40, 39))

    def test_all_distinct_fit(self):
        trace = [3, 0, 1000000, 7] * 20
        for capacity in (4, 16):
            for r in compare(trace, capacity):
                self.assertEqual((r.total.faults, r.total.replacements), (4, 0))

    def test_fifo_hit_does_not_refresh_arrival(self):
        r = self.sim.run([1, 2, 1, 3], 2, "FIFO", capture_steps=True)
        self.assertEqual(r.steps[-1].outcome.victim, 1)
        self.assertEqual(r.steps[2].outcome.events, Events())

    def test_lru_hit_refreshes_recency(self):
        r = self.sim.run([1, 2, 1, 3], 2, "LRU", capture_steps=True)
        self.assertEqual(r.steps[-1].outcome.victim, 2)
        self.assertEqual(r.final_state.order, (1, 3))

    def test_lru_mru_hits_still_count_one_update(self):
        r = self.sim.run([1, 1, 1], 2, "LRU")
        self.assertEqual(r.total.events.lru_recency_updates, 3)

    def test_lru_list_and_fifo_invariants(self):
        for name in ("LRU", "FIFO"):
            self.sim.run([1, 2, 3, 3, 1, 1, 4, 2, 5, 5, 1], 3, name,
                         check_invariants=True)

    def test_clock_full_sweep_and_hand(self):
        r = self.sim.run([1, 2, 3, 4], 3, "CLOCK", capture_steps=True)
        e = r.steps[-1].outcome.events
        self.assertEqual((e.victim_inspections, e.clock_bit_clears, e.clock_hand_advances),
                         (4, 3, 4))
        self.assertEqual(r.final_state.frames, (4, 2, 3))
        self.assertEqual(r.final_state.reference_bits, (True, False, False))
        self.assertEqual(r.final_state.hand, 1)

    def test_clock_hit_hardware_transition_excluded_from_software(self):
        r = self.sim.run([1, 2, 3, 4, 2, 2], 3, "CLOCK", capture_steps=True)
        first, repeated = [s.outcome.events for s in r.steps[-2:]]
        self.assertEqual(first.clock_hardware_bit_sets, 1)
        self.assertEqual(repeated.clock_hardware_bit_sets, 0)
        self.assertEqual(first.software_metadata_updates, 0)
        self.assertEqual(r.final_state.hand, 1)

    def test_clock_hand_wraparound(self):
        r = self.sim.run([1, 2, 3, 4, 5, 6, 7], 2, "CLOCK", capture_steps=True,
                         check_invariants=True)
        self.assertEqual([s.outcome.victim for s in r.steps], [None, None, 1, 2, 3, 4, 5])
        self.assertTrue(all(s.outcome.events.victim_inspections <= 3 for s in r.steps))

    def test_opt_farthest_future(self):
        r = self.sim.run([1, 2, 3, 2, 1], 2, "OPT", capture_steps=True)
        self.assertEqual(r.steps[2].outcome.victim, 1)

    def test_opt_infinity_tie_lowest_frame(self):
        r = self.sim.run([10, 20, 30], 2, "OPT", capture_steps=True)
        self.assertEqual(r.steps[-1].outcome.victim, 10)
        self.assertEqual(r.final_state.frames, (30, 20))

    def test_opt_rejects_mismatched_trace_without_consuming_access(self):
        p = OPTPolicy(2, [0, 1])
        with self.assertRaises(ValueError):
            p.access(1, 0)
        self.assertTrue(p.access(0, 0).fault)
        self.assertTrue(p.access(1, 1).fault)
        with self.assertRaises(ValueError):
            p.access(2, 2)

    def test_exact_event_totals(self):
        expected = {
            "FIFO": Events(fifo_enqueues=3, fifo_dequeues=1, victim_inspections=1),
            "LRU": Events(lru_recency_updates=4, lru_removals=1, victim_inspections=1),
            "CLOCK": Events(clock_frame_writes=3, clock_hand_advances=5,
                            clock_bit_initializations=3, clock_bit_clears=2,
                            victim_inspections=3),
            "OPT": Events(opt_frame_writes=3, opt_future_consumptions=4,
                          victim_inspections=2)}
        for name, events in expected.items():
            r = self.sim.run([1, 2, 1, 3], 2, name)
            self.assertEqual(r.total.events, events)
            self.assertEqual(r.total.inspections_per_fault, events.victim_inspections / 3)

    def test_warmup_preserves_state_and_partitions_all_counters(self):
        trace = BELADY_TRACE * 4
        for name in POLICIES:
            r = self.sim.run(trace, 3, name, warmup=11, capture_steps=True)
            cold = self.sim.run(trace, 3, name, capture_steps=True)
            self.assertEqual(r.final_state, cold.final_state)
            self.assertEqual(r.total, cold.total)
            for key in ("references", "hits", "faults", "replacements"):
                self.assertEqual(getattr(r.total, key),
                                 getattr(r.warmup, key) + getattr(r.measured, key))
            self.assertEqual(r.total.events, r.warmup.events + r.measured.events)
            self.assertEqual([s.measured for s in r.steps], [False] * 11 + [True] * 37)
            self.assertEqual(r.measured.faults, sum(s.outcome.fault for s in r.steps[11:]))

    def test_warmup_uses_future_suffix_in_opt(self):
        r = self.sim.run([1, 2, 3, 2, 1], 2, "OPT", warmup=3, capture_steps=True)
        self.assertEqual(r.steps[2].outcome.victim, 1)
        self.assertEqual(r.measured.faults, 1)

    def test_all_warmup_no_measurements(self):
        for r in compare([0, 1, 0], 2, warmup=3):
            self.assertEqual(r.measured, Metrics())
            self.assertEqual(r.total, r.warmup)

    def test_ten_thousand_reference_fixture_and_warmup(self):
        # Fixed arithmetic test fixture, not a research workload generator.
        trace = [i % 8 for i in range(10000)]
        for capacity in FRAME_COUNTS:
            for r in compare(trace, capacity, warmup=1000):
                self.assertEqual(r.total.references, 10000)
                self.assertEqual(r.warmup.references, 1000)
                self.assertEqual(r.measured.references, 9000)
                self.assertEqual(r.total.events, r.warmup.events + r.measured.events)
                if capacity >= 8:
                    self.assertEqual(r.total.faults, 8)
                    self.assertEqual(r.measured.faults, 0)

    def test_negative_suffix_gap_is_not_clamped(self):
        # MIN spends one fewer fault before the boundary; FIFO caches the suffix.
        trace = [5, 2, 4, 10, 11, 3, 8, 6, 5, 4, 2, 11, 10, 8, 3]
        results = compare(trace, 7, warmup=11)
        opt, fifo = results[:2]
        self.assertEqual((opt.measured.faults, fifo.measured.faults), (1, 0))
        row = fifo.record(opt=opt)
        self.assertEqual(row["measured_gap_to_opt"], -1)
        self.assertGreaterEqual(row["total_gap_to_opt"], 0)

    def test_fresh_state_for_every_run(self):
        for name in POLICIES:
            a = self.sim.run(BELADY_TRACE, 3, name, capture_steps=True)
            self.sim.run([9, 8, 7], 1, name)
            b = self.sim.run(BELADY_TRACE, 3, name, capture_steps=True)
            self.assertEqual(a, b)

    def test_compare_materializes_iterator_once(self):
        self.assertEqual(compare(iter(BELADY_TRACE), 3), compare(BELADY_TRACE, 3))

    def test_common_interface_and_custom_factory(self):
        for name in POLICIES:
            self.assertIsInstance(create_policy(name, 3, BELADY_TRACE), ReplacementPolicy)
        r = self.sim.run([0, 1, 0], 2, policy_factory=lambda m, t: LRUPolicy(m))
        self.assertEqual((r.policy, r.total.faults), ("LRU", 2))
        with self.assertRaises(ValueError):
            self.sim.run([0], 2, policy_factory=lambda m, t: FIFOPolicy(1))

    def test_bad_inputs(self):
        for bad in (0, -1, True, 1.5, "2", None):
            with self.assertRaises(ValueError):
                self.sim.run([0], bad)
        for bad in (-1, True, 0.5, "0", None):
            with self.assertRaises(ValueError):
                self.sim.run([bad], 2)
        for bad in (-1, True, 0.5, 3):
            with self.assertRaises(ValueError):
                self.sim.run([0, 1], 2, warmup=bad)
        with self.assertRaises(ValueError):
            self.sim.run([], 2, "ARC")

    def test_direct_policy_capacity_and_access_contract(self):
        for cls in (FIFOPolicy, LRUPolicy, ClockPolicy):
            with self.assertRaises(ValueError):
                cls(0)
            p = cls(2)
            with self.assertRaises(ValueError):
                p.access(0, 1)
            with self.assertRaises(ValueError):
                p.access(True, 0)
            p.access(0, 0)
            with self.assertRaises(ValueError):
                p.access(0, 0)

    def test_records_validate_baseline_identity(self):
        r = self.sim.run(BELADY_TRACE, 3, "FIFO")
        for opt in (self.sim.run(BELADY_TRACE, 4, "OPT"),
                    self.sim.run(BELADY_TRACE, 3, "OPT", warmup=1),
                    self.sim.run([1], 3, "OPT"), r):
            with self.assertRaises(ValueError):
                r.record(opt=opt)

    def test_immutable_snapshots_and_result(self):
        r = self.sim.run([1, 2, 1], 2, "LRU", capture_steps=True)
        self.assertEqual(r.steps[0].state.frames, (1, None))
        with self.assertRaises(FrozenInstanceError):
            r.capacity = 3


class IndependentTests(unittest.TestCase):
    def test_opt_against_exhaustive_eviction_search(self):
        sim = Simulator()
        # All 1,093 strings of length 0..6 over three page IDs, four capacities.
        for length in range(7):
            for trace in product(range(3), repeat=length):
                for capacity in range(1, 5):
                    actual = sim.run(trace, capacity, "OPT", check_invariants=True)
                    self.assertEqual(actual.total.faults, minimum_faults(trace, capacity),
                                     (trace, capacity))

    def test_online_policies_against_independent_step_oracles(self):
        sim = Simulator()
        for length in range(7):
            for trace in product(range(3), repeat=length):
                for capacity in range(1, 4):
                    for name in ("FIFO", "LRU", "CLOCK"):
                        r = sim.run(trace, capacity, name, capture_steps=True, check_invariants=True)
                        actual = [(s.outcome.hit, s.outcome.victim, s.state.residents)
                                  for s in r.steps]
                        self.assertEqual(actual, reference_online(trace, capacity, name),
                                         (trace, capacity, name))

    def test_seeded_invariants_and_monotonic_fault_curves(self):
        sim = Simulator()
        for seed in range(30):
            rng = random.Random(seed)
            trace = [rng.randrange(20) for _ in range(100)]
            curves = {name: [] for name in POLICIES}
            for capacity in FRAME_COUNTS:
                results = compare(trace, capacity, capture_steps=True, check_invariants=True)
                for r in results:
                    curves[r.policy].append(r.total.faults)
                    self.assertEqual(r.total.hits + r.total.faults, len(trace))
                    if r.policy != "OPT":
                        self.assertEqual([(s.outcome.hit, s.outcome.victim, s.state.residents)
                                          for s in r.steps],
                                         reference_online(trace, capacity, r.policy))
                    for step in r.steps:
                        self.assertIn(step.outcome.page, step.state.residents)
                        self.assertLessEqual(len(step.state.residents), capacity)
                        self.assertTrue(all(getattr(step.outcome.events, f.name) >= 0
                                            for f in fields(Events)))
                        if r.policy == "CLOCK":
                            self.assertLessEqual(step.outcome.events.victim_inspections, capacity + 1)
            for name in ("OPT", "LRU"):
                self.assertTrue(all(a >= b for a, b in zip(curves[name], curves[name][1:])))

    def test_lru_stack_inclusion_at_every_reference(self):
        rng = random.Random(491)
        trace = [rng.randrange(18) for _ in range(150)]
        runs = [Simulator().run(trace, m, "LRU", capture_steps=True) for m in range(1, 19)]
        for smaller, larger in zip(runs, runs[1:]):
            for a, b in zip(smaller.steps, larger.steps):
                self.assertLessEqual(a.state.residents, b.state.residents)


if __name__ == "__main__":
    unittest.main()
