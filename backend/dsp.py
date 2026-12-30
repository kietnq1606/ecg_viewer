"""Window-only ECG calibration and zero-phase filtering, retaining real gaps."""

import numpy as np
from .constants import (
    SAMPLE_RATE_HZ as FS,
    SAMPLES_PER_PACKET as S,
    ECG_MV_PER_COUNT,
    FILTER_PADDING,
)
from .filter_noise import filter_valid_runs
from .models import EcgRecording
from .queries import get_discontinuities_in_range


def _raw_window(rec, first, last):
    result = np.full(last - first, np.nan, dtype=np.float32)
    # search by timeline slot; raw samples reside only in valid packets.
    lo = np.searchsorted(rec.packet_slots, first // S, side="left")
    hi = np.searchsorted(rec.packet_slots, (last - 1) // S, side="right")
    for j in range(lo, hi):
        base = int(rec.packet_slots[j]) * S
        a, b = max(first, base), min(last, base + S)
        if a < b:
            result[a - first : b - first] = (
                rec.ecg_raw[j * S + a - base : j * S + b - base] * ECG_MV_PER_COUNT
            )
    return result


def get_window(
    rec: EcgRecording, start_s: float, duration_s: float, filtered: bool = True
):
    if not np.isfinite(start_s) or not np.isfinite(duration_s) or duration_s <= 0:
        raise ValueError("Khoảng thời gian không hợp lệ.")
    first = int(round(start_s * FS))
    count = max(1, int(round(duration_s * FS)))
    last = first + count
    # Guards caller mistakes; intended operation is small UI/PDF windows only.
    if count > FS * 600:
        raise ValueError("Mỗi cửa sổ DSP tối đa 600 giây.")
    padding = int(FILTER_PADDING * FS) if filtered else 0
    raw = _raw_window(rec, first - padding, last + padding)
    if filtered:
        beginning = first - padding
        end = last + padding
        cuts = [
            int(round(t * FS)) - beginning
            for t in get_discontinuities_in_range(rec, beginning / FS, end / FS)
        ]
        bounds = [0, *[i for i in cuts if 0 < i < len(raw)], len(raw)]
        for a, b in zip(bounds[:-1], bounds[1:]):
            filter_valid_runs(raw[a:b])
    return (
        np.arange(first, last, dtype=np.float64) / FS,
        raw[padding : padding + count].copy(),
    )
