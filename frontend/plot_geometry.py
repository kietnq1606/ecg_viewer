"""Pure geometry utilities for the screen plot, independently testable."""

import math
from backend.constants import TRIGGER_RADIUS


def visible_start_for_event(time_s, radius, row_seconds, view_rows, row_count):
    # Make room for the full highlight, and show context around shorter events.
    lead = max(radius, (view_rows - 1) * row_seconds / 2)
    row = math.floor(max(0, time_s - lead) / row_seconds)
    return min(row, max(0, row_count - view_rows))


def hatch_segments(left, right, top, bottom, spacing=18):
    """Clip diagonal stripe endpoints to the exact highlight rectangle."""
    h = bottom - top
    if h <= 0 or spacing <= 0:
        return
    x = left - h
    while x < right:
        lo = max(0, (left - x) / h)
        hi = min(1, (right - x) / h)
        if lo < hi:
            yield (x + lo * h, bottom - lo * h, x + hi * h, bottom - hi * h)
        x += spacing


def visible_start_for_trigger(time_s, row_seconds, view_rows, row_count):
    return visible_start_for_event(
        time_s, TRIGGER_RADIUS, row_seconds, view_rows, row_count
    )
