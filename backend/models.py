"""Data-only contracts, independent from GUI and PDF libraries."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional
import numpy as np
from .constants import SAMPLE_RATE_HZ, PACKET_S, EventKind, EVENT_STYLES


@dataclass(frozen=True)
class PatientInfo:
    full_name: str = ""
    patient_id: str = ""
    start_datetime: Optional[datetime] = None
    notes: str = ""


@dataclass(frozen=True)
class RecordingEvent:
    index: int  # Number within this event type, not a global counter
    packet_idx: int
    time_s: float
    highlight_start_s: float
    highlight_end_s: float
    posture_code: int
    kind: EventKind = EventKind.ABNORMAL
    # Reconnect only: missing duration is known only if SEQ jumps forward.
    # None means an unknown duration, not zero downtime.
    pause_duration_s: Optional[float] = None

    @property
    def style(self):
        return EVENT_STYLES[self.kind]

    @property
    def title(self):
        return f"{self.style.label} #{self.index}"


# Legacy name remains import-compatible for callers of v1.
TriggerEvent = RecordingEvent


@dataclass(frozen=True)
class PostureSegment:
    start_s: float
    end_s: float
    posture_code: int


@dataclass(frozen=True)
class DataGap:
    start_s: float
    missing_packets: int
    electrode_pause: bool = False

    @property
    def end_s(self):
        return self.start_s + self.missing_packets * PACKET_S

    @property
    def label(self):
        return "Không ghi ECG" if self.electrode_pause else "Mất dữ liệu"


@dataclass
class EcgRecording:
    file_path: Path
    ecg_raw: np.ndarray
    postures: np.ndarray
    packet_slots: np.ndarray
    events: list[RecordingEvent]  # navigable 01 and 02, in recording order
    posture_segments: list[PostureSegment]
    gaps: list[DataGap] = field(default_factory=list)
    reconnections: list[RecordingEvent] = field(default_factory=list)
    discontinuities_s: list[float] = field(default_factory=list)
    corrupt_bytes_skipped: int = 0
    boot_pages_skipped: int = 0
    sequence_resets: int = 0
    duplicate_packets: int = 0
    sample_rate_hz: int = SAMPLE_RATE_HZ
    # When a loose marker has no confirmed corresponding resume.
    unclosed_electrode_pause: bool = False

    @property
    def total_packets(self):
        return int(self.postures.size)

    @property
    def duration_s(self):
        return (
            (int(self.packet_slots[-1]) + 1) * PACKET_S if self.total_packets else 0.0
        )

    @property
    def gap_count(self):
        return len(self.gaps)

    @property
    def triggers(self):
        """Legacy API: only patient-marked events."""
        return [event for event in self.events if event.kind == EventKind.ABNORMAL]

    @property
    def electrode_events(self):
        return [
            event for event in self.events if event.kind == EventKind.ELECTRODE_LOOSE
        ]

    @property
    def unknown_pauses(self):
        return sum(event.pause_duration_s is None for event in self.reconnections)
