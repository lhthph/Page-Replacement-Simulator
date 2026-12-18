"""Replay all trace artifacts in a fresh process and selectable generation order."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from osg_simulator.workloads import generate_workload, load_specification, WORKLOAD_IDS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--order", choices=("forward", "reverse"), required=True)
    args = parser.parse_args()
    spec = load_specification()
    identities = [(name, seed) for name in WORKLOAD_IDS
                  for seed in (spec["seed_ids"] if spec["workloads"][name]["stochastic"] else [None])]
    if args.order == "reverse":
        identities.reverse()
    manifest = {}
    for name, seed in identities:
        trace = generate_workload(name, seed)
        artifact_bytes = (json.dumps(trace.to_dict(), separators=(",", ":")) + "\n").encode()
        manifest[trace.filename] = {"trace_sha256": trace.trace_sha256,
                                    "artifact_bytes_sha256": hashlib.sha256(artifact_bytes).hexdigest()}
    print(json.dumps(manifest, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
