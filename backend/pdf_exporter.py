"""Vector, A4 landscape ECG report. All paper dimensions are in physical mm."""

import logging
import math
from bisect import bisect_right, bisect_left
from datetime import datetime
from pathlib import Path
import os
import numpy as np
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, white
from .constants import POSTURES, PAPER_SPEED, GAIN, EVENT_STYLES
from .models import PatientInfo
from .queries import (
    get_posture_stats,
    get_posture_segments_in_range,
    get_marker_annotations,
    get_highlight_regions,
    get_discontinuities_in_range,
    format_time,
)
from .dsp import get_window

log = logging.getLogger(__name__)
FONT_DIR = Path(__file__).resolve().parents[1] / "assets/fonts"


def _fonts():
    if "NotoHolter" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(
            TTFont("NotoHolter", str(FONT_DIR / "NotoSans-Regular.ttf"))
        )
        pdfmetrics.registerFont(
            TTFont("NotoHolterBold", str(FONT_DIR / "NotoSans-Bold.ttf"))
        )


def _txt(c, x, y, s, size=9, bold=False, color="#203644", align="left"):
    c.setFont("NotoHolterBold" if bold else "NotoHolter", size)
    c.setFillColor(HexColor(color))
    {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[
        align
    ](x * mm, y * mm, str(s))


def _line(c, x1, y1, x2, y2, color="#DCE3E7", width=0.25):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(width)
    c.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)


def _rect(c, x, y, w, h, color):
    c.setFillColor(HexColor(color))
    c.rect(x * mm, y * mm, w * mm, h * mm, stroke=0, fill=1)


def _truncate(s, maxlen=85):
    return s if len(s) <= maxlen else s[: maxlen - 1] + "…"


def _header(c, title, rec, page):
    _txt(c, 18, 194, title, 15, True)
    _txt(c, 279, 194, f"Trang {page}", 9, align="right")
    _line(c, 18, 190, 279, 190, "#D4E0E4", 0.6)
    _txt(c, 18, 184, _truncate(rec.file_path.name), 9, color="#607483")


