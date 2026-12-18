"""OSG202 trace-driven replacement simulator, protocol version 1.0."""
from .engine import Simulator, SimulationResult, Metrics, compare, create_policy
from .policy import ReplacementPolicy
from .policies import ClockPolicy, FIFOPolicy, LRUPolicy, OPTPolicy
from .types import AccessResult, Events, PolicyState
from .instrumentation import Instrumentation
from .overhead import OverheadProxies
from .workloads import (WorkloadTrace, generate_workload, generate_suite,
                        generate_w1, generate_w2, generate_w3, generate_w4,
                        generate_w5, generate_w6)
from .experiment import compare_workload

__version__ = "1.2.0"
__all__ = ["Simulator", "SimulationResult", "Metrics", "compare", "create_policy",
           "ReplacementPolicy", "ClockPolicy", "FIFOPolicy", "LRUPolicy", "OPTPolicy",
           "AccessResult", "Events", "PolicyState", "Instrumentation", "OverheadProxies",
           "WorkloadTrace", "generate_workload", "generate_suite", "generate_w1", "generate_w2",
           "generate_w3", "generate_w4", "generate_w5", "generate_w6", "compare_workload"]
