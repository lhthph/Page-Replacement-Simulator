from dataclasses import fields
import unittest

from osg_simulator import (Instrumentation, OverheadProxies, Simulator,
                           compare_workload, generate_workload, generate_w1, generate_w4)
from osg_simulator.metrics import Metrics
from osg_simulator.types import AccessResult, Events


class InstrumentationMetricTests(unittest.TestCase):
    def test_collector_exact_hand_calculated_partitions(self):
        collector = Instrumentation(1)
        collector.observe(AccessResult(0, 1, False, events=Events(fifo_enqueues=1)))
        collector.observe(AccessResult(1, 1, True))
        collector.observe(AccessResult(2, 2, False, events=Events(fifo_enqueues=1)))
        collector.observe(AccessResult(3, 3, False, 1,
                          Events(fifo_enqueues=1, fifo_dequeues=1, victim_inspections=1)))
        measured = collector.measured
        self.assertEqual((measured.references, measured.hits, measured.faults, measured.replacements),
                         (3, 1, 2, 1))
        self.assertAlmostEqual(measured.fault_rate, 2 / 3)
        self.assertAlmostEqual(measured.hit_ratio, 1 / 3)
        overhead = OverheadProxies.from_metrics(measured)
        self.assertEqual(overhead.software_metadata_updates, 3)
        self.assertEqual(overhead.software_updates_per_reference, 1)
        self.assertEqual(overhead.software_updates_per_hit, 0)
        self.assertEqual(overhead.software_updates_per_fault, 1.5)
        self.assertEqual(overhead.inspections_per_fault, 0.5)
        self.assertEqual(overhead.inspections_per_replacement, 1)

    def test_event_partitions_for_each_policy(self):
        trace = [1, 2, 3, 4, 2, 2, 5, 3, 1, 4, 4]
        for policy in ("OPT", "FIFO", "LRU", "CLOCK"):
            result = Simulator().run(trace, 3, policy, warmup=4)
            for metric in (result.total, result.warmup, result.measured):
                self.assertEqual(metric.events, metric.hit_events + metric.fault_events)
            for attribute in ("events", "hit_events", "fault_events"):
                self.assertEqual(getattr(result.total, attribute),
                                 getattr(result.warmup, attribute) + getattr(result.measured, attribute))

    def test_lru_and_clock_hit_path_proxies(self):
        trace = [1, 2, 3, 4, 2, 2]
        lru = OverheadProxies.from_metrics(Simulator().run(trace, 3, "LRU").measured)
        clock = OverheadProxies.from_metrics(Simulator().run(trace, 3, "CLOCK").measured)
        self.assertEqual(lru.software_updates_per_hit, 1)
        self.assertEqual(clock.software_updates_per_hit, 0)
        self.assertEqual(clock.hardware_bit_sets_per_hit, 0.5)

    def test_no_observations_return_zero_rates(self):
        metric = Metrics()
        self.assertEqual(metric.fault_rate, 0)
        self.assertEqual(metric.hit_ratio, 0)
        proxy = OverheadProxies.from_metrics(metric)
        self.assertTrue(all(getattr(proxy, f.name) == 0 for f in fields(proxy)))

    def test_collector_rejects_malformed_events_without_consuming_reference(self):
        collector = Instrumentation(0)
        for outcome in (AccessResult(1, 0, False), AccessResult(0, 0, True, 1),
                        AccessResult(0, 0, False, events=Events(fifo_enqueues=-1))):
            with self.assertRaises(ValueError):
                collector.observe(outcome)
            self.assertEqual(collector.total.references, 0)
        collector.observe(AccessResult(0, 0, False))
        self.assertEqual(collector.measured.faults, 1)

    def test_record_exports_accuracy_components_and_applicability(self):
        rows = compare_workload(generate_w1(), 3)
        self.assertEqual([row["measured_faults"] for row in rows], [7, 9, 10, 9])
        for row in rows:
            self.assertTrue(row["validation_only"])
            self.assertEqual(row["online_overhead_applicable"], row["policy"] != "OPT")
            self.assertEqual(row["measured_references"], 12)
            self.assertIn("measured_hit_lru_recency_updates", row)
            self.assertIn("measured_fault_clock_hand_advances", row)
            self.assertIn("workload_parameters_json", row)
            self.assertEqual(row["event_scheme_version"], "1.0")

    def test_workload_automatically_uses_preregistered_warmup(self):
        rows = compare_workload(generate_w4(), 8)
        for row in rows:
            self.assertEqual((row["warmup_references"], row["measured_references"]), (1000, 9000))
            self.assertEqual((row["measured_faults"], row["measured_hits"]), (0, 9000))
        lru = next(row for row in rows if row["policy"] == "LRU")
        self.assertEqual(lru["measured_software_updates_per_hit"], 1)
        with self.assertRaises(ValueError):
            compare_workload(generate_w4(), 5)

    def test_all_stochastic_workloads_feed_engine_and_export_metadata(self):
        for workload_id in ("W2", "W3", "W5", "W6"):
            trace = generate_workload(workload_id, 0)
            rows = compare_workload(trace, 6)
            self.assertEqual(len(rows), 4)
            self.assertEqual({row["trace_sha256"] for row in rows}, {trace.trace_sha256})
            for row in rows:
                self.assertEqual(row["workload_id"], workload_id)
                self.assertEqual(row["seed"], 0)
                self.assertEqual(row["measured_references"], 9000)
                self.assertEqual(row["warmup_references"], 1000)
                self.assertEqual(row["total_references"], 10000)