def _summary(c, rec, patient, filtered, gain, ts, page_count):
    first_cap = 11
    next_cap = 24
    summary_pages = page_count
    _header(c, "BÁO CÁO ĐIỆN TÂM ĐỒ HOLTER (ECG)", rec, 1)
    _txt(c, 18, 177, "Họ tên: " + (patient.full_name or "Chưa cung cấp"), 10)
    _txt(c, 18, 170, "Mã BN: " + (patient.patient_id or "Chưa cung cấp"), 9)
    _txt(
        c,
        18,
        163,
        "Bắt đầu ghi: "
        + (
            patient.start_datetime.isoformat(sep=" ", timespec="seconds")
            if patient.start_datetime
            else "Chưa cung cấp"
        ),
        9,
    )
    _txt(c, 18, 156, "Xuất báo cáo: " + datetime.now().strftime("%d/%m/%Y %H:%M:%S"), 9)
    _txt(
        c,
        18,
        149,
        f"Tín hiệu: 25 mm/s · {gain:g} mm/mV · 500 Hz",
        9,
    )
    _txt(c, 18, 142, "Ghi chú: " + _truncate(patient.notes or "—", 75), 8.5)
    _txt(c, 158, 177, "TỔNG QUAN BẢN GHI", 10, True)
    _txt(
        c,
        158,
        169,
        f"Thời lượng: {format_time(rec.duration_s)}",
        10,
    )
    _txt(
        c,
        158,
        162,
        f"Cảm thấy bất thường: {len(rec.triggers)}  ·  Lỏng điện cực: {len(rec.electrode_events)}",
        9,
    )
    next_y = 155
    if rec.gap_count:
        _txt(
            c,
            158,
            next_y,
            f"Khoảng gián đoạn: {rec.gap_count}",
            9,
        )
        next_y -= 7
    if rec.unclosed_electrode_pause:
        _txt(
            c,
            158,
            next_y,
            "Có mốc lỏng điện cực chưa có xác nhận gắn lại.",
            8,
            color="#3067A1",
        )
    _txt(c, 18, 131, "PHÂN BỐ TƯ THẾ", 10, True)
    posture_items = [
        (code, dur, pct)
        for code, (dur, pct) in get_posture_stats(rec).items()
        if code != 0 or dur > 0
    ]
    for j, (code, dur, pct) in enumerate(posture_items):
        y = 124 - j * 6
        name, color = POSTURES[code]
        _txt(c, 18, y, name, 9)
        _txt(c, 59, y, format_time(dur, True), 8.5)
        _rect(c, 85, y - 1.2, 40, 2.5, "#E8EDF0")
        if pct:
            _rect(c, 85, y - 1.2, 40 * pct / 100, 2.5, color)
        _txt(c, 130, y, f"{pct:.1f}%", 8.5)
    _txt(c, 158, 131, "DANH SÁCH SỰ KIỆN", 10, True)
    _event_table_header(c, 124)
    ecg_pages = math.ceil(rec.duration_s / 30.0) if rec.duration_s > 0 else 0

    def _event_page(event):
        if ecg_pages <= 0:
            return summary_pages
        return summary_pages + 1 + min(ecg_pages - 1, int(max(0.0, event.time_s) // 30))

    for j, t in enumerate(ts[:first_cap]):
        _event_row(c, t, 118 - j * 6, _event_page(t))
    if not ts:
        _txt(c, 158, 116, "Không có sự kiện nào trong bản ghi.", 9)
    _txt(
        c,
        18,
        15,
        "Các khoảng hở được để trống; báo cáo chỉ phản ánh dữ liệu thiết bị ghi.",
        8,
        color="#607483",
    )
    c.showPage()
    for page in range(1, summary_pages):
        _header(c, "DANH SÁCH SỰ KIỆN (tiếp theo)", rec, page + 1)
        _event_table_header(c, 180)
        start = first_cap + (page - 1) * next_cap
        for j, t in enumerate(ts[start : start + next_cap]):
            _event_row(c, t, 174 - j * 6, _event_page(t))
        c.showPage()


def _event_table_header(c, y):
    _txt(c, 158, y, "Sự kiện", 8, True)
    _txt(c, 211, y, "Thời điểm", 8, True)
    _txt(c, 241, y, "Tư thế", 8, True)
    _txt(c, 278, y, "Trang", 8, True, align="right")


def _event_row(c, event, y, page):
    _txt(c, 158, y, event.title, 7.7, color=event.style.marker)
    _txt(c, 211, y, format_time(event.time_s, True), 8)
    _txt(
        c,
        241,
        y,
        POSTURES[event.posture_code][0],
        8,
        color=POSTURES[event.posture_code][1],
    )
    _txt(c, 278, y, str(page), 8, align="right")


def _strip(
    c, rec, start_s, top_mm, filtered, gain, duration=10, include_right_boundary=False
):
    # Full 10s at 25 mm/s = 250mm, physically correct on paper.
    left = 23.5
    width = 250.0
    height = 44.0
    bottom = top_mm - height
    baseline = bottom + 18.0
    X = lambda t: left + (t - start_s) * PAPER_SPEED
    Y = lambda v: baseline + v * gain
    _rect(c, left, bottom, width, height, "#FFFBF8")
    # Distinct hatching per event category; mixed regions are cross-hatched.
    for region in get_highlight_regions(rec, start_s, start_s + duration):
        xa, xb = X(region.start_s), X(region.end_s)
        _rect(c, xa, bottom, xb - xa, height, EVENT_STYLES[region.kinds[-1]].background)
        for i, kind in enumerate(region.kinds):
            for x in np.arange(xa - height, xb + 1, 4):
                lo = max(0, (xa - x) / height)
                hi = min(1, (xb - x) / height)
                if lo < hi:
                    y1, y2 = bottom + lo * height, bottom + hi * height
                    if i == 1:
                        y1, y2 = bottom + top_mm - y1, bottom + top_mm - y2
                    _line(
                        c,
                        x + lo * height,
                        y1,
                        x + hi * height,
                        y2,
                        EVENT_STYLES[kind].hatch,
                        0.3,
                    )
    for i in range(251):
        _line(
            c,
            left + i,
            bottom,
            left + i,
            top_mm,
            "#EBA39D" if i % 5 == 0 else "#F6D5D1",
            0.30 if i % 5 == 0 else 0.12,
        )
    for i in range(45):
        _line(
            c,
            left,
            bottom + i,
            left + width,
            bottom + i,
            "#EBA39D" if i % 5 == 0 else "#F6D5D1",
            0.30 if i % 5 == 0 else 0.12,
        )
    # Indicate unavailable times explicitly; no waveform is synthesized.
    missing = []
    if start_s < 0:
        missing.append((start_s, min(0, start_s + duration), "Ngoài bản ghi"))
    if start_s + duration > rec.duration_s:
        missing.append(
            (max(start_s, rec.duration_s), start_s + duration, "Ngoài bản ghi")
        )
    ga = bisect_right(rec.gaps, start_s, key=lambda g: g.end_s)
    gb = bisect_left(rec.gaps, start_s + duration, key=lambda g: g.start_s)
    for gap in rec.gaps[ga:gb]:
        missing.append(
            (
                max(start_s, gap.start_s),
                min(start_s + duration, gap.end_s),
                gap.label,
            )
        )
    for a, b, label in missing:
        if a < b:
            _rect(c, X(a), bottom, X(b) - X(a), height, "#E8EBEE")
            if X(b) - X(a) > 19:
                _txt(
                    c,
                    (X(a) + X(b)) / 2,
                    top_mm - 3.7,
                    label,
                    7,
                    color="#607483",
                    align="center",
                )
    # 1mV x 0.2s calibration pulse in left margin, not in the ECG samples.
    cal = left - 13
    c.setStrokeColor(HexColor("#182A3A"))
    c.setLineWidth(0.65)
    p = c.beginPath()
    p.moveTo((cal - 2) * mm, Y(0) * mm)
    for x, y in [(cal, 0), (cal, 1), (cal + 5, 1), (cal + 5, 0), (cal + 7, 0)]:
        p.lineTo(x * mm, Y(y) * mm)
    c.drawPath(p)
    _txt(c, cal, baseline - 4, "1 mV", 6.5)
    times, values = get_window(rec, start_s, duration, filtered)
    c.saveState()
    clip = c.beginPath()
    clip.rect(left * mm, bottom * mm, width * mm, height * mm)
    c.clipPath(clip, stroke=0, fill=0)
    c.setStrokeColor(HexColor("#182A3A"))
    c.setLineWidth(0.58)
    c.setLineJoin(1)
    path = c.beginPath()
    pen = False
    fs = rec.sample_rate_hz
    breaks = {
        int(round(bt * fs))
        for bt in get_discontinuities_in_range(rec, start_s, start_s + duration)
    }
    first_idx = int(round(start_s * fs))
    for i, (t, v) in enumerate(zip(times, values)):
        if first_idx + i in breaks:
            pen = False
        if not np.isfinite(v):
            pen = False
            continue
        x, y = X(t) * mm, Y(float(v)) * mm
        if pen:
            path.lineTo(x, y)
        else:
            path.moveTo(x, y)
            pen = True
    c.drawPath(path)
    c.restoreState()
    if np.any(
        np.isfinite(values)
        & ((baseline + values * gain < bottom) | (baseline + values * gain > top_mm))
    ):
        _txt(
            c,
            left + width - 1,
            bottom + 2,
            "Biên độ vượt phạm vi dải",
            7,
            color="#A04A1E",
            align="right",
        )
    # All annotations live directly on paper.
    for s in get_posture_segments_in_range(rec, start_s, start_s + duration):
        a, b = X(s.start_s), X(s.end_s)
        name, color = POSTURES[s.posture_code]
        if b - a > 1:
            _line(c, a + 0.3, top_mm - 5, b - 0.3, top_mm - 5, color, 0.85)
        if b - a > 14:
            _txt(c, (a + b) / 2, top_mm - 3.7, name, 7, True, color, "center")
    lanes = [[], []]
    for marker in get_marker_annotations(
        rec, start_s, start_s + duration, include_right_boundary
    ):
        x = X(marker.time_s)
        c.saveState()
        c.setDash(2, 2)
        _line(c, x, bottom, x, top_mm - 5, marker.color, 0.85)
        c.restoreState()
        label = marker.label
        if len(label) > 45:
            label = "Gắn lại ổn định"
        ww = pdfmetrics.stringWidth(label, "NotoHolterBold", 7) / mm + 4
        lx = min(left + width - ww, max(left, x - ww / 2))
        for lane, occupied in enumerate(lanes):
            if all(lx + ww + 1 <= a or lx >= b + 1 for a, b in occupied):
                occupied.append((lx, lx + ww))
                yy = bottom + 0.6 + lane * 4.5
                _rect(c, lx, yy, ww, 4, marker.background)
                _txt(c, lx + ww / 2, yy + 1.1, label, 7, True, marker.color, "center")
                break
    for i in range(0, 11, 2):
        _txt(
            c,
            left + i * PAPER_SPEED,
            bottom - 4,
            format_time(start_s + i, True),
            7,
            color="#607483",
            align="left" if i == 0 else "right" if i == 10 else "center",
        )


def export_pdf_report(
    rec,
    out_path,
    patient=None,
    filtered=True,
    gain_mm_per_mv=GAIN,
    include_triggers=True,
    current_window=None,
    progress_cb=None,
):
    """Atomic write; returns output path. No patient details are invented."""
    _fonts()
    patient = patient or PatientInfo()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp = out_path.with_suffix(out_path.suffix + ".tmp")
    events = rec.events if include_triggers else []
    summary_pages = 1 + max(0, math.ceil((len(events) - 11) / 24))
    range_start, range_dur = (
        current_window if current_window is not None else (0.0, rec.duration_s)
    )
    total_rows = math.ceil(range_dur / 10.0) if range_dur > 0 else 0
    total = summary_pages + math.ceil(total_rows / 3)
    c = canvas.Canvas(str(temp), pagesize=landscape(A4), pageCompression=1)
    c.setTitle("Holter ECG Report")
    try:
        _summary(c, rec, patient, filtered, gain_mm_per_mv, events, summary_pages)
        page = summary_pages
        if progress_cb:
            progress_cb(int(page * 100 / max(total, 1)))
        for row_start in range(0, total_rows, 3):
            page += 1
            page_start_s = range_start + row_start * 10.0
            rows_on_page = min(3, total_rows - row_start)
            page_end_s = min(rec.duration_s, page_start_s + rows_on_page * 10.0)
            _header(
                c,
                f"BẢN GHI ECG · {format_time(page_start_s)} – {format_time(page_end_s, True)}",
                rec,
                page,
            )
            _txt(
                c,
                279,
                184,
                f"25 mm/s · {gain_mm_per_mv:g} mm/mV · 500 Hz",
                8,
                align="right",
            )
            for j in range(rows_on_page):
                _strip(
                    c,
                    rec,
                    page_start_s + j * 10.0,
                    177 - j * 54,
                    filtered,
                    gain_mm_per_mv,
                    include_right_boundary=(row_start + j) == (total_rows - 1),
                )
            c.showPage()
            if progress_cb:
                progress_cb(int(page * 100 / max(total, 1)))
        c.save()
        os.replace(temp, out_path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    log.info("Export PDF: %s, %d pages", out_path.name, page)
    return out_path
