"""Decode 507-byte acquisition packets. No GUI dependency."""

import logging
import struct
from pathlib import Path
import numpy as np
from .constants import (
    PACKET_BYTES as P,
    PAGE_BYTES as PAGE,
    SAMPLES_PER_PACKET as S,
    PACKET_S,
    TAIL,
    EventKind,
    EVENT_STYLES,
    VALID_HEADERS,
)
from .models import EcgRecording, RecordingEvent, PostureSegment, DataGap

log = logging.getLogger(__name__)


class BinFormatError(ValueError):
    pass


def _valid(buf: bytes, p: int, limit: int) -> bool:
    return (
        p + P <= limit
        and buf[p] in VALID_HEADERS
        and buf[p + 505] <= 4
        and buf[p + 506] == TAIL
    )


def _seq(buf: bytes, p: int) -> int:
    return struct.unpack_from("<I", buf, p + 1)[0]


def load_bin_file(path: Path, progress_cb=None) -> EcgRecording:
    path = Path(path)
    data = path.read_bytes()
    size = len(data)
    if size < 2 * P:
        raise BinFormatError(
            "File quá ngắn: cần ít nhất hai gói 507 byte liên tiếp để xác nhận đồng bộ."
        )
    if progress_cb:
        progress_cb(0)
    # Boot markers are entire physical pages. Do not strip zero-valued ECG samples.
    zero, ff = bytes(PAGE), bytes([255]) * PAGE
    boots = [
        p for p in range(0, size - PAGE + 1, PAGE) if data[p : p + PAGE] in (zero, ff)
    ]
    cap = size // P
    ecg = np.empty((cap, S), dtype="<i2")
    posture = np.empty(cap, dtype=np.uint8)
    slots = np.empty(cap, dtype=np.int64)
    markers = []
    gaps = []
    breaks = []
    previous_kind = EventKind.NORMAL
    pending_loose = False
    pos = n = skipped = boot_i = resets = duplicates = 0
    synchronized = False
    force_session = False
    prev_seq = None
    slot = -1
    next_progress = 0
    while pos < size:
        if progress_cb and pos >= next_progress:
            progress_cb(min(99, int(pos * 100 / size)))
            next_progress = pos + max(P, size // 100)
        limit = boots[boot_i] if boot_i < len(boots) else size
        if pos >= limit and boot_i < len(boots):
            pos = limit + PAGE
            boot_i += 1
            synchronized = False
            force_session = prev_seq is not None
            continue
        if pos + P > limit:
            skipped += limit - pos
            pos = limit
            continue
        if not synchronized or not _valid(data, pos, limit):
            synchronized = False
            # Candidate search: use tail byte, then verify two consecutive packets and sequence.
            tail = data.find(b"\x99", pos + P - 1, limit)
            if tail < 0:
                skipped += limit - pos
                pos = limit
                continue
            candidate = tail - (P - 1)
            skipped += candidate - pos
            pos = candidate
            if not (
                _valid(data, pos, limit)
                and _valid(data, pos + P, limit)
                and _seq(data, pos + P) == ((_seq(data, pos) + 1) & 0xFFFFFFFF)
            ):
                skipped += 1
                pos += 1
                continue
            synchronized = True
        seq = _seq(data, pos)
        kind = EventKind(data[pos])
        pause_duration = None
        session_break = False
        if prev_seq is None:
            slot = 0
        elif force_session:
            # A separate boot session has unknown wall-clock downtime.
            slot += 1
            resets += 1
            session_break = True
        else:
            delta = (seq - prev_seq) & 0xFFFFFFFF
            if delta == 0:
                duplicates += 1
                pos += P
                continue
            if delta > 0x7FFFFFFF:
                slot += 1
                resets += 1
                session_break = True
            else:
                if delta > 1:
                    electrode_pause = (
                        previous_kind == EventKind.ELECTRODE_LOOSE
                        and kind == EventKind.ELECTRODE_RECONNECTED
                    )
                    gaps.append(
                        DataGap((slot + 1) * PACKET_S, delta - 1, electrode_pause)
                    )
                    if electrode_pause:
                        pause_duration = (delta - 1) * PACKET_S
                slot += delta
        force_session = False
        ecg[n] = np.frombuffer(data, dtype="<i2", count=S, offset=pos + 5)
        posture[n] = data[pos + 505]
        slots[n] = slot
        if session_break or kind == EventKind.ELECTRODE_RECONNECTED:
            breaks.append(slot * PACKET_S)
        if kind != EventKind.NORMAL:
            markers.append((n, kind, pause_duration))
        if kind == EventKind.ELECTRODE_LOOSE:
            pending_loose = True
        elif kind == EventKind.ELECTRODE_RECONNECTED:
            pending_loose = False
        previous_kind = kind
        prev_seq = seq
        n += 1
        pos += P
    if n == 0:
        raise BinFormatError(
            "Không tìm thấy chuỗi gói hợp lệ (507 byte, header 00/01/02/03, posture 0–4, tail 99, SEQ liên tiếp)."
        )
    # Views, not another full-file copy. Missing slots are never allocated as raw samples.
    slot_array = slots[:n]
    posture_array = posture[:n]
    duration = (int(slot_array[-1]) + 1) * PACKET_S
    events, reconnections = [], []
    counts = {kind: 0 for kind in EVENT_STYLES}
    for idx, kind, pause_duration in markers:
        t = int(slot_array[idx]) * PACKET_S
        counts[kind] += 1
        radius = EVENT_STYLES[kind].radius
        marker = RecordingEvent(
            index=counts[kind],
            packet_idx=idx,
            time_s=t,
            highlight_start_s=max(0, t - radius),
            highlight_end_s=min(duration, t + radius),
            posture_code=int(posture_array[idx]),
            kind=kind,
            pause_duration_s=pause_duration,
        )
        if kind == EventKind.ELECTRODE_RECONNECTED:
            reconnections.append(marker)
        else:
            events.append(marker)
    # Split segments at missing packets (do not invent a posture during a gap).
    if n > 1:
        split = (
            np.flatnonzero(
                (posture_array[1:] != posture_array[:-1])
                | (slot_array[1:] != slot_array[:-1] + 1)
            )
            + 1
        )
    else:
        split = np.empty(0, dtype=np.int64)
    if breaks:
        break_indices = np.searchsorted(slot_array, np.asarray(breaks) / PACKET_S)
        split = np.union1d(
            split, break_indices[(break_indices > 0) & (break_indices < n)]
        )
    bounds = np.r_[0, split, n]
    segments = [
        PostureSegment(
            int(slot_array[a]) * PACKET_S,
            (int(slot_array[b - 1]) + 1) * PACKET_S,
            int(posture_array[a]),
        )
        for a, b in zip(bounds[:-1], bounds[1:])
    ]
    recording = EcgRecording(
        file_path=path,
        ecg_raw=ecg[:n].reshape(-1),
        postures=posture_array,
        packet_slots=slot_array,
        events=events,
        posture_segments=segments,
        gaps=gaps,
        reconnections=reconnections,
        discontinuities_s=breaks,
        corrupt_bytes_skipped=skipped,
        boot_pages_skipped=boot_i,
        sequence_resets=resets,
        duplicate_packets=duplicates,
        unclosed_electrode_pause=pending_loose,
    )
    if progress_cb:
        progress_cb(100)
    log.info(
        "Decoded %s: packets=%d abnormal=%d loose=%d reconnect=%d unknown_pause=%d gaps=%d skipped=%d boot=%d resets=%d duplicates=%d",
        path.name,
        n,
        len(recording.triggers),
        len(recording.electrode_events),
        len(reconnections),
        recording.unknown_pauses,
        len(gaps),
        skipped,
        boot_i,
        resets,
        duplicates,
    )
    return recording
