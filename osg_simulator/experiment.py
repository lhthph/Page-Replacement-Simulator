"""Bind preregistered trace metadata to metrics for one frame allocation."""
from .engine import compare
from .workloads import (GENERATOR_VERSION, WorkloadTrace, load_specification,
                        specification_hash, workload_from_dict)


def compare_workload(workload: WorkloadTrace, capacity: int) -> tuple[dict, ...]:
    workload = workload_from_dict(workload.to_dict())
    spec = load_specification()
    if type(capacity) is not int or capacity not in spec["frame_counts"]:
        raise ValueError("frame count is outside the preregistered allocations")
    results = compare(workload.pages, capacity, warmup=workload.warmup)
    rows = []
    for result in results:
        row = result.record(workload_id=workload.workload_id, seed=workload.seed,
                            config_id="OSG202_preregistered_v1", opt=results[0])
        row.update({"validation_only": workload.validation_only,
                    "generator_version": GENERATOR_VERSION,
                    "specification_sha256": specification_hash(),
                    "generator_python_version": workload.python_version,
                    "workload_parameters_json": workload.parameters_json})
        rows.append(row)
    return tuple(rows)
