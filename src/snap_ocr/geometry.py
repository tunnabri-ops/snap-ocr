"""Screen-region math for the drag-to-select overlay."""
from __future__ import annotations

from dataclasses import dataclass

MIN_REGION_PX = 8


@dataclass(frozen=True)
class Region:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def is_valid(self, min_px: int = MIN_REGION_PX) -> bool:
        return self.width >= min_px and self.height >= min_px

    def as_mss_monitor(self) -> dict:
        return {
            "left": self.left,
            "top": self.top,
            "width": self.width,
            "height": self.height,
        }


def region_from_drag(x1: int, y1: int, x2: int, y2: int) -> Region:
    """Normalize a drag in any direction into a Region."""
    left, right = sorted((int(x1), int(x2)))
    top, bottom = sorted((int(y1), int(y2)))
    return Region(left=left, top=top, width=right - left, height=bottom - top)


def clamp_region(region: Region, screen_width: int, screen_height: int) -> Region:
    """Keep a region inside the screen bounds (never negative size)."""
    left = max(0, min(region.left, screen_width))
    top = max(0, min(region.top, screen_height))
    right = max(left, min(region.right, screen_width))
    bottom = max(top, min(region.bottom, screen_height))
    return Region(left=left, top=top, width=right - left, height=bottom - top)
