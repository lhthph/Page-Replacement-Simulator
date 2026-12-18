"""Exactly the six preregistered workloads; fixed parameters, local RNGs."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import shutil

from .policy import nonnegative_int

WORKLOAD_IDS = ("W1", "W2", "W3", "W4", "W5", "W6")
GENERATOR_VERSION = "1.0"
ARTIFACT_SCHEMA_VERSION = "1.0"


def load_specification() -> dict:
    """Return a new copy of the canonical, bundled configuration."""
    path = Path(__file__).parent / "config" / "experimental_specification.json"
    return json.loads(path.read_text(encoding="utf-8"))


def trace_hash(pages: tuple[int, ...]) -> str:
    return hashlib.sha256(json.dumps(pages, separators=(",", ":")).encode()).hexdigest()


def specification_hash() -> str:
    # Implementation status does not change the experiment's configuration identity.
    spec = load_specification()
    spec.pop("status", None)
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Segment:
    start: int
    stop: int
    kind: str
    ordinal: int


@dataclass(frozen=True, slots=True)
class WorkloadTrace:
    workload_id: str
    seed: int | None
    pages: tuple[int, ...]
    warmup: int
    validation_only: bool
    segments: tuple[Segment, ...]
    parameters_json: str
    python_version: str

    @property
    def trace_sha256(self) -> str:
        return trace_hash(self.pages)

    @property
    def measured_references(self) -> int:
        return len(self.pages) - self.warmup

    @property
    def filename(self) -> str:
        suffix = f"seed_{self.seed:02d}" if self.seed is not None else "deterministic"
        return f"{self.workload_id}_{suffix}.json"

    def to_dict(self) -> dict:
        return {"schema_version": ARTIFACT_SCHEMA_VERSION,
                "generator_version": GENERATOR_VERSION,
                "specification_sha256": specification_hash(),
                "workload_id": self.workload_id, "seed": self.seed,
                "python_version": self.python_version,
                "parameters": json.loads(self.parameters_json),
                "length": len(self.pages), "warmup": self.warmup,
                "measured_references": self.measured_references,
                "validation_only": self.validation_only,
                "trace_sha256": self.trace_sha256,
                "segments": [{"start": s.start, "stop": s.stop,
                              "kind": s.kind, "ordinal": s.ordinal} for s in self.segments],
                "pages": list(self.pages)}


def _parameters(workload_id: str, spec: dict) -> dict:
    definition = dict(spec["workloads"][workload_id])
    definition["length"] = definition.get("length", spec["trace_length"])
    definition["warmup"] = definition.get("warmup", spec["warmup_references"])
    if workload_id in ("W2", "W3"):
        definition["page_ids"] = list(range(definition["pages"]))
    elif workload_id == "W4":
        definition["page_ids"] = list(range(definition["working_set_pages"]))
    elif workload_id == "W5":
        k = definition["pages_per_phase"]
        definition["phase_page_ids"] = [list(range(i * k, (i + 1) * k))
                                        for i in range(definition["phases"])]
    elif workload_id == "W6":
        hot = definition["hot_pages"]
        definition["hot_page_ids"] = list(range(hot))
        definition["scan_page_ids"] = list(range(hot, hot + definition["scan_pages"]))
    return definition


def _check_identity(workload_id: str, seed: int | None, spec: dict) -> None:
    if workload_id not in WORKLOAD_IDS:
        raise ValueError(f"workload_id must be one of {WORKLOAD_IDS}")
    if spec["workloads"][workload_id]["stochastic"]:
        nonnegative_int(seed, "seed")
        if seed not in spec["seed_ids"]:
            raise ValueError("preregistered stochastic seeds must be in 0..9")
    elif seed is not None:
        raise ValueError(f"{workload_id} is deterministic; seed must be None")


class _FiniteZipf:
    """Truncated Zipf categorical distribution over the declared finite page set."""
    def __init__(self, pages: tuple[int, ...], alpha: float) -> None:
        self.pages = pages
        weights = [(i + 1) ** (-alpha) for i in range(len(pages))]
        total = math.fsum(weights)
        self.cdf = [math.fsum(weights[:i + 1]) / total for i in range(len(pages))]
        self.cdf[-1] = 1.0

    def draw(self, rng: random.Random) -> int:
        return self.pages[bisect_right(self.cdf, rng.random())]


def generate_workload(workload_id: str, seed: int | None = None) -> WorkloadTrace:
    spec = load_specification()
    _check_identity(workload_id, seed, spec)
    parameters = _parameters(workload_id, spec)
    n = parameters["length"]
    rng = random.Random(seed) if seed is not None else None
    segments = []
    if workload_id == "W1":
        pages = list(parameters["trace"])
        segments.append(Segment(0, n, "belady_validation", 0))
    elif workload_id == "W2":
        assert rng is not None
        pages = [rng.randrange(parameters["pages"]) for _ in range(n)]
        segments.append(Segment(0, n, "uniform", 0))
    elif workload_id == "W3":
        assert rng is not None
        sampler = _FiniteZipf(tuple(parameters["page_ids"]), parameters["alpha"])
        pages = [sampler.draw(rng) for _ in range(n)]
        segments.append(Segment(0, n, "zipf", 0))
    elif workload_id == "W4":
        pages = [i % parameters["working_set_pages"] for i in range(n)]
        segments.append(Segment(0, n, "cycle", 0))
    elif workload_id == "W5":
        assert rng is not None
        pages = []
        for phase, ids in enumerate(parameters["phase_page_ids"]):
            sampler = _FiniteZipf(tuple(ids), parameters["alpha"])
            start = len(pages)
            pages.extend(sampler.draw(rng) for _ in range(parameters["phase_length"]))
            segments.append(Segment(start, len(pages), "phase_zipf", phase))
    else:  # W6
        assert rng is not None
        sampler = _FiniteZipf(tuple(parameters["hot_page_ids"]), parameters["alpha"])
        pages = []
        block = 0
        while len(pages) < n:
            start = len(pages)
            count = min(parameters["hot_references_per_scan"], n - start)
            pages.extend(sampler.draw(rng) for _ in range(count))
            segments.append(Segment(start, len(pages), "hot_zipf", block))
            if len(pages) == n:
                break
            start = len(pages)
            pages.extend(parameters["scan_page_ids"][:n - start])
            segments.append(Segment(start, len(pages), "scan", block))
            block += 1
    return WorkloadTrace(workload_id, seed, tuple(pages), parameters["warmup"],
                         parameters.get("validation_only", False), tuple(segments),
                         json.dumps(parameters, sort_keys=True, separators=(",", ":")),
                         platform.python_version())


def generate_w1() -> WorkloadTrace:
    return generate_workload("W1")


def generate_w2(seed: int) -> WorkloadTrace:
    return generate_workload("W2", seed)


def generate_w3(seed: int) -> WorkloadTrace:
    return generate_workload("W3", seed)


def generate_w4() -> WorkloadTrace:
    return generate_workload("W4")


def generate_w5(seed: int) -> WorkloadTrace:
    return generate_workload("W5", seed)


def generate_w6(seed: int) -> WorkloadTrace:
    return generate_workload("W6", seed)


def generate_suite() -> tuple[WorkloadTrace, ...]:
    spec = load_specification()
    return tuple(generate_workload(workload_id, seed)
                 for workload_id in WORKLOAD_IDS
                 for seed in (spec["seed_ids"] if spec["workloads"][workload_id]["stochastic"]
                              else [None]))


def save_workload(trace: WorkloadTrace, path: Path | str) -> None:
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(trace.to_dict(), stream, separators=(",", ":"))
        stream.write("\n")


def save_suite(directory: Path | str) -> dict:
    directory = Path(directory)
    traces = generate_suite()
    directory.mkdir(parents=True, exist_ok=False)
    try:
        entries = []
        for trace in traces:
            save_workload(trace, directory / trace.filename)
            entries.append({k: v for k, v in trace.to_dict().items() if k != "pages"}
                           | {"filename": trace.filename})
        index = {"schema_version": ARTIFACT_SCHEMA_VERSION,
                 "specification_sha256": specification_hash(), "trace_count": len(traces),
                 "reference_count": sum(len(t.pages) for t in traces),
                 "traces": entries}
        with (directory / "index.json").open("x", encoding="utf-8") as stream:
            json.dump(index, stream, indent=2)
        return index
    except BaseException:
        # This directory was created exclusively by this call.
        shutil.rmtree(directory)
        raise


def workload_from_dict(data: dict) -> WorkloadTrace:
    """Read and check an exported artifact's schema, configuration and trace hash."""
    spec = load_specification()
    try:
        workload_id, seed = data["workload_id"], data["seed"]
        _check_identity(workload_id, seed, spec)
        parameters = _parameters(workload_id, spec)
        if (data["schema_version"] != ARTIFACT_SCHEMA_VERSION
                or data["generator_version"] != GENERATOR_VERSION
                or data["specification_sha256"] != specification_hash()
                or data["parameters"] != parameters):
            raise ValueError("workload schema or preregistered configuration mismatch")
        if not isinstance(data["pages"], list):
            raise ValueError("workload pages must be a JSON array")
        pages = tuple(data["pages"])
        for page in pages:
            nonnegative_int(page, "page")
        if (len(pages) != parameters["length"] or data["length"] != len(pages)
                or data["warmup"] != parameters["warmup"]
                or data["measured_references"] != len(pages) - parameters["warmup"]
                or data["validation_only"] is not parameters.get("validation_only", False)
                or data["trace_sha256"] != trace_hash(pages)):
            raise ValueError("workload length, warmup, validation flag or hash mismatch")
        segments = tuple(Segment(**entry) for entry in data["segments"])
        # Deterministic metadata layout is independent of pseudorandom samples.
        template = generate_workload(workload_id, seed)
        if segments != template.segments:
            raise ValueError("workload segment boundaries mismatch")
        # Verify the materialized samples exactly under the recorded implementation.
        # Replaying also guards against a recomputed hash on a changed trace.
        if pages != template.pages:
            raise ValueError("workload does not reproduce its recorded seed and generator")
        if not isinstance(data["python_version"], str):
            raise ValueError("python_version must be a string")
        return WorkloadTrace(workload_id, seed, pages, parameters["warmup"],
                             parameters.get("validation_only", False), segments,
                             template.parameters_json, data["python_version"])
    except (KeyError, TypeError) as exc:
        raise ValueError("malformed workload artifact") from exc
