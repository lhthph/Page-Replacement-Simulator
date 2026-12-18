from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from osg_simulator import Simulator
from osg_simulator.types import Events
from osg_simulator.verification.checks import (StepChecker, ValidationError, check_record)
from osg_simulator.verification.oracles import minimum_faults, reference_steps
from osg_simulator.verification.suite import load_suite


class SuiteValidationTests(unittest.TestCase):
    def test_backward_opt_reference_against_exhaustive_legal_evictions(self):
        for length in range(6):
            for trace in product(range(3), repeat=length):
                for capacity in (1, 2, 3):
                    oracle_faults = sum(not step.hit for step in reference_steps(trace, capacity, "OPT"))
                    self.assertEqual(oracle_faults, minimum_faults(trace, capacity), (trace, capacity))

    def test_all_policy_state_event_and_metric_checks_on_fixture(self):
        trace = (1, 2, 3, 4, 2, 2, 0, 5, 1, 4, 3)
        for policy in ("OPT", "FIFO", "LRU", "CLOCK"):
            for capacity in (1, 2, 3, 6):
                checker = StepChecker(trace, capacity, policy, 4)
                result = Simulator().run(trace, capacity, policy, warmup=4,
                                         step_observer=checker.observe, check_invariants=True)
                checker.finish(result)

    def test_checker_rejects_corrupted_event(self):
        trace = (1,)
        step = Simulator().run(trace, 2, "FIFO", capture_steps=True).steps[0]
        bad = replace(step.outcome, events=Events(fifo_enqueues=2))
        with self.assertRaises(ValidationError):
            StepChecker(trace, 2, "FIFO", 0).observe(bad, step.state)

    def test_checker_rejects_corrupted_victim(self):
        trace = (1, 2, 3)
        steps = Simulator().run(trace, 2, "FIFO", capture_steps=True).steps
        checker = StepChecker(trace, 2, "FIFO", 0)
        for step in steps[:2]:
            checker.observe(step.outcome, step.state)
        with self.assertRaises(ValidationError):
            checker.observe(replace(steps[2].outcome, victim=2), steps[2].state)

    def test_checker_rejects_corrupted_clock_hand(self):
        trace = (1,)
        step = Simulator().run(trace, 2, "CLOCK", capture_steps=True).steps[0]
        with self.assertRaises(ValidationError):
            StepChecker(trace, 2, "CLOCK", 0).observe(step.outcome, replace(step.state, hand=0))

    def test_checker_rejects_corrupted_frame_snapshot(self):
        trace = (1,)
        step = Simulator().run(trace, 2, "LRU", capture_steps=True).steps[0]
        with self.assertRaises(ValidationError):
            StepChecker(trace, 2, "LRU", 0).observe(step.outcome, replace(step.state, frames=(1, 1)))

    def test_checker_rejects_corrupted_aggregate_metric(self):
        trace = (1, 2, 1)
        checker = StepChecker(trace, 2, "LRU", 1)
        result = Simulator().run(trace, 2, "LRU", warmup=1, step_observer=checker.observe)
        bad = replace(result, measured=replace(result.measured, faults=result.measured.faults + 1))
        with self.assertRaises(ValidationError):
            checker.finish(bad)

    def test_checker_rejects_corrupted_proxy_column(self):
        trace = (1, 2, 1)
        checker = StepChecker(trace, 2, "LRU", 1)
        result = Simulator().run(trace, 2, "LRU", warmup=1, step_observer=checker.observe)
        row = result.record()
        row["measured_software_updates_per_hit"] = 99
        with self.assertRaises(ValidationError):
            check_record(row, checker.buckets, "injected wrong rate")

    def test_observer_does_not_change_outcomes_and_can_coexist_with_capture(self):
        trace = (1, 2, 3, 1, 2, 4)
        for policy in ("OPT", "FIFO", "LRU", "CLOCK"):
            observations = []
            normal = Simulator().run(trace, 2, policy, capture_steps=True)
            checked = Simulator().run(trace, 2, policy, capture_steps=True,
                                      step_observer=lambda outcome, state: observations.append((outcome, state)))
            self.assertEqual(normal, checked)
            self.assertEqual(observations, [(step.outcome, step.state) for step in checked.steps])

    def test_checker_rejects_incomplete_observation(self):
        trace = (1, 2)
        result = Simulator().run(trace, 2, "FIFO")
        with self.assertRaises(ValidationError):
            StepChecker(trace, 2, "FIFO", 0).finish(result)

    def test_debug_invariant_flag_does_not_change_metrics(self):
        trace = (1, 2, 3, 4, 2, 2, 1)
        for policy in ("OPT", "FIFO", "LRU", "CLOCK"):
            normal = Simulator().run(trace, 3, policy, warmup=2)
            debug = Simulator().run(trace, 3, policy, warmup=2, check_invariants=True)
            self.assertEqual(normal, debug)

    def test_validation_requirements_remain_active_under_optimization(self):
        code = ('from osg_simulator.verification.checks import require, ValidationError\n'
                'try: require(False, "injected failure")\n'
                'except ValidationError: print("detected")\n'
                'else: raise SystemExit(1)\n')
        proc = subprocess.run([sys.executable, "-O", "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "detected")

    def test_suite_loader_rejects_missing_artifacts(self):
        index_path = Path(__file__).resolve().parents[1] / "workloads/index.json"
        if not index_path.exists():
            self.skipTest("materialized suite not included")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "index.json").write_bytes(index_path.read_bytes())
            with self.assertRaises(ValidationError):
                load_suite(output)

    def test_suite_loader_rejects_duplicate_or_changed_index_identity(self):
        index_path = Path(__file__).resolve().parents[1] / "workloads/index.json"
        if not index_path.exists():
            self.skipTest("materialized suite not included")
        index = json.loads(index_path.read_text())
        index["traces"][1]["filename"] = index["traces"][0]["filename"]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "index.json").write_text(json.dumps(index))
            with self.assertRaises(ValidationError):
                load_suite(output)
