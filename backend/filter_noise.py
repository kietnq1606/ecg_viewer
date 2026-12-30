import numpy as np
from scipy.signal import butter, filtfilt, iirnotch, sosfiltfilt
from .constants import SAMPLE_RATE_HZ as FS

SPIKE_LEVEL_MV = -0.8
SPIKE_DELTA_MV = 0.8
SPIKE_CONTEXT = 2

RAIL_LOW_MV = -1.42
RAIL_HIGH_MV = 1.35
RAIL_MIN_SAMPLES = 10

_HP = butter(2, 0.5, fs=FS, btype="highpass", output="sos")
_LP = butter(4, 40, fs=FS, btype="lowpass", output="sos")
_NB, _NA = iirnotch(50, 30, fs=FS)


def remove_negative_spikes(samples_mv: np.ndarray) -> np.ndarray:
    x = np.asarray(samples_mv, dtype=np.float64)
    out = x.copy()
    if x.size <= 2 * SPIKE_CONTEXT:
        return out
    mid = x[SPIKE_CONTEXT:-SPIKE_CONTEXT]
    prev1 = x[SPIKE_CONTEXT - 1 : -SPIKE_CONTEXT - 1]
    next1 = x[SPIKE_CONTEXT + 1 : x.size - SPIKE_CONTEXT + 1]
    mask = (
        (mid < SPIKE_LEVEL_MV)
        & ((prev1 - mid) > SPIKE_DELTA_MV)
        & ((next1 - mid) > SPIKE_DELTA_MV)
    )
    if np.any(mask):
        idx = np.flatnonzero(mask) + SPIKE_CONTEXT
        out[idx] = (x[idx - 2] + x[idx - 1] + x[idx + 1] + x[idx + 2]) / 4.0
    return out


def _find_clean_runs(x: np.ndarray) -> list[tuple[int, int]]:
    sat = (x <= RAIL_LOW_MV) | (x >= RAIL_HIGH_MV)
    if not np.any(sat):
        return [(0, x.size)]
    s_starts = np.flatnonzero(sat & ~np.r_[False, sat[:-1]])
    s_ends = np.flatnonzero(sat & ~np.r_[sat[1:], False]) + 1
    mask = np.zeros(x.size, dtype=bool)
    for sa, sb in zip(s_starts, s_ends):
        if sb - sa >= RAIL_MIN_SAMPLES:
            mask[sa:sb] = True
    if not np.any(mask):
        return [(0, x.size)]
    clean = ~mask
    c_starts = np.flatnonzero(clean & ~np.r_[False, clean[:-1]])
    c_ends = np.flatnonzero(clean & ~np.r_[clean[1:], False]) + 1
    return list(zip(c_starts.tolist(), c_ends.tolist()))


def filter_segment(samples_mv: np.ndarray) -> np.ndarray:
    x = remove_negative_spikes(samples_mv)
    out = x.copy()
    for ca, cb in _find_clean_runs(x):
        if cb - ca < 32:
            continue
        seg = sosfiltfilt(_HP, x[ca:cb])
        seg = filtfilt(_NB, _NA, seg)
        seg = sosfiltfilt(_LP, seg)
        out[ca:cb] = seg
    return out


def filter_valid_runs(values: np.ndarray) -> None:
    valid = np.isfinite(values)
    starts = np.flatnonzero(valid & ~np.r_[False, valid[:-1]])
    ends = np.flatnonzero(valid & ~np.r_[valid[1:], False]) + 1
    for a, b in zip(starts, ends):
        if b - a < 32:
            continue
        values[a:b] = filter_segment(values[a:b]).astype(np.float32)
