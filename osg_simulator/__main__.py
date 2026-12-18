"""Generate preregistered workloads and compare policies on materialized traces."""
import argparse
import csv
import json
from pathlib import Path

from .engine import compare
from .validation import validate_core
from .experiment import compare_workload
from .workloads import (WORKLOAD_IDS, generate_workload, save_workload, save_suite,
                        workload_from_dict)


def main() -> None:
    parser = argparse.ArgumentParser(description="OSG202 page replacement core")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="run the quick correctness gate")
    generate = sub.add_parser("generate", help="materialize one fixed workload")
    generate.add_argument("--workload", choices=WORKLOAD_IDS, required=True)
    generate.add_argument("--seed", type=int)
    generate.add_argument("--output", type=Path, required=True)
    suite = sub.add_parser("generate-suite", help="materialize the 42 preregistered traces")
    suite.add_argument("--output", type=Path, required=True, help="new output directory")
    run = sub.add_parser("run", help="compare four policies on an existing JSON trace")
    run.add_argument("trace", type=Path, help="JSON array or exported workload artifact")
    run.add_argument("--frames", type=int, required=True)
    run.add_argument("--warmup", type=int)
    run.add_argument("--workload-id")
    run.add_argument("--config-id")
    run.add_argument("--seed", type=int)
    run.add_argument("--output", type=Path, help="new CSV path; existing files are never overwritten")
    args = parser.parse_args()
    if args.command == "validate":
        print(json.dumps(validate_core(), indent=2))
        return
    try:
        if args.command == "generate":
            workload = generate_workload(args.workload, args.seed)
            save_workload(workload, args.output)
            print(json.dumps({"workload_id": workload.workload_id, "seed": workload.seed,
                              "length": len(workload.pages), "warmup": workload.warmup,
                              "trace_sha256": workload.trace_sha256}, indent=2))
            return
        if args.command == "generate-suite":
            index = save_suite(args.output)
            print(json.dumps({k: v for k, v in index.items() if k != "traces"}, indent=2))
            return
        trace = json.loads(args.trace.read_text(encoding="utf-8"))
        if isinstance(trace, dict):
            workload = workload_from_dict(trace)
            for argument, recorded, label in ((args.warmup, workload.warmup, "warmup"),
                                             (args.seed, workload.seed, "seed"),
                                             (args.workload_id, workload.workload_id, "workload ID")):
                if argument is not None and argument != recorded:
                    raise ValueError(f"cannot override preregistered artifact {label}")
            if args.config_id is not None and args.config_id != "OSG202_preregistered_v1":
                raise ValueError("cannot override preregistered configuration ID")
            rows = compare_workload(workload, args.frames)
        elif isinstance(trace, list):
            results = compare(trace, args.frames, warmup=args.warmup if args.warmup is not None else 0)
            rows = [r.record(workload_id=args.workload_id or "manual", seed=args.seed,
                             config_id=args.config_id or "manual", opt=results[0]) for r in results]
        else:
            raise ValueError("trace JSON must be an array or exported workload object")
        if args.output is not None:
            with args.output.open("x", newline="", encoding="utf-8") as out:
                writer = csv.DictWriter(out, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        print(json.dumps([{k: row[k] for k in
                         ("policy", "frames", "measured_faults", "measured_hits",
                          "measured_fault_rate", "measured_gap_to_opt")}
                         for row in rows], indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
