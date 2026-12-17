"""World (mm, y up) ↔ screen (px, y down) mapping. Pure Python, no Qt, easy to test."""

import math
from dataclasses import dataclass

MIN_SCALE: float = 0.3  # px per mm
MAX_SCALE: float = 60.0


@dataclass
class ViewTransform:
    """Camera of the canvas: which world point sits in the middle, and how zoomed in.

    screen_x = width/2  + (x - center_x) * scale
    screen_y = height/2 - (y - center_y) * scale      (y axis flipped)
    """

    width: int = 800
    height: int = 600
    scale: float = 2.0  # px per mm
    center_x: float = 0.0
    center_y: float = 0.0

    def to_screen(self, x: float, y: float) -> tuple[float, float]:
        return (
            self.width / 2 + (x - self.center_x) * self.scale,
            self.height / 2 - (y - self.center_y) * self.scale,
        )

    def to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return (
            self.center_x + (sx - self.width / 2) / self.scale,
            self.center_y - (sy - self.height / 2) / self.scale,
        )

    def world_rect(self) -> tuple[float, float, float, float]:
        """Visible area as (x_min, y_min, x_max, y_max) in mm."""
        x0, y1 = self.to_world(0, 0)
        x1, y0 = self.to_world(self.width, self.height)
        return (x0, y0, x1, y1)

    def zoom_at(self, sx: float, sy: float, factor: float) -> None:
        """Zoom by factor, keeping the world point under (sx, sy) fixed on screen."""
        wx, wy = self.to_world(sx, sy)
        self.scale = min(MAX_SCALE, max(MIN_SCALE, self.scale * factor))
        # Re-centre so that (wx, wy) maps to (sx, sy) again
        self.center_x = wx - (sx - self.width / 2) / self.scale
        self.center_y = wy + (sy - self.height / 2) / self.scale

    def pan(self, dx_px: float, dy_px: float) -> None:
        """Move the content by a screen-space delta (like dragging paper)."""
        self.center_x -= dx_px / self.scale
        self.center_y += dy_px / self.scale

    def fit(self, x_min: float, y_min: float, x_max: float, y_max: float, margin_px: float = 40) -> None:
        """Zoom and centre so that the given world rectangle is fully visible."""
        usable_w = max(1.0, self.width - 2 * margin_px)
        usable_h = max(1.0, self.height - 2 * margin_px)
        span_x = max(1e-6, x_max - x_min)
        span_y = max(1e-6, y_max - y_min)
        self.scale = min(MAX_SCALE, max(MIN_SCALE, min(usable_w / span_x, usable_h / span_y)))
        self.center_x = (x_min + x_max) / 2
        self.center_y = (y_min + y_max) / 2


def nice_step(raw: float) -> float:
    """Round a raw grid spacing up to 1, 2 or 5 × 10^n (the steps people read easily)."""
    if raw <= 0:
        raise ValueError("raw step must be positive")
    exponent = math.floor(math.log10(raw))
    base = 10**exponent
    for multiplier in (1, 2, 5, 10):
        if raw <= multiplier * base * (1 + 1e-9):
            return multiplier * base
    return 10 * base  # pragma: no cover - loop always returns
