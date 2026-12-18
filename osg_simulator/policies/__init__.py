from .fifo import FIFOPolicy
from .lru import LRUPolicy
from .clock import ClockPolicy
from .opt import OPTPolicy

__all__ = ["FIFOPolicy", "LRUPolicy", "ClockPolicy", "OPTPolicy"]
