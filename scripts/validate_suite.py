"""Run unit, full-suite, integration and fresh-process reproducibility gates."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from osg_simulator.verification.suite import validate_suite
from osg_simulator.verification.reproducibility import validate_reproducibility
from osg_simulator.workloads import specification_hash


def fingerprint(root: Path) -> str:
    digest = hashlib.sha256()
    for folder in ("osg_simulator", "tests", "scripts"):
        for path in sorted((root / folder).rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes())
    config = root / "osg_simulator/config/experimental_specification.json"
    digest.update(config.read_bytes())
    return digest.hexdigest()


def render_report(report: dict) -> str:
    if report["status"] != "passed":
        return f"# Suite Validation Report\n\nStatus: FAILED.\n\n{report.get('error')}\n"
    suite, replay = report["suite"], report["reproducibility"]
    return f'''# Suite Validation Report

The pre-experiment validation gate passed. No research batch CSV collection, statistical analysis or research conclusions were produced.

| Check | Coverage | Outcome |
| --- | --- | --- |
| Unit and regression tests | {report['unit_tests']} tests | Passed |
| Materialized workload suite | 42 traces, all recorded seeds | Passed |
| Stepwise independent policy oracles | {suite['policy_run_checks']:,} runs, all seven frame counts | Passed |
| Reference outcomes, victims, frame states and event counters | {suite['reference_checks']:,} accesses | Passed |
| LRU resident-set inclusion | {suite['lru_stack_inclusion_checks']:,} adjacent-capacity observations | Passed |
| OPT full-trace lower bound | {suite['opt_lower_bound_checks']} trace/capacity configurations | Passed |
| LRU and OPT total-fault monotonicity | {suite['monotonic_curve_checks']} curves | Passed |
| Exhaustive legal-eviction oracle on short trace windows | {suite['exhaustive_short_window_checks']} window/capacity checks | Passed |
| Trace generation in fresh processes | 42 byte-identical artifacts, forward/reverse orders, different hash seeds | Passed |
| CLI and CSV integration | 6 workload families, 12 fresh processes, 24 independently reconciled rows | Passed |
| CSV reproducibility | 6 byte-identical CSV pairs | Passed |

## Evidence and scope

Verification time UTC: {report['verified_at_utc']}. Actual runtime: Python {report['python_version']} on {report['platform']}. Target Python 3.11 grammar is checked by the unit verification script; this environment has not executed Python 3.11.

Specification SHA-256: `{report['specification_sha256']}`.

Source and test SHA-256: `{report['source_sha256']}`.

Suite index byte SHA-256: `{report['suite_index_sha256']}`.

Per-case coverage, trace hashes and integration CSV hashes are stored in `SUITE_VALIDATION.json`. These hashes identify the code and inputs that passed; changes to code, configuration or trace artifacts require rerunning the gate.

The matrix comprises 1,148 research-input checks and 28 W1 validation checks. This is a correctness pass across the full matrix; it does not execute the research export/analysis pipeline or publish comparative findings. Correctness simulation internally observes fault counts but reports coverage rather than workload performance tables.

FIFO reproduces the canonical 9/10 anomaly at three/four frames. Each run starts cold, processes warm-up without a state reset, and checks metadata/rate numerators and denominators against independently counted events. Clock bit/hand states, scan bounds and hardware-hit exclusions are verified. OPT overhead remains an offline diagnostic.

OPT uses a backward next-use oracle independent of production future-position queues. Small windows around trace beginnings, warm-up boundaries, phase changes, hot/scan transitions and trace ends are additionally checked by exhaustive search over legal evictions. Exhaustive checks on isolated windows start cold; they validate algorithm rules, not the original suffix's initial state.

Full-trace OPT bounds and full-trace LRU/OPT monotonicity are enforced. Measured suffix gaps retain their sign. FIFO/Clock monotonicity and arbitrary OPT resident-set inclusion are not asserted. Per-reference stack inclusion is checked for LRU only; deterministic OPT ties do not warrant that assertion.

Reproducibility evidence is within the recorded Python runtime. Different `PYTHONHASHSEED` values and generation orders are exercised; cross-version Python replay is not claimed. Tests improve confidence for the preregistered suite without proving correctness for all possible traces.

## Reproduction

From the extracted project root:

```bash
python scripts/verify.py --full
```

The full gate can take several minutes and prints per-trace progress. It exits nonzero on failure. `python scripts/verify.py` runs the smaller unit/regression gate only. A failing full run replaces this report with a failure record rather than retaining a stale pass.
'''


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite-dir", type=Path, default=ROOT / "workloads")
    args = parser.parse_args()
    directory = args.suite_dir.resolve()
    started = time.perf_counter()
    report = {"schema_version": "1.0", "status": "failed", "ready_for_experiment": False,
              "verified_at_utc": datetime.now(timezone.utc).isoformat(),
              "python_version": platform.python_version(),
              "platform": f"{platform.system()} {platform.machine()}",
              "specification_sha256": specification_hash(), "source_sha256": fingerprint(ROOT)}
    failure = None
    try:
        print("Running unit and regression gate...", flush=True)
        unit = subprocess.run([sys.executable, "scripts/verify.py"], cwd=ROOT,
                              capture_output=True, text=True, timeout=120)
        if unit.returncode:
            raise RuntimeError(unit.stdout + unit.stderr)
        report["unit_tests"] = int(re.search(r"Ran (\d+) tests", unit.stdout + unit.stderr).group(1))
        print(f"Unit gate passed: {report['unit_tests']} tests.", flush=True)
        report["suite"] = validate_suite(directory, progress=lambda msg: print(msg, flush=True))
        print("Checking fresh-process reproducibility and CLI/CSV integration...", flush=True)
        report["reproducibility"] = validate_reproducibility(ROOT, directory)
        report["suite_index_sha256"] = hashlib.sha256((directory / "index.json").read_bytes()).hexdigest()
        if fingerprint(ROOT) != report["source_sha256"]:
            raise RuntimeError("source or configuration changed during validation")
        report["status"], report["ready_for_experiment"] = "passed", True
    except Exception as exc:
        failure = exc
        report["error"] = f"{type(exc).__name__}: {exc}"
    report["elapsed_seconds_diagnostic"] = time.perf_counter() - started
    (ROOT / "docs/SUITE_VALIDATION.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (ROOT / "docs/SUITE_VALIDATION.md").write_text(render_report(report), encoding="utf-8")
    if failure is not None:
        print(f"VALIDATION FAILED: {report['error']}", file=sys.stderr)
        raise SystemExit(1)
    print("FULL VALIDATION PASSED: ready for the research experiment.", flush=True)


if __name__ == "__main__":
    main()
