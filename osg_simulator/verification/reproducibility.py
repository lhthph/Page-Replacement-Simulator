"""Fresh-process generation and CLI-to-CSV integration validation."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .checks import StepChecker, check_record, require, scalar_equal
from .oracles import reference_steps
from ..workloads import workload_from_dict


def run_process(root: Path, args: list[str], hash_seed: str):
    env = dict(os.environ, PYTHONHASHSEED=hash_seed)
    proc = subprocess.run([sys.executable, *args], cwd=root, env=env,
                          capture_output=True, text=True, timeout=120)
    require(proc.returncode == 0, f"fresh process failed: {proc.stderr}")
    return proc


def validate_reproducibility(root: Path, directory: Path) -> dict:
    a = json.loads(run_process(root, ["scripts/replay_manifest.py", "--order", "forward"], "1").stdout)
    b = json.loads(run_process(root, ["scripts/replay_manifest.py", "--order", "reverse"], "937").stdout)
    scalar_equal(a, b, "fresh-process forward/reverse trace manifests")
    scalar_equal(len(a), 42, "replayed trace coverage")
    for filename, expected in a.items():
        digest = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
        scalar_equal(digest, expected["artifact_bytes_sha256"], f"{filename} saved artifact bytes")
    csv_digests = {}
    with tempfile.TemporaryDirectory(prefix="osg-validation-") as tmp:
        for workload_id in ("W1", "W2", "W3", "W4", "W5", "W6"):
            filename = (f"{workload_id}_deterministic.json" if workload_id in ("W1", "W4")
                        else f"{workload_id}_seed_00.json")
            artifact = directory / filename
            outputs = []
            for repetition, hash_seed in enumerate(("2", "941")):
                output = Path(tmp) / f"{workload_id}_{repetition}.csv"
                run_process(root, ["-m", "osg_simulator", "run", str(artifact),
                                   "--frames", "6", "--output", str(output)], hash_seed)
                outputs.append(output)
            scalar_equal(outputs[0].read_bytes(), outputs[1].read_bytes(), f"{workload_id} CSV bytes replay")
            csv_digests[workload_id] = hashlib.sha256(outputs[0].read_bytes()).hexdigest()
            with outputs[0].open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            scalar_equal([r["policy"] for r in rows], ["OPT", "FIFO", "LRU", "CLOCK"], "CSV policy rows")
            workload = workload_from_dict(json.loads(artifact.read_text(encoding="utf-8")))
            expected_faults = {}
            for row in rows:
                scalar_equal(row["workload_id"], workload_id, "CSV workload ID")
                scalar_equal(row["seed"], "" if workload.seed is None else str(workload.seed), "CSV seed")
                scalar_equal(row["trace_sha256"], workload.trace_sha256, "CSV trace hash")
                scalar_equal(row["validation_only"], str(workload.validation_only), "CSV validation flag")
                scalar_equal(row["online_overhead_applicable"], str(row["policy"] != "OPT"), "CSV overhead flag")
                checker = StepChecker(workload.pages, 6, row["policy"], workload.warmup)
                # Recount the oracle independently; no engine callback is needed here.
                from .checks import accumulate
                for index, expected in enumerate(reference_steps(workload.pages, 6, row["policy"])):
                    accumulate(checker.buckets["total"], expected)
                    accumulate(checker.buckets["warmup" if index < workload.warmup else "measured"], expected)
                typed = dict(row)
                for key in row:
                    if key.startswith(("total_", "warmup_", "measured_")):
                        if key == "warmup_references":
                            typed[key] = int(row[key])
                        elif "rate" in key or "ratio" in key or "_per_" in key:
                            typed[key] = float(row[key])
                        else:
                            typed[key] = int(row[key])
                check_record(typed, checker.buckets, f"{workload_id} integration {row['policy']}")
                expected_faults[row["policy"]] = (checker.buckets["total"]["faults"],
                                                  checker.buckets["measured"]["faults"])
                scalar_equal(int(row["warmup_references"]), workload.warmup, "CSV automatic warmup")
            for row in rows:
                total, measured = expected_faults[row["policy"]]
                scalar_equal(int(row["total_gap_to_opt"]), total - expected_faults["OPT"][0], "CSV total gap")
                scalar_equal(int(row["measured_gap_to_opt"]), measured - expected_faults["OPT"][1], "CSV signed gap")
    return {"status": "passed", "fresh_generation_processes": 2,
            "trace_byte_replay_checks": 42, "generation_orders": ["forward", "reverse"],
            "generation_hash_seeds": [1, 937], "cli_processes": 12,
            "cli_families_checked": 6, "csv_byte_replay_checks": 6,
            "csv_independent_metric_rows_checked": 24, "csv_sha256": csv_digests}
