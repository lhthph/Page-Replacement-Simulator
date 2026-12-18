"""Common collector, independent of replacement-policy implementation."""
from dataclasses import fields

from .metrics import Metrics
from .policy import nonnegative_int
from .types import AccessResult, Events


class Instrumentation:
    def __init__(self, warmup: int) -> None:
        self.warmup_references = nonnegative_int(warmup, "warmup")
        self.total = Metrics()
        self.warmup = Metrics()
        self.measured = Metrics()

    def observe(self, outcome: AccessResult) -> None:
        if type(outcome.index) is not int or outcome.index != self.total.references:
            raise ValueError("instrumentation requires consecutive indices starting at zero")
        if type(outcome.hit) is not bool or (outcome.hit and outcome.victim is not None):
            raise ValueError("invalid hit/victim outcome")
        nonnegative_int(outcome.page, "page")
        if outcome.victim is not None:
            nonnegative_int(outcome.victim, "victim")
        if not isinstance(outcome.events, Events):
            raise ValueError("instrumentation requires an Events record")
        for field in fields(Events):
            nonnegative_int(getattr(outcome.events, field.name), field.name)
        self.total = self.total.add(outcome)
        if outcome.index < self.warmup_references:
            self.warmup = self.warmup.add(outcome)
        else:
            self.measured = self.measured.add(outcome)
