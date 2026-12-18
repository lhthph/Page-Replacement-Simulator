import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CLITests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-m", "osg_simulator", *map(str, args)],
                              capture_output=True, text=True)

    def test_validate_command(self):
        proc = self.invoke("validate")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(all(json.loads(proc.stdout).values()))

    def test_csv_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            trace = Path(folder) / "trace.json"
            output = Path(folder) / "raw.csv"
            trace.write_text("[1,2,3,4,1,2,5,1,2,3,4,5]")
            args = ("run", trace, "--frames", "3", "--seed", "17", "--workload-id", "W1",
                    "--config-id", "validation", "--output", output)
            proc = self.invoke(*args)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with output.open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 4)
            self.assertEqual([int(r["measured_faults"]) for r in rows], [7, 9, 10, 9])
            self.assertEqual({r["seed"] for r in rows}, {"17"})
            self.assertEqual({r["workload_id"] for r in rows}, {"W1"})
            self.assertEqual(len({r["trace_sha256"] for r in rows}), 1)
            before = output.read_bytes()
            self.assertNotEqual(self.invoke(*args).returncode, 0)
            self.assertEqual(before, output.read_bytes())

    def test_malformed_trace_json(self):
        with tempfile.TemporaryDirectory() as folder:
            trace = Path(folder) / "bad.json"
            for text in ('{"0":1}', '[true]', '[1,', '[-1]'):
                trace.write_text(text)
                self.assertEqual(self.invoke("run", trace, "--frames", "3").returncode, 2)

    def test_generate_and_run_workload_artifact(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "W4.json"
            proc = self.invoke("generate", "--workload", "W4", "--output", path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            proc = self.invoke("run", path, "--frames", "8")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual([r["measured_faults"] for r in json.loads(proc.stdout)], [0] * 4)
            proc = self.invoke("run", path, "--frames", "8", "--warmup", "0")
            self.assertEqual(proc.returncode, 2)
            before = path.read_bytes()
            proc = self.invoke("generate", "--workload", "W4", "--output", path)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(before, path.read_bytes())

    def test_generate_suite_command(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "suite"
            proc = self.invoke("generate-suite", "--output", output)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["trace_count"], 42)
            self.assertEqual(len(list(output.glob("W*.json"))), 42)
            self.assertEqual(self.invoke("generate-suite", "--output", output).returncode, 2)
