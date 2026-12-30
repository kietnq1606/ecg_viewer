"""Firmware protocol, calibration and presentation defaults."""

SAMPLE_RATE_HZ = 500
SAMPLES_PER_PACKET = 250
PACKET_BYTES = 507
PAGE_BYTES = 2046
PACKET_S = SAMPLES_PER_PACKET / SAMPLE_RATE_HZ
TAIL = 0x99
ECG_MV_PER_COUNT = (3600.0 / 4096.0) / 1100.0

POSTURES = {
    0: ("Không rõ", "#94A3B8"),
    1: ("Đứng", "#2671D3"),
    2: ("Nằm", "#7546C8"),
    3: ("Đi bộ", "#078359"),
    4: ("Chạy", "#BD5212"),
}
PAPER_SPEED = 25.0
GAIN = 10.0
ROW_SECONDS = 10
VIEW_ROWS = 4
TRIGGER_RADIUS = 15.0
FILTER_PADDING = 2.0

# Event header values and display styles are centralized for GUI + PDF.
from dataclasses import dataclass
from enum import IntEnum


class EventKind(IntEnum):
    NORMAL = 0x00
    ABNORMAL = 0x01
    ELECTRODE_LOOSE = 0x02
    ELECTRODE_RECONNECTED = 0x03


@dataclass(frozen=True)
class EventStyle:
    label: str
    radius: float
    marker: str
    boundary: str
    background: str
    hatch: str
    tag: str


EVENT_STYLES = {
    EventKind.ABNORMAL: EventStyle(
        "Cảm thấy bất thường",
        TRIGGER_RADIUS,
        "#B52B31",
        "#AD761C",
        "#FFF1D5",
        "#D7A55C",
        "#FFF8E9",
    ),
    EventKind.ELECTRODE_LOOSE: EventStyle(
        "Lỏng điện cực",
        5.0,
        "#3067A1",
        "#426B9F",
        "#DFEDF9",
        "#80A4CC",
        "#EDF5FD",
    ),
    EventKind.ELECTRODE_RECONNECTED: EventStyle(
        "Gắn lại ổn định",
        0.0,
        "#267E69",
        "#267E69",
        "#EAF5F0",
        "#8DBEAF",
        "#EAF5F0",
    ),
}
HIGHLIGHT_KINDS = (EventKind.ABNORMAL, EventKind.ELECTRODE_LOOSE)
VALID_HEADERS = tuple(int(kind) for kind in EventKind)
MAX_EVENT_RADIUS = max(style.radius for style in EVENT_STYLES.values())
