"""Deterministic search presets and shared generation/evaluation accounting."""

from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic
from typing import Literal

from .config import OptimizationSettings

type Termination = Literal["budget", "cancelled", "time_limit", "finished", "stagnated"]


@dataclass(frozen=True, slots=True)
class Effort:
    """Resolved search limits for one run."""

    beam_width: int
    iterations: int
    evaluations: int
    coordinate_evaluations: int


PRESETS = {
    "quick": Effort(3, 5, 100, 8),
    "standard": Effort(8, 20, 1000, 24),
    "thorough": Effort(20, 50, 5000, 80),
    "custom": Effort(8, 20, 1000, 24),
}


def resolve_effort(settings: OptimizationSettings) -> Effort:
    """Resolve presets and explicit overrides into fixed limits."""
    default = PRESETS[settings.effort]
    return Effort(
        settings.beam_width or default.beam_width,
        settings.iterations or default.iterations,
        settings.evaluation_budget or default.evaluations,
        settings.coordinate_budget
        if settings.coordinate_budget is not None
        else default.coordinate_evaluations,
    )


@dataclass(slots=True)
class Budget:
    """One counter for initial attempts and edits, plus a separate coordinate limit."""

    limits: Effort
    cancellation: Callable[[], bool] | None = None
    time_limit: float | None = None
    progress: Callable[[int, int], None] | None = None
    attempted: int = 0
    refined: int = 0
    reason: Termination | None = None
    started: float = field(default_factory=monotonic)

    def stopped(self) -> bool:
        """Check cooperative stop conditions without spending an evaluation."""
        if self.cancellation is not None and self.cancellation():
            self.reason = "cancelled"
        elif self.time_limit is not None and monotonic() - self.started >= self.time_limit:
            self.reason = "time_limit"
        return self.reason is not None

    def consume(self) -> bool:
        """Spend one discrete attempt, including failures and duplicates."""
        if self.stopped():
            return False
        if self.attempted >= self.limits.evaluations:
            self.reason = "budget"
            return False
        self.attempted += 1
        if self.progress is not None:
            self.progress(self.attempted, self.limits.evaluations)
        return True

    def consume_coordinates(self) -> bool:
        """Spend one independent continuous trial."""
        if (
            self.reason in {"cancelled", "time_limit"}
            or self.refined >= self.limits.coordinate_evaluations
        ):
            return False
        self.stopped()
        if self.reason in {"cancelled", "time_limit"}:
            return False
        self.refined += 1
        return True
