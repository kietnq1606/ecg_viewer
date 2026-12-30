"""Custom ECG paper renderer. No file I/O and no firmware parsing here."""

import logging
import math
from bisect import bisect_right, bisect_left
import numpy as np
from PyQt5.QtCore import Qt, QRectF, QPointF, QLineF, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPainterPath, QFont
from PyQt5.QtWidgets import QWidget
from backend.constants import (
    ROW_SECONDS,
    VIEW_ROWS,
    GAIN,
    PAPER_SPEED,
    POSTURES,
    EVENT_STYLES,
)
from backend.dsp import get_window
from backend.queries import (
    get_highlight_regions,
    get_marker_annotations,
    get_discontinuities_in_range,
    get_posture_segments_in_range,
    format_time,
)
from .plot_geometry import hatch_segments

log = logging.getLogger(__name__)


class EcgCanvas(QWidget):
    scrollRows = pyqtSignal(int)
    openRequested = pyqtSignal()

    def __init__(self, parent=None, filtered=True):
        super().__init__(parent)
        self.recording = None
        self.filtered = filtered
        self.start_row = 0
        self._cache = None
        self.selected = None
        self._hover = None
        self.setMinimumHeight(280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip("Cuộn chuột để xem bản ghi; nhấn [ hoặc ] để đổi sự kiện.")

    def set_recording(self, rec):
        self.recording = rec
        self.start_row = 0
        self._cache = None
        self._hover = None
        self.update()

    def set_view(self, row, selected=None):
        if self.start_row != row:
            self._cache = None
        self.start_row = row
        self.selected = selected
        self.update()

    def _data(self):
        key = (id(self.recording), self.start_row, self.filtered)
        if self._cache is None or self._cache[0] != key:
            t, v = get_window(
                self.recording,
                self.start_row * ROW_SECONDS,
                VIEW_ROWS * ROW_SECONDS,
                self.filtered,
            )
            self._cache = (key, t, v)
        return self._cache[1:]

    @staticmethod
    def _pen(color, width=1, style=Qt.SolidLine):
        return QPen(QColor(color), width, style, Qt.RoundCap, Qt.RoundJoin)

    @staticmethod
    def _text(
        p, x, y, w, h, text, size=10, color="#607483", bold=False, align=Qt.AlignLeft
    ):
        f = QFont("Noto Sans")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, max(1, w), h), align | Qt.AlignVCenter, text)

    def _geometry(self):
        pad = 12.0
        x0 = max(62.0, pad + 0.35 * (self.width() - 2 * pad) / (ROW_SECONDS + 0.35))
        x1 = self.width() - 12.0
        row_h = (self.height() - 8.0) / VIEW_ROWS
        return pad, x0, x1, row_h

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#FFFBF8"))
        if not self.recording:
            w, h = self.width(), self.height()
            self._text(
                p,
                0,
                h / 2 - 40,
                w,
                35,
                "Chưa mở bản ghi ECG",
                21,
                "#18303F",
                True,
                Qt.AlignHCenter,
            )
            self._text(
                p,
                0,
                h / 2,
                w,
                26,
                "Mở file .bin để xem ECG, tư thế và sự kiện.",
                12,
                "#607483",
                False,
                Qt.AlignHCenter,
            )
            p.end()
            return
        try:
            times, values = self._data()
            pad, x0, x1, row_h = self._geometry()
            if x1 <= x0 or row_h < 40:
                return
            pitch = (x1 - x0) / ROW_SECONDS
            gain = pitch * GAIN / PAPER_SPEED
            for ri in range(VIEW_ROWS):
                start = (self.start_row + ri) * ROW_SECONDS
                if start >= self.recording.duration_s:
                    break
                top = 4 + ri * row_h
                bottom = top + row_h - 21
                # Fixed 25:10 paper geometry, leaving top annotation space.
                baseline = top + (bottom - top) * 0.66
                a = ri * ROW_SECONDS * self.recording.sample_rate_hz
                b = a + ROW_SECONDS * self.recording.sample_rate_hz
                self._draw_strip(
                    p,
                    times[a:b],
                    values[a:b],
                    start,
                    pad,
                    x0,
                    x1,
                    top,
                    bottom,
                    baseline,
                    pitch,
                    gain,
                )
        except Exception:
            log.exception("Failed to draw ECG")
            self._text(
                p,
                0,
                30,
                self.width(),
                30,
                "Không thể vẽ ECG. Xem log để debug.",
                13,
                "#C5262A",
                True,
                Qt.AlignHCenter,
            )
        finally:
            p.end()

    def _draw_strip(
        self, p, times, values, start, pad, x0, x1, top, bottom, baseline, pitch, gain
    ):
        rec = self.recording
        end = start + ROW_SECONDS
        X = lambda t: x0 + (t - start) * pitch
        Y = lambda v: baseline - v * gain
        rect = QRectF(pad, top, x1 - pad, bottom - top)
        p.fillRect(rect, QColor("#FFFBF8"))
        # Same-kind overlap is merged. Mixed-kind overlap uses two hatch directions.
        for region in get_highlight_regions(rec, start, end):
            xa, xb = X(region.start_s), X(region.end_s)
            p.fillRect(
                QRectF(xa, top, xb - xa, bottom - top),
                QColor(EVENT_STYLES[region.kinds[-1]].background),
            )
            for i, kind in enumerate(region.kinds):
                p.setPen(self._pen(EVENT_STYLES[kind].hatch, 0.55))
                lines = list(hatch_segments(xa, xb, top, bottom, 18))
                if i == 1:
                    lines = [
                        (x1_, top + bottom - y1_, x2_, top + bottom - y2_)
                        for x1_, y1_, x2_, y2_ in lines
                    ]
                p.drawLines([QLineF(*line) for line in lines])
        # paper square grid: 1 mm = 0.04s horizontal = 0.1mV vertical
        p.setRenderHint(QPainter.Antialiasing, False)
        step = pitch * 0.04
        for big in (False, True):
            grid = []
            for i in range(-math.ceil((x0 - pad) / step), 251):
                x = x0 + i * step
                if pad <= x <= x1 and (i % 5 == 0) == big:
                    grid.append(QLineF(x, top, x, bottom))
            for i in range(
                -math.ceil((baseline - top) / step),
                math.ceil((bottom - baseline) / step) + 1,
            ):
                y = baseline + i * step
                if top <= y <= bottom and (i % 5 == 0) == big:
                    grid.append(QLineF(pad, y, x1, y))
            p.setPen(self._pen("#F0B3AE" if big else "#F9DEDA", 0.65 if big else 0.35))
            p.drawLines(grid)
        p.setRenderHint(QPainter.Antialiasing, True)
        # Render invalid packets / no samples as blank, never interpolate across them.
        if start + ROW_SECONDS > rec.duration_s:
            xx = X(max(start, rec.duration_s))
            p.fillRect(QRectF(xx, top, x1 - xx, bottom - top), QColor("#EDEFF0"))
        ga = bisect_right(rec.gaps, start, key=lambda g: g.end_s)
        gb = bisect_left(rec.gaps, end, key=lambda g: g.start_s)
        for g in rec.gaps[ga:gb]:
            xa, xb = X(max(start, g.start_s)), X(min(end, g.end_s))
            p.fillRect(QRectF(xa, top, xb - xa, bottom - top), QColor("#E8EBEE"))
            if xb - xa > 65:
                self._text(
                    p,
                    xa,
                    top + 5,
                    xb - xa,
                    17,
                    g.label,
                    10,
                    "#6B7680",
                    True,
                    Qt.AlignHCenter,
                )
        # Calibration pulse remains outside ECG data.
        p.setPen(self._pen("#182A3A", 1.15))
        cal = pad + 9
        cw = 0.2 * pitch
        if cal + cw + 7 < x0:
            path = QPainterPath()
            path.moveTo(cal - 4, Y(0))
            path.lineTo(cal, Y(0))
            path.lineTo(cal, Y(1))
            path.lineTo(cal + cw, Y(1))
            path.lineTo(cal + cw, Y(0))
            path.lineTo(cal + cw + 5, Y(0))
            p.drawPath(path)
            self._text(p, pad, Y(0) + 4, x0 - pad - 4, 15, "1 mV", 9)
        # Waveform. Clip only at paper bounds; report clipped amplitudes explicitly.
        p.save()
        p.setClipRect(QRectF(x0, top, x1 - x0, bottom - top))
        p.setPen(self._pen("#182A3A", 1.35))
        path = QPainterPath()
        pen = False
        fs = rec.sample_rate_hz
        breaks = {
            int(round(bt * fs))
            for bt in get_discontinuities_in_range(rec, start, end)
        }
        first_idx = int(round(start * fs))
        for i, (t, v) in enumerate(zip(times, values)):
            if first_idx + i in breaks:
                pen = False
            if not np.isfinite(v):
                pen = False
                continue
            x, y = X(float(t)), Y(float(v))
            if pen:
                path.lineTo(x, y)
            else:
                path.moveTo(x, y)
                pen = True
        p.drawPath(path)
        p.restore()
        finite = values[np.isfinite(values)]
        if finite.size and (
            Y(float(np.min(finite))) > bottom or Y(float(np.max(finite))) < top
        ):
            self._text(
                p,
                x1 - 175,
                bottom - 19,
                170,
                16,
                "Biên độ vượt vùng vẽ",
                10,
                "#A04A1E",
                True,
                Qt.AlignRight,
            )
        # Direct posture notes with colored spans (no separate ribbon).
        for s in get_posture_segments_in_range(rec, start, end):
            a, b = X(s.start_s), X(s.end_s)
            name, color = POSTURES[s.posture_code]
            p.setPen(self._pen(color, 1.7))
            if b - a > 4:
                p.drawLine(QLineF(a + 2, top + 22, b - 2, top + 22))
            if b - a > 45:
                self._text(
                    p, a, top + 2, b - a, 18, name, 11, color, True, Qt.AlignHCenter
                )
            if s.start_s > start:
                p.setPen(self._pen(color, 0.75, Qt.DashLine))
                p.drawLine(QLineF(a, top + 24, a, bottom))
        # Draw all event lines; prioritize names over boundary labels in busy sections.
        markers = get_marker_annotations(rec, start, end)
        # Reserve two label lanes at the lower edge, measured with the actual font.
        lanes = [[], []]
        marker_font = QFont("Noto Sans")
        marker_font.setPixelSize(10)
        marker_font.setBold(True)
        p.setFont(marker_font)
        for marker in markers:
            xx = X(marker.time_s)
            p.setPen(self._pen(marker.color, 1.15, Qt.DashLine))
            p.drawLine(QLineF(xx, top + 24, xx, bottom))
            ww = max(38, p.fontMetrics().horizontalAdvance(marker.label) + 12)
            ww = min(ww, x1 - x0 - 4)
            lx = min(x1 - ww, max(x0, xx - ww / 2))
            for lane, occupied in enumerate(lanes):
                if all(lx + ww + 4 <= a or lx >= b + 4 for a, b in occupied):
                    occupied.append((lx, lx + ww))
                    yy = bottom - 17 - lane * 18
                    p.fillRect(QRectF(lx, yy, ww, 16), QColor(marker.background))
                    self._text(
                        p,
                        lx,
                        yy,
                        ww,
                        16,
                        marker.label,
                        10,
                        marker.color,
                        True,
                        Qt.AlignHCenter,
                    )
                    break
        p.setPen(self._pen("#E5BFBA", 0.6))
        p.drawRect(rect)
        for sec in range(11):
            x = X(start + sec)
            p.setPen(self._pen("#9EA9AF", 0.6))
            p.drawLine(QLineF(x, bottom, x, bottom + 3))
            if sec % 2 == 0:
                label = format_time(start + sec)
                if sec == 0:
                    self._text(p, x, bottom + 3, 66, 16, label, 10)
                elif sec == 10:
                    self._text(
                        p, x - 68, bottom + 3, 68, 16, label, 10, align=Qt.AlignRight
                    )
                else:
                    self._text(
                        p, x - 34, bottom + 3, 68, 16, label, 10, align=Qt.AlignHCenter
                    )
        # Cursor hover is ephemeral; no secondary panel.
        if self._hover and rect.contains(self._hover):
            x = self._hover.x()
            if x >= x0:
                t = start + (x - x0) / pitch
                index = min(
                    len(values) - 1, max(0, int((t - start) * rec.sample_rate_hz))
                )
                v = values[index]
                text = (
                    format_time(t, True)
                    + " · "
                    + (f"{v:+.3f} mV" if np.isfinite(v) else "Không có dữ liệu")
                )
                self.setToolTip(text)
                p.setPen(self._pen("#748694", 0.6, Qt.DotLine))
                p.drawLine(QLineF(x, top, x, bottom))

    def wheelEvent(self, event):
        steps = int(event.angleDelta().y() / 120)
        if not steps:
            steps = 1 if event.angleDelta().y() > 0 else -1
        self._hover = None
        self.scrollRows.emit(-steps)
        event.accept()

    def mouseMoveEvent(self, event):
        self._hover = QPointF(event.pos())
        self.update()

    def leaveEvent(self, event):
        self._hover = None
        self.update()

    def mouseDoubleClickEvent(self, event):
        if not self.recording:
            self.openRequested.emit()
