"""Sorted range, annotation and summary helpers used by both GUI and PDF."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import numpy as np
from .models import PostureSegment
from .constants import (
    POSTURES,
    PACKET_S,
    EventKind,
    EVENT_STYLES,
    HIGHLIGHT_KINDS,
    MAX_EVENT_RADIUS,
)


@dataclass(frozen=True)
class HighlightRegion:
    start_s: float
    end_s: float
    kinds: tuple[EventKind, ...]


@dataclass(frozen=True)
class Marker:
    time_s: float
    label: str
    color: str
    background: str
    priority: int = 1


def _range(events, start_s, end_s):
    a = bisect_left(events, start_s, key=lambda t: t.time_s)
    b = bisect_left(events, end_s, key=lambda t: t.time_s)
    return events[a:b]


def get_events_in_range(rec, start_s, end_s):
    return _range(rec.events, start_s, end_s)


def get_triggers_in_range(rec, start_s, end_s):
    return [
        e
        for e in get_events_in_range(rec, start_s, end_s)
        if e.kind == EventKind.ABNORMAL
    ]


def get_reconnections_in_range(rec, start_s, end_s):
    return _range(rec.reconnections, start_s, end_s)


def get_discontinuities_in_range(rec, start_s, end_s):
    a = bisect_left(rec.discontinuities_s, start_s)
    b = bisect_left(rec.discontinuities_s, end_s)
    return rec.discontinuities_s[a:b]


def get_posture_segments_in_range(rec, start_s, end_s):
    segs = rec.posture_segments
    a = bisect_right(segs, start_s, key=lambda s: s.end_s)
    b = bisect_left(segs, end_s, key=lambda s: s.start_s)
    return [
        PostureSegment(max(start_s, s.start_s), min(end_s, s.end_s), s.posture_code)
        for s in segs[a:b]
    ]


def get_highlight_ranges(rec, start_s, end_s, kind=EventKind.ABNORMAL):
    """Merge same-kind highlights, never darken overlapping events."""
    intervals = []
    for e in get_events_in_range(
        rec, start_s - MAX_EVENT_RADIUS, end_s + MAX_EVENT_RADIUS
    ):
        if e.kind == kind:
            a, b = max(start_s, e.highlight_start_s), min(end_s, e.highlight_end_s)
            if a < b:
                intervals.append((a, b))
    merged = []
    for a, b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def get_highlight_regions(rec, start_s, end_s):
    """Split the highlight into disjoint regions; overlaps carry both kinds."""
    edges = {}
    for kind in HIGHLIGHT_KINDS:
        for a, b in get_highlight_ranges(rec, start_s, end_s, kind):
            edges.setdefault(a, []).append((kind, 1))
            edges.setdefault(b, []).append((kind, -1))
    regions = []
    active = set()
    previous = None
    for t in sorted(edges):
        if previous is not None and previous < t and active:
            regions.append(HighlightRegion(previous, t, tuple(sorted(active))))
        for kind, delta in edges[t]:
            if delta == 1:
                active.add(kind)
            else:
                active.discard(kind)
        previous = t
    return regions


def get_marker_annotations(rec, start_s, end_s, include_right_boundary=False):
    """Use exactly the same event labels and boundaries on canvas and PDF."""
    markers = []
    for event in get_events_in_range(
        rec, start_s - MAX_EVENT_RADIUS, end_s + MAX_EVENT_RADIUS
    ):
        style = event.style
        radius = style.radius
        for ts, label, color, priority in (
            (
                event.highlight_start_s,
                "Đầu bản ghi" if event.time_s - radius < 0 else f"-{radius:g} s",
                style.boundary,
                1,
            ),
            (event.time_s, style.label, style.marker, 0),
            (
                event.highlight_end_s,
                (
                    "Cuối bản ghi"
                    if event.time_s + radius > rec.duration_s
                    else f"+{radius:g} s"
                ),
                style.boundary,
                1,
            ),
        ):
            # On the final PDF strip, include a closing boundary at its exact
            # right edge (the next strip will not exist).
            if start_s <= ts < end_s or (
                include_right_boundary
                and priority == 1
                and ts == event.highlight_end_s == end_s
            ):
                markers.append(Marker(ts, label, color, style.tag, priority))
    for event in get_reconnections_in_range(rec, start_s, end_s):
        style = event.style
        label = style.label
        if event.pause_duration_s is None:
            label += " (ngừng ghi không rõ thời lượng)"
        markers.append(Marker(event.time_s, label, style.marker, style.tag, 0))
    # Exact duplicate boundary labels can occur in touching windows.
    return sorted(set(markers), key=lambda m: (m.priority, m.time_s, m.label, m.color))


def get_posture_stats(rec):
    counts = np.bincount(rec.postures, minlength=5)
    total = rec.duration_s
    return {
        code: (
            float(counts[code]) * PACKET_S,
            float(counts[code]) * PACKET_S * 100 / total if total else 0,
        )
        for code in POSTURES
    }


def format_time(seconds, tenths=False):
    sign = "-" if seconds < 0 else ""
    ticks = (
        int(round(abs(float(seconds)) * 10))
        if tenths
        else int(abs(float(seconds))) * 10
    )
    n, frac = divmod(ticks, 10)
    text = f"{sign}{n//3600:02d}:{n//60%60:02d}:{n%60:02d}"
    return text + (f".{frac}" if tenths and frac else "")
