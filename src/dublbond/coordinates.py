"""Independently reversible coordinate normalization for source geometry."""

from dataclasses import dataclass
from math import isfinite
from typing import Self

from .models import Point2D


@dataclass(frozen=True, slots=True)
class CoordinateFrame:
    """Map source units to a y-up Cartesian frame with longest extent one."""

    bounds: tuple[float, float, float, float]
    source_y_down: bool
    scale: float

    @classmethod
    def from_bounds(
        cls,
        bounds: tuple[float, float, float, float],
        *,
        source_y_down: bool,
        point_scale: float = 1.0,
    ) -> Self:
        """Create a frame, using point_scale for a zero-extent point."""
        left, bottom_or_top, right, top_or_bottom = bounds
        if not all(map(isfinite, bounds)) or right < left or top_or_bottom < bottom_or_top:
            raise ValueError("Expected finite bounds in ascending coordinate order.")
        if not isfinite(point_scale) or point_scale <= 0:
            raise ValueError("Point scale must be finite and positive.")
        extent = max(right - left, top_or_bottom - bottom_or_top)
        if not isfinite(extent):
            raise ValueError("Source extent is too large.")
        return cls(bounds, source_y_down, extent or point_scale)

    def normalize(self, point: Point2D) -> Point2D:
        """Convert source coordinates to normalized Cartesian coordinates."""
        left, min_y, _, max_y = self.bounds
        x, y = point
        return (x - left) / self.scale, (
            (max_y - y) if self.source_y_down else (y - min_y)
        ) / self.scale

    def denormalize(self, point: Point2D) -> Point2D:
        """Restore source coordinates from normalized Cartesian coordinates."""
        left, min_y, _, max_y = self.bounds
        x, y = point
        return (
            left + x * self.scale,
            max_y - y * self.scale if self.source_y_down else min_y + y * self.scale,
        )
