from collections import Counter
import copy
import json
import math
from pathlib import Path
import random
import tempfile
import unittest

from osg_simulator import generate_workload, generate_suite
from osg_simulator.workloads import (generate_w1, generate_w2, generate_w3, generate_w4,
                                    generate_w5, generate_w6, save_suite, save_workload,
                                    workload_from_dict, trace_hash)


class WorkloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite = generate_suite()

    def test_exact_suite_membership_lengths_seeds_and_warmup(self):
        self.assertEqual(len(self.suite), 42)
        self.assertEqual(sum(len(t.pages) for t in self.suite), 410012)
        for workload_id in ("W1", "W4"):
            traces = [t for t in self.suite if t.workload_id == workload_id]
            self.assertEqual([t.seed for t in traces], [None])
        for workload_id in ("W2", "W3", "W5", "W6"):
            traces = [t for t in self.suite if t.workload_id == workload_id]
            self.assertEqual([t.seed for t in traces], list(range(10)))
        for t in self.suite:
            if t.workload_id == "W1":
                self.assertEqual((len(t.pages), t.warmup, t.validation_only), (12, 0, True))
            else:
                self.assertEqual((len(t.pages), t.warmup, t.measured_references,
                                  t.validation_only), (10000, 1000, 9000, False))

    def test_w1_canonical_sequence(self):
        self.assertEqual(generate_w1().pages, (1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5))

    def test_w4_exact_eight_page_cycle(self):
        t = generate_w4()
        self.assertEqual(t.pages, tuple(i % 8 for i in range(10000)))

    def test_w2_uniform_page_range_and_sampling_frequencies(self):
        counts = Counter(p for t in self.suite if t.workload_id == "W2" for p in t.pages)
        self.assertEqual(set(counts), set(range(32)))
        n, probability = 100000, 1 / 32
        tolerance = 7 * math.sqrt(n * probability * (1 - probability)) + 2
        self.assertTrue(all(abs(count - n * probability) <= tolerance for count in counts.values()))

    def test_w3_finite_zipf_probabilities(self):
        counts = Counter(p for t in self.suite if t.workload_id == "W3" for p in t.pages)
        weights = [(rank + 1) ** -1.25 for rank in range(32)]
        total = math.fsum(weights)
        self.assertEqual(set(counts), set(range(32)))
        for page, weight in enumerate(weights):
            probability = weight / total
            tolerance = 7 * math.sqrt(100000 * probability * (1 - probability)) + 2
            self.assertLessEqual(abs(counts[page] - 100000 * probability), tolerance)
        self.assertGreater(counts[0], counts[1])

    def test_w5_disjoint_phase_sets_and_exact_boundaries(self):
        for t in self.suite:
            if t.workload_id != "W5":
                continue
            self.assertEqual(len(t.segments), 5)
            for phase, segment in enumerate(t.segments):
                self.assertEqual((segment.start, segment.stop, segment.kind, segment.ordinal),
                                 (phase * 2000, (phase + 1) * 2000, "phase_zipf", phase))
                self.assertEqual(set(t.pages[segment.start:segment.stop]),
                                 set(range(phase * 8, (phase + 1) * 8)))

    def test_w5_phase_local_zipf_sampling(self):
        for phase in range(5):
            counts = Counter(p - phase * 8 for t in self.suite if t.workload_id == "W5"
                             for p in t.pages[phase * 2000:(phase + 1) * 2000])
            weights = [(rank + 1) ** -1.25 for rank in range(8)]
            total = math.fsum(weights)
            for rank, weight in enumerate(weights):
                probability = weight / total
                tolerance = 7 * math.sqrt(20000 * probability * (1 - probability)) + 2
                self.assertLessEqual(abs(counts[rank] - 20000 * probability), tolerance)

    def test_w6_exact_hot_scan_schedule_and_final_truncation(self):
        for t in self.suite:
            if t.workload_id != "W6":
                continue
            self.assertEqual(len(t.segments), 49)
            scans = [s for s in t.segments if s.kind == "scan"]
            hot = [s for s in t.segments if s.kind == "hot_zipf"]
            self.assertEqual(len(scans), 24)
            self.assertEqual(sum(s.stop - s.start for s in scans), 384)
            self.assertEqual(sum(s.stop - s.start for s in hot), 9616)
            self.assertEqual((hot[-1].start, hot[-1].stop), (9984, 10000))
            for block, scan in enumerate(scans):
                self.assertEqual((scan.start, scan.stop), (block * 416 + 400, (block + 1) * 416))
                self.assertEqual(t.pages[scan.start:scan.stop], tuple(range(6, 22)))
            for s in hot:
                self.assertLessEqual(set(t.pages[s.start:s.stop]), set(range(6)))

    def test_w6_hot_distribution(self):
        counts = Counter(p for t in self.suite if t.workload_id == "W6"
                         for s in t.segments if s.kind == "hot_zipf"
                         for p in t.pages[s.start:s.stop])
        weights = [(rank + 1) ** -1.25 for rank in range(6)]
        total, n = math.fsum(weights), 96160
        for rank, weight in enumerate(weights):
            probability = weight / total
            tolerance = 7 * math.sqrt(n * probability * (1 - probability)) + 2
            self.assertLessEqual(abs(counts[rank] - n * probability), tolerance)

    def test_seed_reproducibility_and_variation(self):
        for t in self.suite:
            self.assertEqual(t, generate_workload(t.workload_id, t.seed))
        for workload_id in ("W2", "W3", "W5", "W6"):
            self.assertEqual(len({t.trace_sha256 for t in self.suite
                                  if t.workload_id == workload_id}), 10)

    def test_local_rng_does_not_change_global_state(self):
        before = random.getstate()
        generate_w2(2)
        generate_w3(2)
        generate_w5(2)
        generate_w6(2)
        self.assertEqual(random.getstate(), before)

    def test_invalid_seed_and_workload_rejected(self):
        for workload_id in ("W2", "W3", "W5", "W6"):
            for seed in (None, -1, 10, True, 1.5, "1"):
                with self.assertRaises(ValueError):
                    generate_workload(workload_id, seed)
        for workload_id in ("W1", "W4"):
            with self.assertRaises(ValueError):
                generate_workload(workload_id, 0)
        for workload_id in ("W7", "zipf", "w3"):
            with self.assertRaises(ValueError):
                generate_workload(workload_id)

    def test_artifact_round_trip_all_42_traces(self):
        for t in self.suite:
            self.assertEqual(workload_from_dict(json.loads(json.dumps(t.to_dict()))), t)

    def test_artifact_rejects_changed_trace_configuration_or_metadata(self):
        original = generate_w3(0).to_dict()
        for key, value in (("trace_sha256", "wrong"), ("warmup", 0), ("seed", 10),
                           ("specification_sha256", "wrong"), ("length", 1),
                           ("generator_version", "wrong")):
            data = copy.deepcopy(original)
            data[key] = value
            with self.assertRaises(ValueError):
                workload_from_dict(data)
        data = copy.deepcopy(original)
        data["parameters"]["alpha"] = 2.0
        with self.assertRaises(ValueError):
            workload_from_dict(data)
        data = copy.deepcopy(original)
        data["pages"][0] = (data["pages"][0] + 1) % 32
        data["trace_sha256"] = trace_hash(tuple(data["pages"]))
        with self.assertRaises(ValueError):
            workload_from_dict(data)

    def test_suite_export_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "traces"
            index = save_suite(output)
            self.assertEqual(index["trace_count"], 42)
            self.assertEqual(len(list(output.glob("*.json"))), 43)
            for entry in index["traces"]:
                payload = json.loads((output / entry["filename"]).read_text())
                self.assertEqual(payload["trace_sha256"], entry["trace_sha256"])
            with self.assertRaises(FileExistsError):
                save_suite(output)
            path = output / "W1_deterministic.json"
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                save_workload(generate_w1(), path)
            self.assertEqual(before, path.read_bytes())
